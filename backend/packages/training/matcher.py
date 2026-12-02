# -*- coding: utf-8 -*-
"""职业-技能匹配算法：数据加载、加权打分、Top-K 推荐。

本模块只依赖 pandas / numpy，不依赖 FastAPI，符合 docs/development.md
「training 通过稳定的算法调用接口向 service 提供推理能力」的约定。

对外入口
--------
recommend(profile, top_k=5, diversity_theta=0.90) -> list[dict]
    输入用户画像，返回按 match_score 降序排列的推荐结果列表。
    返回条数在 [0, top_k] 之间，不保证等于 top_k。

输出字段严格遵循 docs/data_contract.md：
    3.5 Recommendation：occupation_id / occupation_name / match_score /
        matched_skills / skills_to_improve / skills_to_verify /
        recommendation_reasons
    3.6 SkillGap：skill_id / current_level / required_level / gap / status
        （额外附带 skill_name，仅为前端展示，不改变契约）
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import numpy as np
import pandas as pd
from packages.training.feature_source import read_table
from packages.training.model_config import ACTIVE_CONFIG

# 相对导入（.. = packages）而不是 from packages.core.settings import ...：
# ruff 的 first-party 探测依赖目录结构，绝对写法在 Windows 与 CI 的 Linux 上
# 会被判成不同分组、要求不同的空行，本机全绿而 CI 报 I001。相对导入固定归 local 组。
from ..core.settings import get_settings

logger = logging.getLogger(__name__)

# backend/data/processed
# 数据目录统一取 core.settings（ADR-011 复审条件③：数据入口收敛到一处），
# 本模块不再用 parents[N] 自己推。换机器、换人 clone、换启动目录都不受影响，
# 因为 settings 是按 core/settings.py 的文件位置算的。
DATA_DIR = get_settings().processed_dir

# 数据目录覆盖开关。默认不设置 → 用上面的 DATA_DIR（生产行为不变）；
# 测试要用 tmp_path 里的三张小表时，设 KNOWLEDGE_DATA_DIR=<含三张 csv 的目录>。
# 注意：覆盖逻辑只在 DATA_DIR 之上叠加运行时解析，不重新引入 parents[...] 推算——
# 全仓推算点只剩 core/settings.py 一处，架构测试 test_data_dir_not_scattered 只放行它。
DATA_DIR_ENV = "KNOWLEDGE_DATA_DIR"


def resolve_data_dir() -> Path:
    """运行时解析三张冻结表所在目录（环境变量优先，未设则回退基线常量）。

    之所以要做成函数而不是模块级常量：pytest 的 monkeypatch.setenv 发生在
    import 之后，若目录在 import 时就固定，测试注入的小表根本读不到。
    """
    override = os.environ.get(DATA_DIR_ENV, "").strip()
    return Path(override) if override else DATA_DIR


# 模型版本号，供 service 层写入 RecommendResponse.model_version
MODEL_VERSION = ACTIVE_CONFIG.model_version

# ---- 算法超参：唯一来源是 model_config.py，本模块只读不写 ----
# 这里保留同名模块级常量，是为了让 `from packages.training.matcher import
# DIVERSITY_THETA` 这类既有引用（service、测试、脚本）不用改；
# 值本身一律从 ACTIVE_CONFIG 取，禁止在此处另写字面量——两处各写一份就会漂。
TOP_K_DEFAULT = ACTIVE_CONFIG.top_k_default
DIVERSITY_THETA = ACTIVE_CONFIG.diversity_theta  # Jaccard 超过该值只保留分数高的
LEVEL_MIN = ACTIVE_CONFIG.level_min  # 用户自评等级下限
LEVEL_MAX = ACTIVE_CONFIG.level_max  # 用户自评等级上限（data_contract 2.2）

# 状态枚举，与 data_contract.md 3.6 一致
STATUS_MASTERED = "mastered"
STATUS_IMPROVE = "needs_improvement"
STATUS_VERIFY = "needs_verification"

# 能力证据枚举。契约 3.1 只写了 str、第 8 节把具体枚举列为待确认，
# 本模块先按下面这一版执行，等服务层定稿后同步。
#
# 归一化规则：先 strip + lower，再查白名单；
# 缺失 / null / 空串 / 纯空白 / 未知值，一律按 EVIDENCE_NONE 处理。
# 方向是「宁可判待验证」——无效值不能把技能误判成 mastered，
# 否则前端拼错一个词，用户就凭空多出一批「已达标」。
EVIDENCE_NONE = "none"
EVIDENCE_LEVELS = frozenset(
    {
        EVIDENCE_NONE,  # 无证据（默认）
        "self",  # 用户自述
        "course",  # 课程 / 培训
        "project",  # 项目经历
        "work",  # 工作 / 实习
        "certificate",  # 证书 / 认证
        "test",  # 客观测试
    }
)

# 模块级缓存：首次调用时装载，之后直接复用，避免每个请求都读盘。
# 按数据目录分键：KNOWLEDGE_DATA_DIR 在不同测试里指向不同 tmp_path，
# 单值缓存会让后一份小表命中前一份的索引，golden 断言全部错位。
_CACHE: dict[str, dict] = {}


# --------------------------------------------------------------------------
# 一、数据加载与预处理
# --------------------------------------------------------------------------
def _build_index(relations: pd.DataFrame, names: dict, skill_names: dict) -> dict:
    """从关联表构建打分索引，不读盘。

    抽出来的目的：service 层已经把三张表组装成 occupation_requirements 了，
    再让算法自己读一遍 CSV 就重复了。有了这个入口，两条路径共用同一套
    权重计算和切片逻辑，不会出现「离线评估一套、在线服务另一套」。

    Args:
        relations: 至少含 occupation_id / skill_id / importance / required_level
        names: occupation_id -> 职业名
        skill_names: skill_id -> 技能名
    """
    relations = relations.copy()
    relations["importance"] = relations["importance"].astype(float)
    relations["required_level"] = relations["required_level"].astype(int)
    relations["skill_name"] = relations["skill_id"].map(skill_names)

    # ---- 权重 w = importance_norm × idf ----
    # importance 归一化到 0~1：原始 O*NET IM 是 1~5，按 (IM-1)/4 压缩。
    # 端点取自 model_config，默认值与历史硬编码一致，故分数不变。
    relations["importance_norm"] = (
        relations["importance"] - ACTIVE_CONFIG.importance_min
    ) / ACTIVE_CONFIG.importance_span

    # IDF 用平滑写法 log((smooth+N)/(smooth+df))+offset。
    # 若直接用 log(N/(1+df))，覆盖全部职业的通用技能会得到负值（约 -0.035），
    # 意味着"掌握这项技能反而扣分"，逻辑上不成立。
    n_occupation = relations["occupation_id"].nunique()
    skill_occurrence = relations.groupby("skill_id")["occupation_id"].nunique()
    smooth = ACTIVE_CONFIG.idf_smooth
    idf = (
        np.log((smooth + n_occupation) / (smooth + relations["skill_id"].map(skill_occurrence)))
        + ACTIVE_CONFIG.idf_offset
    )

    relations["weight"] = relations["importance_norm"] * idf

    # 按重要度降序排一次，保证 reasons 优先取重要的技能
    relations = relations.sort_values(["occupation_id", "weight"], ascending=[True, False]).reset_index(drop=True)

    by_occupation = {oid: g for oid, g in relations.groupby("occupation_id")}
    skill_sets = {oid: set(g["skill_id"]) for oid, g in by_occupation.items()}

    return {
        "relations": relations,
        "by_occupation": by_occupation,
        "skill_sets": skill_sets,
        "names": names,
        "skill_names": skill_names,
    }


def _load_data() -> dict:
    """读入三张表并完成权重预计算，按数据目录分键缓存在 _CACHE 中。

    同为一份目录的重复调用返回同一对象（缓存命中）；不同目录（如各测试
    的 tmp_path 小表）各存各的，不会串数据。写入用 _CACHE[key] = ... 原地
    改字典，不需要 global——只有对变量整体重新赋值才需要声明。

    返回 dict：
        occupations  DataFrame  职业表
        skills       DataFrame  技能表
        relations    DataFrame  关联表（已附加 weight 列）
        by_occupation dict[str, DataFrame]  按职业预切分，避免每次重新 groupby
        skill_sets   dict[str, set[str]]    职业技能集合，用于 Jaccard 去重
        names        dict[str, str]         occupation_id -> 职业名
        skill_names  dict[str, str]         skill_id -> 技能名
    """
    data_dir = resolve_data_dir()
    cache_key = str(data_dir)
    if cache_key in _CACHE:
        return _CACHE[cache_key]

    logger.info("首次加载职业技能知识库：%s", data_dir)

    # 职业表和技能表整表按字符串读，避免 SOC 码、ElementID 被数值化。
    # 列清单来自 configs/feature_catalog.yaml（feature_source 校验表头后 usecols）。
    occupations = read_table(data_dir, "occupations.csv", dtype=str)
    skills = read_table(data_dir, "skills.csv", dtype=str)

    # 关联表只把两个 ID 列设为 str，数值列让 pandas 自行推断
    relations = read_table(
        data_dir,
        "occupation_skills.csv",
        dtype={"occupation_id": str, "skill_id": str},
    )
    relations["importance"] = relations["importance"].astype(float)
    relations["required_level"] = relations["required_level"].astype(int)

    # 把技能名挂到关联表上，打分循环里直接取用，避免每行再去查字典
    skill_name_map = dict(zip(skills["skill_id"], skills["name"]))
    names_map = dict(zip(occupations["occupation_id"], occupations["name"]))

    index = _build_index(relations, names_map, skill_name_map)
    # 这两张原始表只有冒烟测试用来看 shape，算法本身不依赖，补在索引上
    index["occupations"] = occupations
    index["skills"] = skills

    logger.info(
        "知识库加载完成：%d 个职业 / %d 个技能 / %d 条关联",
        len(occupations),
        len(skills),
        len(index["relations"]),
    )
    _CACHE[cache_key] = index
    return index


# --------------------------------------------------------------------------
# 二、单项技能的判定与达标度
# --------------------------------------------------------------------------
def _normalize_evidence(value) -> str:
    """把任意 evidence_level 入参归一成白名单里的值。

    Args:
        value: 原始入参，可能是 None、空串、带空白、大小写混杂或未知字符串。

    Returns:
        EVIDENCE_LEVELS 中的某一个值，无法识别时返回 EVIDENCE_NONE。

    未识别值只告警、不抛异常，这是本模块作为「被直接调用」时的防御：
    matcher 可能被脚本、离线任务、单元测试直接使用，不该因为一个证据字段
    就让整批计算中断。告警用于留痕，避免前端传错枚举值静默变成「无证据」。

    注意与 API 层的分工：self_level 的范围、evidence_level 的枚举都由 service 层
    SkillInput 校验（StrictInt 0~4 / Literal 7 值），非法入参在进入本模块前即 422，
    不会走到本函数。本函数的宽容只服务直接调用场景（脚本、离线任务、单元测试），
    不构成对外的静默降级：HTTP 链路上的脏值已被上层拦住，到不了这里。
    """
    if value is None:
        return EVIDENCE_NONE
    text = str(value).strip().lower()
    if not text:
        return EVIDENCE_NONE
    if text in EVIDENCE_LEVELS:
        return text
    logger.warning("未知 evidence_level=%r，按无证据处理", value)
    return EVIDENCE_NONE


def _achievement(self_level: int, required_level: int) -> float:
    """技能达成度，取值 [0, 1]。

    超过要求时封顶（默认 1.0）——多出来的能力不给额外加分，避免"刷级"刷高匹配度。
    封顶值来自 model_config.achievement_cap，默认与历史硬编码一致。
    """
    cap = ACTIVE_CONFIG.achievement_cap
    if required_level <= 0:
        return cap
    return min(self_level / required_level, cap)


def _status_of(self_level: int, required_level: int, evidence_level: str) -> str:
    """三档状态判定，注意顺序。

    1. 等级为 0（含未填写）：needs_improvement —— 无论有没有证据，能力都不够
    2. 有等级但证据缺失：needs_verification —— 「Self 说会，但拿不出东西」
    3. 等级达标：mastered
    4. 其余：needs_improvement

    若先判等级再判证据，则"自评 4 级但无证据"会落到 mastered，
    needs_verification 这一档几乎永远不会触发。
    """
    if self_level <= 0:
        return STATUS_IMPROVE
    if evidence_level == "none":
        return STATUS_VERIFY
    if self_level >= required_level:
        return STATUS_MASTERED
    return STATUS_IMPROVE


# --------------------------------------------------------------------------
# 三、单个职业打分
# --------------------------------------------------------------------------
def _score_occupation(group: pd.DataFrame, user_skills: dict) -> tuple[float, list]:
    """对一个职业的全部要求技能做加权求和，返回 (匹配分数, 差距明细列表)。

    match_score = Σ(w × 达标度) / Σw
    分母用「该职业挂载技能的权重和」，因此 1.0 是可达的（全部达标即为满分）。

    每条 gap 附 `contribution = w_i × 达成度_i / Σw`，即该技能对总分的贡献。
    这是纯代数拆分、不是近似：`Σ contribution == match_score`（浮点误差 1e-15 量级），
    基准值为 0。线上解释直接用这份数字，不再训第二个模型来「解释」规则打分。
    """
    numerator = 0.0
    denominator = 0.0
    gaps = []
    weighted: list[float] = []

    for row in group.itertuples(index=False):
        weight = row.weight
        denominator += weight

        self_level, evidence_level = user_skills.get(row.skill_id, (0, "none"))
        achievement = _achievement(self_level, row.required_level)
        weighted_achievement = weight * achievement
        numerator += weighted_achievement
        weighted.append(weighted_achievement)

        gaps.append(
            {
                "skill_id": row.skill_id,
                "skill_name": row.skill_name,
                "current_level": int(self_level),
                "required_level": int(row.required_level),
                "gap": int(max(0, row.required_level - self_level)),
                "status": _status_of(int(self_level), int(row.required_level), evidence_level),
            }
        )

    score = numerator / denominator if denominator > 0 else 0.0

    # 第二遍才填贡献：分母要等全部技能累加完才知道
    for gap, value in zip(gaps, weighted):
        gap["contribution"] = (value / denominator) if denominator > 0 else 0.0

    return score, gaps


def _jaccard(occupation_a: str, occupation_b: str, skill_sets: dict) -> float:
    """两个职业技能集合的 Jaccard 相似度，用于剔除高度同质的职业。"""
    set_a = skill_sets.get(occupation_a, set())
    set_b = skill_sets.get(occupation_b, set())
    union = set_a | set_b
    if not union:
        return 0.0
    return len(set_a & set_b) / len(union)


def _build_reasons(gaps: list, limit: int | None = None) -> list:
    """生成推荐依据：优先说已达标的，其次说缺口大的。

    limit 为 None 时取 model_config.reason_limit；两条上限
    （已达标条数、最小缺口）同样来自配置，默认与历史行为一致。
    """
    cap = ACTIVE_CONFIG.reason_limit if limit is None else limit
    mastered_cap = ACTIVE_CONFIG.reason_mastered_limit
    gap_threshold = ACTIVE_CONFIG.reason_gap_threshold

    reasons = []
    for item in gaps:
        if item["status"] == STATUS_MASTERED and len(reasons) < mastered_cap:
            reasons.append(f"{item['skill_name']} 已达标")
    for item in gaps:
        if item["status"] == STATUS_IMPROVE and item["gap"] >= gap_threshold and len(reasons) < cap:
            reasons.append(f"{item['skill_name']} 还差 {item['gap']} 级")
    return reasons


# --------------------------------------------------------------------------
# 四、对外入口
# --------------------------------------------------------------------------
def _normalize_profile(profile: dict, index: dict | None = None) -> dict:
    """把画像里的技能列表转成 {skill_id: (self_level, evidence_level)}。

    同时做三件事：等级校验、未知技能过滤、重复技能后写覆盖。

    index 由调用方传入时用它的技能白名单，避免为了校验再读一次盘；
    不传则回落到本地缓存。
    """
    data = index if index is not None else _load_data()
    known_skill_ids = set(data["skill_names"])

    raw_skills = profile.get("skills") or []
    user_skills = {}
    for item in raw_skills:
        skill_id = item.get("skill_id")
        if not skill_id:
            logger.warning("技能条目缺少 skill_id，已忽略：%r", item)
            continue
        if skill_id not in known_skill_ids:
            logger.warning("未知 skill_id，已忽略：%s", skill_id)
            continue

        self_level = int(item.get("self_level", 0))
        if not LEVEL_MIN <= self_level <= LEVEL_MAX:
            raise ValueError(f"技能 {skill_id} 的自评等级 {self_level} 超出允许范围 [{LEVEL_MIN}, {LEVEL_MAX}]")
        user_skills[skill_id] = (
            self_level,
            _normalize_evidence(item.get("evidence_level")),
        )

    return user_skills


def recommend_from_index(
    index: dict,
    profile: dict,
    top_k: int = TOP_K_DEFAULT,
    diversity_theta: float = DIVERSITY_THETA,
) -> list:
    """在给定索引上计算推荐，不读盘。

    index 由 _build_index 生成；service 层已把三张表组装好时，自己构一个
    同样的结构传进来即可，不必让算法再读一遍 CSV。
    返回结构与 recommend 完全一致。
    """
    data = index
    user_skills = _normalize_profile(profile, index)

    if top_k <= 0:
        return []

    scored = []
    for occupation_id, group in data["by_occupation"].items():
        score, gaps = _score_occupation(group, user_skills)
        scored.append((score, occupation_id, gaps))

    # 全精度排序，最后才 round，避免四舍五入后并列导致顺序不稳定
    scored.sort(key=lambda x: (-x[0], x[1]))

    picked_ids = []
    results = []
    for score, occupation_id, gaps in scored:
        if len(results) >= top_k:
            break
        # 相似职业去重：与已入选的任一职业 Jaccard 过高则跳过，
        # 否则 Software Developers 与 Blockchain Engineers 会同时占据前二
        if any(_jaccard(occupation_id, picked, data["skill_sets"]) > diversity_theta for picked in picked_ids):
            continue

        picked_ids.append(occupation_id)
        results.append(
            {
                "occupation_id": occupation_id,
                "occupation_name": data["names"][occupation_id],
                "match_score": round(float(score), 3),
                "matched_skills": [g["skill_id"] for g in gaps if g["status"] == STATUS_MASTERED],
                "skills_to_improve": [g["skill_id"] for g in gaps if g["status"] == STATUS_IMPROVE],
                "skills_to_verify": [g["skill_id"] for g in gaps if g["status"] == STATUS_VERIFY],
                "recommendation_reasons": _build_reasons(gaps),
                "skill_gaps": gaps,
            }
        )

    logger.info(
        "推荐完成：输入 %d 项技能，返回 %d 个职业，最高分 %s",
        len(user_skills),
        len(results),
        results[0]["match_score"] if results else "N/A",
    )
    return results


def recommend(
    profile: dict,
    top_k: int = TOP_K_DEFAULT,
    diversity_theta: float = DIVERSITY_THETA,
) -> list:
    """根据用户画像推荐 Top-K 职业（读本地 data/processed，供离线使用）。

    参数
    ----
    profile : dict
        形如 {"user_id": "...", "skills": [{"skill_id": ..., "self_level": 3,
        "evidence_level": "project"}, ...]}
    top_k : int
        期望返回条数，默认 5。上界由调用方控制，算法内部不写死常量。
    diversity_theta : float
        相似职业剔除阈值，Jaccard 超过该值的职业只保留分数高的一个。
        默认 0.90。设为 >= 1.0 即关闭去重（任何两职业都不会超过 1.0）。

    返回
    ----
    list[dict]，每项包含 data_contract 3.5 规定的七个字段，外加 skill_gaps。

    条数约定：返回长度在 [0, top_k] 之间，**不保证等于 top_k**。
    去重后可选出的职业数量是有限的（theta=0.90 时最多 25 个），
    若 top_k 超过该上限则实际返回更少。调用方与前端必须按
    「最多 top_k 张卡片」渲染，不能写死 top_k。

    排序：按 match_score 降序；分数相同时按 occupation_id 升序，保证结果确定。

    在线服务请走 recommend_from_index，把已组装好的数据传进去，
    避免同一份数据被读两次。
    """
    return recommend_from_index(_load_data(), profile, top_k, diversity_theta)


# 公开别名：service 层要自己构建索引时用这个，不要直接 import 带下划线的名字
build_index = _build_index
# 同理：模型包（bundle.py）算"逐技能贡献"时要用同一套达标度公式，
# 自己再抄一遍 min(level/required, 1) 迟早漂。这里只放行这一个纯函数。
achievement = _achievement


__all__ = [
    "recommend",
    "recommend_from_index",
    "build_index",
    "MODEL_VERSION",
    "TOP_K_DEFAULT",
    "DIVERSITY_THETA",
    "EVIDENCE_LEVELS",
    "EVIDENCE_NONE",
]
