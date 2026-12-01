#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : bundle.py
# @Path       : backend/packages/training/bundle.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 18:50:00
# @Version    : v1.0.0
"""模型包（bundle）：把一个可推理的东西连同它的身份、口径、校验一起打包（M7，7 分）。

为什么需要"包"这一层
--------------------
现在跑推理有两条路：`matcher.recommend()` 自己读 CSV 算规则分，
`inference.generate_recommendations()` 吃 service 组装好的数据。两条都能出结果，
但都没回答三个问题：
  1. 这个结果出自哪套权重、哪份数据？（数据一改，分数就该变，可没人知道自己拿到的是新是旧）
  2. 换台机器、换个目录，结果还一样吗？
  3. 输入给错了列，谁会拦住？——答案是没人拦，`pd.read_csv` 缺列直接 KeyError，
     报错信息是一串 pandas 内部栈，看不出"少的是 self_level"。

模型包把「元数据 + 权重来源 + 推理入口 + 输入校验」收成一个目录：
`meta.json` 说明它是谁（版本/特征清单/决策规则/贡献单位/数据指纹/训练指纹），
进程加载时先校验再推理，输入进门前先验列名与取值范围。

为什么先做 matcher 后端
----------------------
M5 的 `train.py`（吕宛泽）还没落地，`model.pkl` 不存在。清单原文也是
"先用 matcher 跑通建立（不依赖模型），M5 完成后替换 model.pkl"。
所以本模块把"后端"做成一个可切换的枚举：
    backend="matcher"  —— 规则加权（当前可用，贡献单位是 match_score 的分值）
    backend="linear"   —— M5 的 StandardScaler+LogisticRegression（贡献单位是 log-odds）
两者共用同一份特征清单（35 个技能等级）与同一套输入校验，换后端不改调用方。

为什么解释（贡献）要放在包里
--------------------------
M6 的验收是"explain 单条命令，等式误差 <1e-6"。等式能成立的前提是：
贡献之和必须等于模型输出，而不是等于另一套仿制的分数。所以贡献只能从
**评分用的同一批权重**里算出来，不能在 CLI 里另算一遍。
matcher 后端下这点是成立的：`score = Σ(w·达标度)/Σw` 本身就是可加的，
单项贡献 = `w_s·达标度_s/Σw`，Σ贡献 恰好等于 score（基准值 0：空画像全项未达成）。
线性后端（M5）下对应 SHAP 的 `φ_j = w_j(x_j - E[x_j])`，基准值是 log-odds 的基线。
两种后端对外的结构一致，只是 `contribution_unit` 不同。

安全边界
--------
`model.pkl` 是 pickle，反序列化等于执行代码。本模块只加载**本仓 pack_bundle.py
产出的包**，不接受外部来源的 pkl；`load_bundle` 校验不通过一律拒绝加载。
"""

from __future__ import annotations

import csv
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from ..core.settings import get_settings
from . import matcher

logger = logging.getLogger(__name__)

# 包格式版本。一旦 meta.json 的字段含义变了就 +1，老包会被拒绝加载而不是"猜着读"。
BUNDLE_VERSION = "1.0.0"

# 支持的推理后端。matcher = 规则加权；linear = M5 训练出的线性模型。
BACKENDS = ("matcher", "linear")

# 输入文件（samples.csv）的列约定。
# 长表而不是宽表：一行一个「用户 × 技能」，35 个技能不用写 35 列，
# 以后技能表加一条也不用改样例文件。缺列是必须报错的——这是 M7 的验收动作。
REQUIRED_COLUMNS = ("user_id", "skill_id", "self_level")
OPTIONAL_COLUMNS = ("evidence_level",)

# 自评等级范围，与 data_contract 2.2 一致
LEVEL_MIN = 0
LEVEL_MAX = 4

# 默认模型包位置（backend/models/bundle）。产物不入库，见 .gitignore。
DEFAULT_BUNDLE_DIR = get_settings().data_dir.parent / "models" / "bundle"


class BundleInputError(ValueError):
    """输入数据不合格：缺列、类型错、越界、未知技能。

    单独立一个异常类型而不是直接 ValueError：CLI 要把它和"程序自己写错了"区分开，
    前者打印人话并 exit 2，后者应该带着栈崩出来——不然真 bug 会被当成"用户输入问题"糊过去。
    """


class BundleLoadError(RuntimeError):
    """包加载校验不通过（版本/特征清单/数据指纹对不上）。拒绝推理比带着错的前提算分好。"""


