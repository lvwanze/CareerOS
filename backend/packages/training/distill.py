# -*- coding: utf-8 -*-
"""蒸馏训练层：合成画像 → matcher 伪标签 → sklearn Pipeline → 指标与决策规则。

口径声明（同步写进 reports/train_report.md 与 docs/model_card.md）：
    当前没有真实用户交互数据，训练标签来自 matcher-v1 的确定性规则打分
    （行为克隆 / 知识蒸馏）。模型学的是"逼近教师排序"，不是"预测真实用户偏好"。
    任何把本模型指标当成真实用户效果的说法都不成立。

为什么不直接调 recommend_from_index 造标签：
    4200 个画像 × 28 个职业的逐条 dict 组装代价高，训练几分钟内跑不完。
    这里用 index 里同一份 weight 列做向量化打分，再与生产入口做一致性测试
    （tests/test_training_pipeline.py），保证"训练用的是同一套打分口径"。
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from packages.training import train_config
from packages.training.feature_source import read_table
from packages.training.matcher import build_index

SKILL_LEVEL_MIN = 0
SKILL_LEVEL_MAX = 4
# 训练参数统一从 backend/configs/training.json 读取（见 train_config.py），
# 模块常量保留原名以兼容既有导入；值与历史硬编码逐位相同。
DEFAULT_SEED = train_config.DEFAULTS.seed
K_OPTIONS = train_config.DEFAULTS.k_options
# 决策规则：在验证集上取"Hit@K 达到 K=8 时 98% 的最小 K"，兼顾召回与列表长度
K_EFFICIENCY = train_config.DEFAULTS.k_efficiency
LABEL_SOURCE = "matcher-v1 规则打分（行为克隆 / 蒸馏），非真实用户数据"


@dataclass(frozen=True)
class KnowledgeAssets:
    """三张冻结表的只读快照 + 稳定的 ID 顺序（决定特征列顺序）。"""

    occupations: pd.DataFrame
    skills: pd.DataFrame
    relations: pd.DataFrame
    skill_ids: tuple[str, ...]
    occupation_ids: tuple[str, ...]
    occupation_names: dict[str, str]
    skill_names: dict[str, str]


def load_assets(data_dir: Path) -> KnowledgeAssets:
    """读入 data/processed 三表。data_dir 由调用方传入（默认 backend/data）。

    行数/值域的口径校验交给 M1 验收测试；这里只拦"引用不到主表"的结构错误，
    否则训练会用一半数据悄悄跑完，报告却看不出异常。
    """
    processed = Path(data_dir) / "processed"
    # 列清单来自 configs/feature_catalog.yaml（feature_source 校验表头后 usecols）。
    occupations = read_table(processed, "occupations.csv", dtype=str)
    skills = read_table(processed, "skills.csv", dtype=str)
    relations = read_table(
        processed,
        "occupation_skills.csv",
        dtype={"occupation_id": str, "skill_id": str},
    )
    relations["importance"] = relations["importance"].astype(float)
    relations["required_level"] = relations["required_level"].astype(int)

    occupation_ids = tuple(occupations["occupation_id"])
    skill_ids = tuple(skills["skill_id"])
    unknown_occupations = set(relations["occupation_id"]) - set(occupation_ids)
    unknown_skills = set(relations["skill_id"]) - set(skill_ids)
    if unknown_occupations or unknown_skills:
        raise ValueError(
            f"关联表引用不到主表：occupations={sorted(unknown_occupations)} skills={sorted(unknown_skills)}"
        )

    return KnowledgeAssets(
        occupations=occupations,
        skills=skills,
        relations=relations,
        skill_ids=skill_ids,
        occupation_ids=occupation_ids,
        occupation_names=dict(zip(occupations["occupation_id"], occupations["name"])),
        skill_names=dict(zip(skills["skill_id"], skills["name"])),
    )


def build_scoring_index(assets: KnowledgeAssets) -> dict:
    """复用 matcher.build_index，权重/idf/排序逻辑与线上完全同源。"""
    return build_index(
        assets.relations,
        dict(assets.occupation_names),
        dict(assets.skill_names),
    )


def generate_profiles(
    assets: KnowledgeAssets,
    index: dict,
    per_occupation: int,
    seed: int,
) -> list[dict]:
    """围绕每个职业生成画像：其要求技能按 required±抖动，另加少量随机技能。

    这样每个职业都有足够"像它的用户"作为正例，避免 28 个类里少数类缺样本。
    纯随机画像会让大部分标签集中在要求技能少的职业上。
    """
    rng = np.random.default_rng(seed)
    by_occupation = index["by_occupation"]
    all_skills = list(assets.skill_ids)

    profiles: list[dict] = []
    for occupation_id in assets.occupation_ids:
        group = by_occupation[occupation_id]
        requirements = list(zip(group["skill_id"], group["required_level"].astype(int)))
        required_ids = {skill_id for skill_id, _ in requirements}

        for i in range(per_occupation):
            levels: dict[str, int] = {}
            for skill_id, required in requirements:
                if rng.random() < 0.85:
                    delta = int(rng.choice([-2, -1, 0, 0, 0, 0, 1]))
                    levels[skill_id] = int(np.clip(required + delta, SKILL_LEVEL_MIN, SKILL_LEVEL_MAX))
            for skill_id in all_skills:
                if skill_id not in required_ids and rng.random() < 0.12:
                    levels[skill_id] = int(rng.integers(SKILL_LEVEL_MIN, SKILL_LEVEL_MAX + 1))
            profiles.append(
                {
                    "user_id": f"syn-{occupation_id}-{i}",
                    "skills": [
                        {"skill_id": skill_id, "self_level": level, "evidence_level": "self"}
                        for skill_id, level in sorted(levels.items())
                    ],
                }
            )
    return profiles


def build_feature_matrix(profiles: list[dict], skill_ids: tuple[str, ...]) -> np.ndarray:
    """画像 → (n_profiles, n_skills) 矩阵；未出现的技能按 0 级。

    特征只有自评等级：matcher 打分也只读等级（证据只影响状态标签），
    多塞证据特征会让模型去拟合一条教师根本没用到的信号，解释口径也说不清。
    """
    position = {skill_id: j for j, skill_id in enumerate(skill_ids)}
    matrix = np.zeros((len(profiles), len(skill_ids)), dtype=np.float64)
    for i, profile in enumerate(profiles):
        for item in profile["skills"]:
            j = position.get(item["skill_id"])
            if j is not None:
                matrix[i, j] = item["self_level"]
    return matrix


def teacher_score_matrix(matrix: np.ndarray, index: dict, occupation_ids: tuple[str, ...]) -> np.ndarray:
    """向量化教师打分：Σ(w×min(level/req,1)) / Σw，与 matcher 同口径。"""
    by_occupation = index["by_occupation"]
    # 位置表随 index 一起传，避免依赖 assets 的列顺序
    skill_order = {skill_id: j for j, skill_id in enumerate(index["skill_names"])}
    scores = np.zeros((matrix.shape[0], len(occupation_ids)), dtype=np.float64)
    for col, occupation_id in enumerate(occupation_ids):
        group = by_occupation[occupation_id]
        columns = np.array([skill_order[s] for s in group["skill_id"]])
        required = np.maximum(group["required_level"].to_numpy(dtype=float), 1.0)
        weights = group["weight"].to_numpy(dtype=float)
        achievement = np.minimum(matrix[:, columns] / required, 1.0)
        scores[:, col] = achievement @ weights / weights.sum()
    return scores


def rank_rows(scores: np.ndarray, occupation_ids: tuple[str, ...]) -> list[list[str]]:
    """按 (-score, id) 排序——与 matcher 的稳定排序口径一致。"""
    ids = np.asarray(occupation_ids)
    rankings: list[list[str]] = []
    for row in scores:
        order = np.lexsort((ids, -row))
        rankings.append([str(ids[i]) for i in order])
    return rankings


def teacher_rankings_reference(index: dict, profiles: list[dict], occupation_count: int) -> list[list[str]]:
    """生产入口的慢速参照实现，只给一致性测试用（不参与训练）。"""
    from packages.training.matcher import recommend_from_index

    rankings: list[list[str]] = []
    for profile in profiles:
        results = recommend_from_index(index, profile, top_k=occupation_count, diversity_theta=1.0)
        rankings.append([item["occupation_id"] for item in results])
    return rankings


def stratified_split(
    labels: list[str],
    seed: int,
    ratios: tuple[float, float, float] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """按标签分层切分，小数据（每类几十条）下验证/测试集也覆盖全部类别。

    ratios 缺省取训练配置（backend/configs/training.json）里的 split_ratios。
    """
    ratios = ratios if ratios is not None else train_config.DEFAULTS.split_ratios
    rng = np.random.default_rng(seed)
    label_array = np.asarray(labels)
    train_idx: list[np.ndarray] = []
    val_idx: list[np.ndarray] = []
    test_idx: list[np.ndarray] = []
    for label in sorted(set(labels)):
        indices = np.where(label_array == label)[0]
        rng.shuffle(indices)
        n = len(indices)
        n_train = max(1, int(n * ratios[0]))
        n_val = max(1, int(n * ratios[1]))
        if n_train + n_val >= n:
            n_train = max(1, n - 2)
            n_val = 1
        train_idx.append(indices[:n_train])
        val_idx.append(indices[n_train : n_train + n_val])
        test_idx.append(indices[n_train + n_val :])
    return (
        np.sort(np.concatenate(train_idx)),
        np.sort(np.concatenate(val_idx)),
        np.sort(np.concatenate(test_idx)),
    )


def build_pipeline(seed: int, max_iter: int | None = None, c: float | None = None):
    """预处理与模型同一个 Pipeline：训练和推理走完全相同的变换链。

    超参缺省取训练配置：logistic_max_iter / logistic_c。
    """
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    max_iter = max_iter if max_iter is not None else train_config.DEFAULTS.logistic_max_iter
    c = c if c is not None else train_config.DEFAULTS.logistic_c
    return Pipeline(
        steps=[
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(max_iter=max_iter, C=c, random_state=seed)),
        ]
    )


def build_comparison_tree(seed: int, max_depth: int | None = None):
    """第二个学习模型（X1 同口径对比用）：决策树。

    与蒸馏模型共用同一切分、同一测试集、同一指标函数，只作为报告里的对照行，
    不随模型包导出——线上与 predict.py 仍只认 LogisticRegression 蒸馏包。
    树的非线性归纳偏置与线性模型不同，用来验证"换模型排序质量怎么变"这个问题
    至少有两个真实数据点，而不是只有一个模型加两个不学习的基线。
    max_depth 缺省取训练配置：tree_max_depth。
    """
    from sklearn.pipeline import Pipeline
    from sklearn.tree import DecisionTreeClassifier

    max_depth = max_depth if max_depth is not None else train_config.DEFAULTS.tree_max_depth
    return Pipeline(steps=[("model", DecisionTreeClassifier(max_depth=max_depth, random_state=seed))])


def hit_at_k(ranking: list[str], label: str, k: int) -> float:
    return 1.0 if label in ranking[:k] else 0.0


def reciprocal_rank(ranking: list[str], label: str) -> float:
    try:
        return 1.0 / (ranking.index(label) + 1)
    except ValueError:
        return 0.0


def ndcg_at_k(ranking: list[str], teacher: list[str], k: int) -> float:
    """以教师完整排序为分级相关性（第 1 名最相关），衡量模型前 K 与教师的一致性。"""
    total = len(teacher)
    relevance = {occupation_id: (total - rank) / total for rank, occupation_id in enumerate(teacher)}
    dcg = sum(
        relevance.get(occupation_id, 0.0) / math.log2(position + 2)
        for position, occupation_id in enumerate(ranking[:k])
    )
    ideal = sorted(relevance.values(), reverse=True)[:k]
    idcg = sum(value / math.log2(position + 2) for position, value in enumerate(ideal))
    return dcg / idcg if idcg else 0.0


def evaluate_rankings(
    rankings: list[list[str]],
    teacher_rankings: list[list[str]],
    k: int = 5,
) -> dict:
    """四个指标同口径评估；标签取教师排序第 1 名。"""
    labels = [teacher[0] for teacher in teacher_rankings]
    n = len(rankings)
    return {
        "top1_agreement": round(sum(1.0 for r, label in zip(rankings, labels) if r[0] == label) / n, 4),
        "hit_at_5": round(sum(hit_at_k(r, label, 5) for r, label in zip(rankings, labels)) / n, 4),
        "mrr": round(sum(reciprocal_rank(r, label) for r, label in zip(rankings, labels)) / n, 4),
        "ndcg_at_5": round(sum(ndcg_at_k(r, t, 5) for r, t in zip(rankings, teacher_rankings)) / n, 4),
    }


def random_baseline_rankings(occupation_ids: tuple[str, ...], n: int, seed: int) -> list[list[str]]:
    rng = np.random.default_rng(seed)
    ids = list(occupation_ids)
    return [[ids[i] for i in rng.permutation(len(ids))] for _ in range(n)]


def popularity_baseline_ranking(train_labels: list[str], occupation_ids: tuple[str, ...]) -> list[str]:
    """训练集标签频次降序的固定排序——"永远推最热门职业"的朴素策略。"""
    frequency = {occupation_id: 0 for occupation_id in occupation_ids}
    for label in train_labels:
        frequency[label] = frequency.get(label, 0) + 1
    return sorted(occupation_ids, key=lambda occupation_id: (-frequency.get(occupation_id, 0), occupation_id))


def select_k(
    val_rankings: list[list[str]],
    val_teacher: list[list[str]],
    k_options: tuple[int, ...] | None = None,
    efficiency: float | None = None,
) -> dict:
    """决策规则：验证集上选 K，不碰测试集。

    k_options / efficiency 缺省取训练配置；criterion 文案随配置自动更新。
    """
    k_options = k_options if k_options is not None else train_config.DEFAULTS.k_options
    efficiency = efficiency if efficiency is not None else train_config.DEFAULTS.k_efficiency
    labels = [teacher[0] for teacher in val_teacher]
    hits = {
        str(k): round(sum(hit_at_k(r, label, k) for r, label in zip(val_rankings, labels)) / len(labels), 4)
        for k in k_options
    }
    best = max(hits.values())
    chosen = min(k for k in k_options if hits[str(k)] >= efficiency * best)
    return {
        "type": "top_k",
        "k": chosen,
        "options": list(k_options),
        "hit_at_k_on_validation": hits,
        "criterion": f"验证集 Hit@K 达到 K={max(k_options)} 时 Hit 的 {efficiency:.0%} 的最小 K",
        "selected_on": "validation",
    }


def load_zh_skill_names(data_dir: Path) -> dict[str, str]:
    """参考层中文技能名；文件缺失返回空表（报告/解释回退英文名），不影响训练。"""
    path = Path(data_dir) / "reference" / "skill_name_zh.csv"
    if not path.is_file():
        return {}
    import csv

    with path.open(encoding="utf-8-sig", newline="") as file:
        return {
            row["skill_id"]: row["name_zh"]
            for row in csv.DictReader(file)
            if row.get("skill_id") and row.get("name_zh")
        }


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def data_fingerprint(data_dir: Path) -> dict:
    """三张输入表的实际 sha256 + manifest 声明值，两者不一致在报告里显式标出。"""
    processed = Path(data_dir) / "processed"
    files = ("occupations.csv", "skills.csv", "occupation_skills.csv")
    computed = {name: file_sha256(processed / name) for name in files}
    manifest_path = Path(data_dir) / "manifest.json"
    declared: dict[str, str] = {}
    manifest_version = None
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_version = manifest.get("version")
        declared = {name: manifest.get("files", {}).get(name, {}).get("sha256") for name in files}
    matches = all(declared.get(name) == computed.get(name) for name in files)
    return {
        "manifest_version": manifest_version,
        "sha256_computed": computed,
        "sha256_declared": declared,
        "matches_manifest": matches,
    }


def config_fingerprint(config: dict) -> str:
    payload = json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def dependency_versions() -> dict:
    import platform

    import sklearn

    return {
        "python": platform.python_version(),
        "scikit-learn": sklearn.__version__,
        "numpy": np.__version__,
        "pandas": pd.__version__,
    }


def render_markdown(report: dict) -> str:
    """由 report dict 生成一页 Markdown，数字全部来自同一份计算结果。"""
    metrics = report["metrics"]
    baseline_random = metrics["baselines"]["random"]
    baseline_popularity = metrics["baselines"]["popularity"]
    model = metrics["model"]
    comparison_tree = metrics.get("comparison_model")
    decision = report["decision_rule"]
    data = report["data"]
    splits = data["splits"]

    lines = [
        "# 训练与评估报告（matcher 蒸馏 v1）",
        "",
        "> 本报告由 `backend/scripts/train_distill.py` 生成，不要手改；删掉后重跑内容不变。",
        "",
        "## 0. 口径声明",
        "",
        f"- 标签来源：**{report['meta']['label_source']}**。",
        "- 本模型学的是「逼近 matcher-v1 的排序」，不是「预测真实用户偏好」；"
        "指标数字只说明蒸馏拟合程度，不能当作线上效果。",
        "",
        "## 1. 数据与特征",
        "",
        f"- 知识库：{data['occupation_count']} 职业 / {data['skill_count']} 技能 / {data['relation_count']} 条关联"
        f"（manifest v{data['fingerprint']['manifest_version']}，"
        f"sha256 与 manifest {'一致' if data['fingerprint']['matches_manifest'] else '不一致（见 JSON）'}）。",
        f"- 合成画像 {report['meta']['n_profiles']} 条（每职业 {report['meta']['per_occupation']} 条，"
        f"种子 {report['meta']['seed']}）：要求技能按 required±抖动，另加 12% 随机技能。",
        f"- 切分：训练 {splits['train']} / 验证 {splits['validation']} / 测试 {splits['test']}（按标签分层）。",
        f"- 特征：{data['skill_count']} 个技能的自评等级（0–4），未填写按 0。",
        "",
        "## 2. 方法",
        "",
        "```",
        "Pipeline(StandardScaler → LogisticRegression("
        f"max_iter={train_config.DEFAULTS.logistic_max_iter}, C={train_config.DEFAULTS.logistic_c}))",
        "```",
        "",
        "预处理与模型同一个 Pipeline，训练 / 推理共用，导出后由 `predict.py` 原样加载。",
        "",
        "## 3. 指标（测试集，只评估一次）",
        "",
        "| 排序策略 | Top-1 一致率 | Hit@5 | MRR | NDCG@5 |",
        "|---|---|---|---|---|",
        f"| **蒸馏模型** | {model['top1_agreement']} | {model['hit_at_5']} | {model['mrr']} | {model['ndcg_at_5']} |",
    ]
    if comparison_tree:
        lines.append(
            f"| 决策树（对比模型） | {comparison_tree['top1_agreement']} | {comparison_tree['hit_at_5']} "
            f"| {comparison_tree['mrr']} | {comparison_tree['ndcg_at_5']} |"
        )
    lines.extend(
        [
            f"| 随机排序基线 | {baseline_random['top1_agreement']} | {baseline_random['hit_at_5']} "
            f"| {baseline_random['mrr']} | {baseline_random['ndcg_at_5']} |",
            f"| 热度排序基线 | {baseline_popularity['top1_agreement']} | {baseline_popularity['hit_at_5']} "
            f"| {baseline_popularity['mrr']} | {baseline_popularity['ndcg_at_5']} |",
            "",
            "主指标为 Hit@5（教师 Top-1 落在模型前 5 的比例），所有策略同口径并排。"
            f"决策树（`DecisionTreeClassifier(max_depth={train_config.DEFAULTS.tree_max_depth})`）为非线性对照："
            "同切分、同测试集、同指标，"
            "用来区分「线性模型欠拟合」与「任务本身难」；它只出现在报告里，不随模型包导出。",
            "",
            "## 4. 决策规则（验证集定，随模型保存）",
            "",
            f"- 候选 K：{decision['options']}；验证集 Hit@K：{decision['hit_at_k_on_validation']}。",
            f"- 规则：{decision['criterion']} → 选定 **K = {decision['k']}**。",
            "- K 与规则写入模型包 `bundle_meta.json`，推理入口按包内 K 输出推荐条数。",
            "",
            "## 5. 复现与确定性",
            "",
            "```bash",
            "python backend/scripts/train_distill.py",
            "```",
            "",
            "固定随机种子、JSON 键排序、浮点四舍五入到 4 位；删除 `reports/` 后重跑，两份报告（JSON / MD）逐字节一致。"
            "蜂群图是 matplotlib 渲染产物，字节可能随渲染环境不同而变（视觉内容一致），不承诺逐字节一致。",
            f"配置指纹：`{report['config_fingerprint']}`；依赖版本：{report['dependencies']}。",
            "",
            "## 6. 局限",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in report["limitations"])
    if report.get("explanation"):
        explanation = report["explanation"]
        lines.extend(
            [
                "",
                "## 7. 特征解释摘要（SHAP，top-1 预测类的对数几率）",
                "",
                f"> 背景：{explanation['background']}；单位 logit（预测类的对数几率）。",
                "",
                "| 排名 | 特征 | mean\\|SHAP\\| | 置换重要性排名 |",
                "|---|---|---|---|",
            ]
        )
        for rank, item in enumerate(explanation["top_features"], start=1):
            lines.append(f"| {rank} | {item['feature']} | {item['mean_abs_shap']} | {item['permutation_rank']} |")
        lines.extend(["", explanation["comparison"], ""])
    return "\n".join(lines) + "\n"