# ---------------------------------------------------------------------------
# 一、指纹与元数据
# ---------------------------------------------------------------------------
def data_fingerprint() -> dict:
    """当前三表的数据指纹（版本 + sha256），取自 data/manifest.json。"""
    manifest_path = get_settings().data_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return {
        "dataset_version": manifest.get("version"),
        "sha256": {
            name: info.get("sha256") for name, info in manifest.get("files", {}).items()
        },
    }


@dataclass(frozen=True)
class BundleMeta:
    """包的身份证。字段就是清单要求的"版本/特征清单/决策规则/贡献单位/数据指纹/训练指纹"。"""

    bundle_version: str
    created_at: str
    backend: str
    model_version: str
    feature_names: list[str]
    contribution_unit: str
    decision_rule: dict
    data_fingerprint: dict
    training_fingerprint: dict

    def to_dict(self) -> dict:
        return {
            "bundle_version": self.bundle_version,
            "created_at": self.created_at,
            "backend": self.backend,
            "model_version": self.model_version,
            "feature_names": list(self.feature_names),
            "contribution_unit": self.contribution_unit,
            "decision_rule": dict(self.decision_rule),
            "data_fingerprint": dict(self.data_fingerprint),
            "training_fingerprint": dict(self.training_fingerprint),
        }


# ---------------------------------------------------------------------------
# 二、输入读取与校验
# ---------------------------------------------------------------------------
def current_feature_names(occupation_requirements: list[dict]) -> list[str]:
    """特征清单 = 知识库里出现过的技能 ID（升序）。

    用真实出现过的技能而不是写死 35 个：数据包换代时清单跟着变，
    包的校验才有意义——写死的话新旧包的特征清单永远"相等"，校验等于没有。
    """
    names = {
        skill["skill_id"]
        for item in occupation_requirements
        for skill in (item.get("skills") or [])
    }
    return sorted(names)


def read_samples(path: Path | str) -> list[dict]:
    """读 samples.csv 成画像列表，坏输入抛 BundleInputError 并指明**哪一列/哪一行**。

    校验顺序是刻意的：先验列、再验行。缺列时逐行报错只会刷 100 条一样的消息，
    而缺列恰恰是最常见的输入错误（验收动作就是"删掉其中一列"）。

    返回：[{"user_id": ..., "skills": [{"skill_id","self_level","evidence_level"}]}]
    """
    path = Path(path)
    if not path.is_file():
        raise BundleInputError(f"输入文件不存在：{path}")

    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        header = tuple(reader.fieldnames or ())
        if not header:
            raise BundleInputError(f"输入文件是空的：{path}")

        missing = [column for column in REQUIRED_COLUMNS if column not in header]
        if missing:
            raise BundleInputError(
                f"{path.name} 缺少必需列：{'、'.join(missing)}。"
                f"当前列为：{'、'.join(header)}；"
                f"约定列为：{'、'.join(REQUIRED_COLUMNS)}（可选：{'、'.join(OPTIONAL_COLUMNS)}）"
            )

        profiles: dict[str, dict] = {}
        for lineno, row in enumerate(reader, start=2):  # 第 1 行是表头
            user_id = (row.get("user_id") or "").strip()
            skill_id = (row.get("skill_id") or "").strip()
            if not user_id or not skill_id:
                raise BundleInputError(f"第 {lineno} 行 user_id 或 skill_id 为空")

            level = _parse_level(row.get("self_level"), lineno, path.name)

            profile = profiles.setdefault(user_id, {"user_id": user_id, "skills": []})
            profile["skills"].append(
                {
                    "skill_id": skill_id,
                    "self_level": level,
                    # 证据等级只影响 status 文案，不影响分数；缺省按 none（自述无证据）
                    "evidence_level": (row.get("evidence_level") or "none").strip() or "none",
                }
            )

    if not profiles:
        raise BundleInputError(f"{path.name} 里没有任何画像行（只有表头？）")
    return list(profiles.values())


def _parse_level(raw: Any, lineno: int, filename: str) -> int:
    """self_level 必须是 0~4 的整数。字符串 "3" 接受，"3.0"/"abc"/9 一律报错。

    为什么连 "3.0" 也拒：JSON/CSV 里 3.0 通常意味着上游把整数算成了浮点，
    这次能截断成 3，下次可能就是 3.7 被静默截断成 3。彩票式容错不如当场报错。
    """
    text = ("" if raw is None else str(raw)).strip()
    if text == "":
        raise BundleInputError(f"{filename} 第 {lineno} 行 self_level 为空，必须是 {LEVEL_MIN}~{LEVEL_MAX} 的整数")
    try:
        level = int(text)
    except ValueError as exc:
        raise BundleInputError(
            f"{filename} 第 {lineno} 行 self_level={text!r} 不是整数"
        ) from exc
    if not LEVEL_MIN <= level <= LEVEL_MAX:
        raise BundleInputError(
            f"{filename} 第 {lineno} 行 self_level={level} 超出允许范围 [{LEVEL_MIN}, {LEVEL_MAX}]"
        )
    return level


# ---------------------------------------------------------------------------
# 三、打包与加载
# ---------------------------------------------------------------------------
def build_bundle(
    dest: Path | str = DEFAULT_BUNDLE_DIR,
    *,
    backend: str = "matcher",
    occupation_requirements: list[dict],
    model_path: Path | str | None = None,
) -> BundleMeta:
    """生成一个模型包：写 meta.json（+ 线性后端时拷 model.pkl）。

    当前只支持 backend="matcher"。linear 需要 M5 的 model.pkl，届时把 model_path
    传进来即可——这样"包"的接口不用改，M5 合入时只换素材不换壳。
    """
    if backend not in BACKENDS:
        raise ValueError(f"未知后端 {backend!r}，可选：{BACKENDS}")
    if backend == "linear" and model_path is None:
        raise ValueError(
            "linear 后端需要 M5 训练出的 model.pkl（backend/scripts/train.py）。"
            "模型未就绪时请用 backend='matcher'——这也是清单允许的过渡形态。"
        )

    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)

    if backend == "matcher":
        contribution_unit = "score"
        training_fingerprint = {
            "label_source": "matcher-v1 规则加权（无监督，权重=importance_norm×idf）",
            "seed": None,
            "trained_at": None,
            "artifact": None,
            "note": "规则后端没有训练过程，训练指纹如实留空；M5 的线性模型落地后这里填种子与训练时间",
        }
        model_version = matcher.MODEL_VERSION
    else:  # pragma: no cover - M5 合入后才会走到
        contribution_unit = "log_odds"
        training_fingerprint = {
            "label_source": "matcher-v1 生成弱标签",
            "seed": None,
            "trained_at": None,
            "artifact": "model.pkl",
        }
        model_version = "linear-v1"
        (dest / "model.pkl").write_bytes(Path(model_path).read_bytes())  # type: ignore[arg-type]

    meta = BundleMeta(
        bundle_version=BUNDLE_VERSION,
        created_at=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        backend=backend,
        model_version=model_version,
        feature_names=current_feature_names(occupation_requirements),
        contribution_unit=contribution_unit,
        decision_rule={
            "mode": "rank_top_k",
            "top_k": matcher.TOP_K_DEFAULT,
            "threshold": None,
            "diversity_theta": matcher.DIVERSITY_THETA,
            "note": "matcher 后端无概率输出，决策=按匹配分降序取前 top_k；阈值由验证集给定后写入 threshold",
        },
        data_fingerprint=data_fingerprint(),
        training_fingerprint=training_fingerprint,
    )
    (dest / "meta.json").write_text(
        json.dumps(meta.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    logger.info("模型包已生成：%s（backend=%s）", dest, backend)
    return meta


@dataclass
class Bundle:
    """加载好、校验过的模型包。用完即弃，不要跨请求复用可变状态。"""

    path: Path
    meta: BundleMeta
    occupation_requirements: list[dict] = field(default_factory=list)
    _index: dict | None = None

    def index(self) -> dict:
        """matcher 索引（懒构建）：权重口径与在线服务完全同源（都走 matcher.build_index）。"""
        if self._index is None:
            self._index = _index_from_requirements(self.occupation_requirements)
        return self._index

    def _reject_unknown_skills(self, profile: dict) -> None:
        """技能必须落在**本包的特征清单**里。

        这里刻意不查知识库全表（35 条）：模型输入空间是"被职业引用过的 33 条"，
        另外 2 条（Equipment Selection / Installation）没有任何职业引用，
        传进来会被 matcher 静默忽略、贡献 0 分却显示 200——正是项目里反复踩的
        "数据没生效但没人知道"。所以判据取包内清单，超出即报错。
        """
        unknown = sorted(
            {item["skill_id"] for item in profile.get("skills") or []}
            - set(self.meta.feature_names)
        )
        if unknown:
            raise BundleInputError(
                f"skill_id 不在模型包特征清单内：{'、'.join(unknown)}"
                f"（包内 {len(self.meta.feature_names)} 条）。"
                "知识库里有、但没有任何职业引用的技能不进模型输入；"
                "若这是新加的技能，先重新打包（backend/scripts/pack_bundle.py）。"
            )

    def predict(self, profile: dict, top_k: int | None = None) -> dict:
        """一条画像 → 预测 + 决策 + 解释。解释与预测用同一批权重，等式天然闭合。"""
        self._reject_unknown_skills(profile)
        top_k = int(self.meta.decision_rule.get("top_k") or matcher.TOP_K_DEFAULT) if top_k is None else top_k
        results = matcher.recommend_from_index(
            self.index(),
            {"user_id": profile.get("user_id"), "skills": profile.get("skills") or []},
            top_k=top_k,
            diversity_theta=float(self.meta.decision_rule.get("diversity_theta") or matcher.DIVERSITY_THETA),
        )
        if not results:
            return {
                "user_id": profile.get("user_id"),
                "prediction": None,
                "decision": {"mode": self.meta.decision_rule.get("mode"), "reason": "没有任何职业可排"},
                "explanation": None,
            }

        top = results[0]
        contributions, base, exact_score = self._explain_top1(profile, top["occupation_id"])
        # 与 matcher 自己的分数对账：两边算出来不一致说明权重口径漂了，
        # 这时宁可当场报错，也不要拿一份"解释得很漂亮但和目标不一致"的贡献去答辩。
        rounded = round(exact_score, 3)
        if abs(rounded - float(top["match_score"])) > 1e-9:
            raise RuntimeError(
                f"解释与预测不一致：按贡献合计 score={rounded}，matcher 给出 {top['match_score']}。"
                "权重口径漂移了，先对齐 matcher 再出解释。"
            )

        return {
            "user_id": profile.get("user_id"),
            "prediction": {
                "occupation_id": top["occupation_id"],
                "occupation_name": top["occupation_name"],
                "score": rounded,
                "rank": 1,
            },
            "decision": {
                "mode": self.meta.decision_rule.get("mode"),
                "top_k": top_k,
                "threshold": self.meta.decision_rule.get("threshold"),
                "candidates": len(results),
                "note": self.meta.decision_rule.get("note"),
            },
            "explanation": {
                "unit": self.meta.contribution_unit,
                "base": base,
                "contributions": contributions,
                "closure_error": abs(base + sum(item["contribution"] for item in contributions) - exact_score),
                "top1_score": exact_score,
            },
        }

    def _explain_top1(self, profile: dict, occupation_id: str) -> tuple[list[dict], float, float]:
        """逐技能贡献：c_s = w_s·达标度_s / Σw，基准值 = 空画像下的同一职业分数。

        Σ c_s 恰好等于该职业的 match_score（同分母、同权重、同达标度），
        所以 base + Σ贡献 - score 只会有浮点误差，不会"差一点"。
        """
        group = self.index()["by_occupation"][occupation_id]
        levels = {item["skill_id"]: int(item["self_level"]) for item in profile.get("skills") or []}
        total_weight = float(group["weight"].sum())

        contributions: list[dict] = []
        base = 0.0
        score = 0.0
        for row in group.itertuples(index=False):
            weight = float(row.weight)
            required = int(row.required_level)
            level = levels.get(row.skill_id, 0)
            achievement = matcher.achievement(level, required)
            share = weight * achievement / total_weight if total_weight else 0.0
            base += weight * matcher.achievement(0, required) / total_weight if total_weight else 0.0
            score += share
            contributions.append(
                {
                    "skill_id": row.skill_id,
                    "skill_name": getattr(row, "skill_name", row.skill_id),
                    "level": level,
                    "required_level": required,
                    "achievement": round(achievement, 4),
                    "weight": round(weight, 4),
                    "contribution": share,
                }
            )

        # 只留真正起作用的项（贡献为 0 的技能列出来只会稀释重点），按贡献降序
        effective = [item for item in contributions if abs(item["contribution"]) > 0]
        effective.sort(key=lambda item: item["contribution"], reverse=True)
        return effective, base, score


def _index_from_requirements(occupation_requirements: list[dict]) -> dict:
    """把 service 组装好的职业-技能要求转成 matcher 的索引结构。

    与 inference._prepare 同一口径：importance 用原始 IM(1~5)，required_level 用整数。
    走 matcher.build_index 而不是自己算权重，是为了"离线包"和"在线服务"永远同一套权重——
    自己再写一遍 (IM-1)/4 × idf，两处一改就是两个分数。
    """
    import pandas as pd

    rows: list[dict] = []
    names: dict[str, str] = {}
    skill_names: dict[str, str] = {}
    for item in occupation_requirements:
        occupation_id = item["occupation_id"]
        names[occupation_id] = item.get("occupation_name") or occupation_id
        for skill in item.get("skills") or []:
            rows.append(
                {
                    "occupation_id": occupation_id,
                    "skill_id": skill["skill_id"],
                    "importance": float(skill["importance"]),
                    "required_level": int(skill["required_level"]),
                }
            )
            skill_names[skill["skill_id"]] = skill.get("skill_name") or skill["skill_id"]

    relations = pd.DataFrame(rows)
    return matcher.build_index(relations, names, skill_names)


def load_bundle(
    path: Path | str,
    *,
    occupation_requirements: list[dict],
) -> Bundle:
    """加载并校验模型包。任一项对不上就拒绝加载。

    三条校验对应清单缺口④「版本/清单对不上拒绝加载」：
      1. bundle_version —— 格式版本，字段含义变过就不认老包；
      2. feature_names  —— 特征清单必须与当前知识库的技能集合一致，否则输入维度对不上；
      3. data_fingerprint —— 三表 sha256 必须与当前数据一致，否则"用旧权重解释新数据"。
    校验失败一律抛 BundleLoadError，不降级、不猜。
    """
    path = Path(path)
    meta_path = path / "meta.json"
    if not meta_path.is_file():
        raise BundleLoadError(f"模型包不存在：{meta_path}（先跑 backend/scripts/pack_bundle.py）")

    raw = json.loads(meta_path.read_text(encoding="utf-8"))
    try:
        meta = BundleMeta(
            bundle_version=raw["bundle_version"],
            created_at=raw["created_at"],
            backend=raw["backend"],
            model_version=raw["model_version"],
            feature_names=list(raw["feature_names"]),
            contribution_unit=raw["contribution_unit"],
            decision_rule=dict(raw["decision_rule"]),
            data_fingerprint=dict(raw["data_fingerprint"]),
            training_fingerprint=dict(raw["training_fingerprint"]),
        )
    except KeyError as exc:
        raise BundleLoadError(f"meta.json 缺字段：{exc}（包不完整，重新生成）") from exc

    if meta.bundle_version != BUNDLE_VERSION:
        raise BundleLoadError(
            f"包版本 {meta.bundle_version} 与本代码支持的 {BUNDLE_VERSION} 不一致，"
            "重新跑 backend/scripts/pack_bundle.py"
        )
    if meta.backend not in BACKENDS:
        raise BundleLoadError(f"未知后端 {meta.backend!r}，本代码只支持 {BACKENDS}")

    requirements = occupation_requirements
    expected_features = current_feature_names(requirements)
    if sorted(meta.feature_names) != expected_features:
        missing = sorted(set(expected_features) - set(meta.feature_names))[:5]
        extra = sorted(set(meta.feature_names) - set(expected_features))[:5]
        raise BundleLoadError(
            "特征清单与当前知识库不一致："
            f"包里缺 {missing or '无'}、包里多 {extra or '无'}；"
            f"包内 {len(meta.feature_names)} 条 / 当前 {len(expected_features)} 条。"
            "数据换代后要重新打包，不要拿旧包解释新数据。"
        )

    current_fp = data_fingerprint()
    if meta.data_fingerprint.get("sha256") != current_fp.get("sha256"):
        raise BundleLoadError(
            "数据指纹不一致：包内 "
            f"{meta.data_fingerprint.get('dataset_version')} / 当前 {current_fp.get('dataset_version')}。"
            "三表被替换过，旧包算出来的分数已经不代表当前数据。"
        )

    logger.info("模型包已加载：%s（backend=%s, unit=%s）", path, meta.backend, meta.contribution_unit)
    return Bundle(path=path, meta=meta, occupation_requirements=requirements)

def ensure_bundle(
    path: Path | str,
    *,
    occupation_requirements: list[dict],
    auto_build: bool = True,
) -> Bundle:
    """加载包；不存在时按 matcher 后端现建一个（再加载）。

    为什么允许"自动建"：M5 的 model.pkl 还没落地，清单也写明先用 matcher 建立。
    如果 CLI 硬性要求先跑一次 pack_bundle.py，验收命令就不是一条了——
    `predict.py --input samples.csv` 直接报"包不存在"会让人以为代码坏了。
    所以这里缺包就建，并在日志里写清"用的是规则后端"，不假装有模型。
    """
    path = Path(path)
    if auto_build and not (path / "meta.json").is_file():
        logger.warning("模型包不存在，按 matcher 后端现建一个：%s", path)
        build_bundle(path, backend="matcher", occupation_requirements=occupation_requirements)
    return load_bundle(path, occupation_requirements=occupation_requirements)
