"""合成画像 → matcher 伪标签 → Pipeline 训练与离线评估。

用途：把规则打分核（``matcher``）当作教师，用它的输出当伪标签训练一个可学习的
排序模型。答辩口径是「蒸馏」，不是「用真实标签监督」——没有任何真实用户标注，
教师是唯一的 ground truth 来源。

一条命令跑完（cwd 任意，脚本自己定位 backend/）：

    python backend/scripts/train.py

产物：
    reports/train_metrics.json   机器可读，含 meta 与 K∈{3,5,8} 三档指标
    reports/train_metrics.md     答辩可直接贴的指标表

设计取舍（写在这里，免得后面被问「为什么这么做」）：

1. **画像按职业要求生成，再打噪声**。纯随机画像会让 matcher 的输出退化——技能表
   只有 35 个通用认知技能，随机组合下几乎每个职业都「差不多」，伪标签本身不可信。
   按目标职业的 required_level 造画像，再随机删技能、扰动等级、混入无关技能，
   才能得到有区分度的教师排序。
2. **pointwise 二分类，不是 listwise**。样本是 (画像, 职业) 对，标签来自教师是否
   把该职业排进前 K。这样普通 LogisticRegression 就能用，不需要 LTR 库。
3. **特征里同时给画像、职业、以及两者的交互**。只给画像学不到职业差异，只给职业
   则退化成热度基线；交互项（达成度、覆盖率）才是排序信号所在。
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:  # 直接 python scripts/train.py 时补上 backend 入口
    sys.path.insert(0, str(BACKEND_ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from packages.training.matcher import (  # noqa: E402
    DIVERSITY_THETA,
    LEVEL_MAX,
    LEVEL_MIN,
    MODEL_VERSION,
    recommend,
)
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

PROCESSED_DIR = BACKEND_ROOT / "data" / "processed"
DEFAULT_OUT_DIR = BACKEND_ROOT.parent / "reports"

SEED = 20261201
EVAL_KS = (3, 5, 8)
PRIMARY_K = 5
PER_OCCUPATION_TRAIN = 40
PER_OCCUPATION_VAL = 10
NEG_PER_PROFILE = 5
LABEL_TOP_K = 8
RANDOM_REPEATS = 20

EVIDENCE_CHOICES = ("none", "self", "course", "project", "work", "certificate", "test")
EVIDENCE_WEIGHTS = (0.05, 0.45, 0.20, 0.20, 0.07, 0.02, 0.01)


# --------------------------------------------------------------------------
# 数据与特征
# --------------------------------------------------------------------------
def load_tables() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """读三张成品表，缺失直接报错。"""
    files = {
        "occupations": "occupations.csv",
        "occupation_skills": "occupation_skills.csv",
        "skills": "skills.csv",
    }
    frames: dict[str, pd.DataFrame] = {}
    for name, filename in files.items():
        path = PROCESSED_DIR / filename
        if not path.is_file():
            raise FileNotFoundError(f"缺少成品表：{path}")
        frames[name] = pd.read_csv(path)
    return frames["occupations"], frames["occupation_skills"], frames["skills"]


def build_matrices(relations: pd.DataFrame, skill_ids: Sequence[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """把长表转成「职业 × 技能」的 required_level 与 importance 矩阵，缺失填 0。"""
    level = relations.pivot_table(
        index="occupation_id", columns="skill_id", values="required_level", aggfunc="max"
    )
    weight = relations.pivot_table(
        index="occupation_id", columns="skill_id", values="importance", aggfunc="max"
    )
    level = level.reindex(columns=list(skill_ids)).fillna(0.0)
    weight = weight.reindex(columns=list(skill_ids)).fillna(0.0)
    return level, weight


def synthesize_profiles(
    rng: random.Random,
    occupations: Sequence[str],
    level_matrix: pd.DataFrame,
    skill_ids: Sequence[str],
    per_occupation: int,
) -> list[dict[str, Any]]:
    """按目标职业的要求生成画像，再加噪声制造真实感。

    噪声三件事：删掉 0~30% 的要求技能（学生没学全）、等级上下浮动 1（自评偏差）、
    混入 0~2 条该职业不要求的技能（简历杂项）。
    """
    profiles: list[dict[str, Any]] = []
    for occupation_id in occupations:
        required = level_matrix.loc[occupation_id]
        owned = [sid for sid in skill_ids if required[sid] > 0]
        if not owned:
            continue
        for _ in range(per_occupation):
            keep_ratio = rng.uniform(0.7, 1.0)
            keep = max(3, int(round(len(owned) * keep_ratio)))
            chosen = rng.sample(owned, min(keep, len(owned)))

            skills = []
            for skill_id in chosen:
                base = int(required[skill_id])
                level = base + rng.choice((-1, 0, 0, 0, 0, 1))
                level = max(LEVEL_MIN, min(LEVEL_MAX, level))
                if level <= 0:
                    continue
                skills.append(
                    {
                        "skill_id": skill_id,
                        "self_level": level,
                        "evidence_level": rng.choices(EVIDENCE_CHOICES, weights=EVIDENCE_WEIGHTS, k=1)[0],
                    }
                )

            extras = [sid for sid in skill_ids if required[sid] == 0]
            for skill_id in rng.sample(extras, min(rng.randint(0, 2), len(extras))):
                skills.append(
                    {
                        "skill_id": skill_id,
                        "self_level": rng.randint(1, 3),
                        "evidence_level": "self",
                    }
                )

            if not skills:
                continue
            profiles.append({"profile": {"skills": skills}, "source_occupation": occupation_id})
    return profiles


def _profile_levels(profile: dict[str, Any], skill_ids: Sequence[str]) -> np.ndarray:
    """把画像摊平成 35 维自评等级向量。"""
    index = {sid: i for i, sid in enumerate(skill_ids)}
    vector = np.zeros(len(skill_ids), dtype=float)
    for item in profile.get("skills", []):
        position = index.get(str(item.get("skill_id")))
        if position is not None:
            vector[position] = float(item.get("self_level", 0))
    return vector


def featurize(
    self_vec: np.ndarray,
    required_vec: np.ndarray,
    weight_vec: np.ndarray,
) -> np.ndarray:
    """单对 (画像, 职业) 的特征：画像侧 + 职业侧 + 交互 + 聚合。

    交互项是排序信号的主体：``达成度 = min(自评/要求, 1)``。聚合项补上「覆盖了多少
    职业要求」这类只有跨技能求和才能体现的信息。
    """
    has_req = required_vec > 0
    achievement = np.where(has_req, np.minimum(self_vec / np.maximum(required_vec, 1.0), 1.0), 0.0)
    covered = has_req & (self_vec > 0)
    coverage = float(covered.sum() / max(has_req.sum(), 1))
    mean_achievement = float(achievement[has_req].mean()) if has_req.any() else 0.0
    gap_count = float(np.clip(required_vec - self_vec, 0, None)[has_req].sum())
    covered_weight = float((weight_vec * covered).sum() / max(weight_vec.sum(), 1e-9))
    extras = np.array([coverage, mean_achievement, gap_count, covered_weight], dtype=float)
    return np.concatenate([self_vec, required_vec, weight_vec, achievement, extras])


def teacher_ranking(profile: dict[str, Any], top_k: int) -> list[str]:
    """教师排序：直接调 matcher，保持与线上一致的默认参数。"""
    results = recommend(profile, top_k=top_k, diversity_theta=DIVERSITY_THETA)
    return [str(item["occupation_id"]) for item in results]


def build_dataset(
    rng: random.Random,
    profiles: Sequence[dict[str, Any]],
    occupations: Sequence[str],
    skill_ids: Sequence[str],
    level_matrix: pd.DataFrame,
    weight_matrix: pd.DataFrame,
) -> tuple[np.ndarray, np.ndarray]:
    """把画像转成 pointwise 训练样本。

    正例：教师前 ``LABEL_TOP_K`` 名里的职业；负例：随机取等量、且不在前 K 名的职业。
    """
    weight_scaled = weight_matrix / 5.0
    features: list[np.ndarray] = []
    labels: list[int] = []
    all_ids = list(occupations)
    level_rows = {oid: level_matrix.loc[oid].to_numpy(dtype=float) for oid in all_ids}
    weight_rows = {oid: weight_scaled.loc[oid].to_numpy(dtype=float) for oid in all_ids}

    for entry in profiles:
        profile = entry["profile"]
        self_vec = _profile_levels(profile, skill_ids)
        positive = teacher_ranking(profile, LABEL_TOP_K)
        if not positive:
            continue
        positive_set = set(positive)
        pool = [oid for oid in all_ids if oid not in positive_set]
        negatives = rng.sample(pool, min(NEG_PER_PROFILE, len(pool)))
        for occupation_id in positive:
            features.append(featurize(self_vec, level_rows[occupation_id], weight_rows[occupation_id]))
            labels.append(1)
        for occupation_id in negatives:
            features.append(featurize(self_vec, level_rows[occupation_id], weight_rows[occupation_id]))
            labels.append(0)
    if not features:
        raise RuntimeError("训练样本为空")
    return np.vstack(features), np.asarray(labels, dtype=int)


def predict_ranking(
    model: Pipeline,
    profile: dict[str, Any],
    occupations: Sequence[str],
    skill_ids: Sequence[str],
    level_matrix: pd.DataFrame,
    weight_matrix: pd.DataFrame,
) -> list[str]:
    """对全部职业打分并降序排列。"""
    weight_scaled = weight_matrix / 5.0
    self_vec = _profile_levels(profile, skill_ids)
    rows = [
        featurize(
            self_vec,
            level_matrix.loc[oid].to_numpy(dtype=float),
            weight_scaled.loc[oid].to_numpy(dtype=float),
        )
        for oid in occupations
    ]
    scores = model.predict_proba(np.vstack(rows))[:, 1]
    order = np.argsort(-scores, kind="stable")
    return [str(occupations[i]) for i in order]


# --------------------------------------------------------------------------
# 指标
# --------------------------------------------------------------------------
def hit_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    """学生前 k 名里只要有一个相关职业即记 1。

    调用方传的是「教师第一名」这个单一相关项，所以它等价于标准推荐指标
    Hit@K：主答案有没有进前 K。与 ``evaluation.py`` 的 Hit@5 同口径，
    两份报告的随机基线都应是 5/28 ≈ 17.9%，数字能对上。
    """
    return 1.0 if any(item in relevant for item in ranked[:k]) else 0.0


def recall_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    """教师给出的相关职业被学生前 k 名覆盖了多少。"""
    if not relevant:
        return 0.0
    return len(set(ranked[:k]) & relevant) / len(relevant)


def reciprocal_rank(ranked: Sequence[str], relevant: set[str]) -> float:
    """第一个相关职业的名次倒数，未命中记 0。"""
    for position, item in enumerate(ranked, start=1):
        if item in relevant:
            return 1.0 / position
    return 0.0


def ndcg_at_k(ranked: Sequence[str], teacher_order: Sequence[str], k: int) -> float:
    """以教师名次为分级相关度算 NDCG@k。

    相关度 rel = 教师排名越靠前越大（第 1 名 rel=K，第 K 名 rel=1，第 k 名之外为 0），
    增益取 ``2**rel - 1``，与标准 NDCG 一致。学生顺序若与教师完全一致则为 1.0。
    """
    gain = {
        occupation_id: float(2 ** (len(teacher_order) - i) - 1)
        for i, occupation_id in enumerate(teacher_order)
    }

    def dcg(items: Sequence[str]) -> float:
        total = 0.0
        for position, item in enumerate(items[:k], start=1):
            total += gain.get(item, 0.0) / float(np.log2(position + 1))
        return total

    ideal = dcg(teacher_order)
    return dcg(ranked) / ideal if ideal > 0 else 0.0


def evaluate(
    model: Pipeline,
    profiles: Sequence[dict[str, Any]],
    occupations: Sequence[str],
    skill_ids: Sequence[str],
    level_matrix: pd.DataFrame,
    weight_matrix: pd.DataFrame,
) -> dict[str, Any]:
    """对每个 K 各算一遍，返回 {"3": {...}, "5": {...}, "8": {...}, "n_profiles": n}。"""
    pairs: list[tuple[list[str], list[str]]] = []
    for entry in profiles:
        profile = entry["profile"]
        teacher = teacher_ranking(profile, max(EVAL_KS))
        if not teacher:
            continue
        student = predict_ranking(model, profile, occupations, skill_ids, level_matrix, weight_matrix)
        pairs.append((student, teacher))

    result: dict[str, Any] = {}
    for k in EVAL_KS:
        # Hit@K 只认教师第一名：教师 top-K 整组当相关集的话，随机都能拿 66%，
        # 指标没有区分度。Recall/MRR/NDCG 才用整组，衡量复现程度。
        hit = [hit_at_k(student, {teacher[0]}, k) for student, teacher in pairs]
        recall = [recall_at_k(student, set(teacher[:k]), k) for student, teacher in pairs]
        mrr = [reciprocal_rank(student, set(teacher[:k])) for student, teacher in pairs]
        ndcg = [ndcg_at_k(student, teacher[:k], k) for student, teacher in pairs]
        result[str(k)] = {
            "hit": float(np.mean(hit)) if hit else 0.0,
            "recall": float(np.mean(recall)) if recall else 0.0,
            "mrr": float(np.mean(mrr)) if mrr else 0.0,
            "ndcg": float(np.mean(ndcg)) if ndcg else 0.0,
        }
    result["n_profiles"] = len(pairs)
    return result


def baseline_metrics(
    profiles: Sequence[dict[str, Any]],
    occupations: Sequence[str],
    weight_matrix: pd.DataFrame,
    rng: random.Random,
) -> dict[str, dict[str, dict[str, float]]]:
    """两个对照基线：随机排序、按职业 Σimportance 的固定热度排序。"""
    heat = weight_matrix.sum(axis=1).sort_values(ascending=False)
    heat_order = [str(oid) for oid in heat.index]
    teachers = [ranking for ranking in (teacher_ranking(e["profile"], max(EVAL_KS)) for e in profiles) if ranking]

    def measure(make_ranking: Any, repeats: int = 1) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for k in EVAL_KS:
            hit, mrr, ndcg = [], [], []
            for teacher in teachers:
                for _ in range(repeats):
                    ranking = make_ranking()
                    hit.append(hit_at_k(ranking, {teacher[0]}, k))
                    mrr.append(reciprocal_rank(ranking, set(teacher[:k])))
                    ndcg.append(ndcg_at_k(ranking, teacher[:k], k))
            out[str(k)] = {
                "hit": float(np.mean(hit)) if hit else 0.0,
                "mrr": float(np.mean(mrr)) if mrr else 0.0,
                "ndcg": float(np.mean(ndcg)) if ndcg else 0.0,
            }
        return out

    return {
        # 随机排序重复多次取均值：单次的抽样波动会让 Hit@5 偏离理论 5/28，
        # 与 evaluation.py 的 17.9% 对不上，答辩时容易被追问「哪个对」。
        "random": measure(lambda: rng.sample(list(occupations), len(occupations)), RANDOM_REPEATS),
        "popularity": measure(lambda: list(heat_order)),
    }


# --------------------------------------------------------------------------
# 输出
# --------------------------------------------------------------------------
def render_markdown(payload: dict[str, Any]) -> str:
    meta = payload["meta"]
    lines = [
        "## 可学习排序模型（蒸馏自 matcher）训练与评估",
        "",
        f"- 教师：`{meta['model_version']}`（规则加权打分）",
        f"- 学生：`{meta['pipeline']}`，特征 {meta['feature_dim']} 维",
        f"- 训练画像 {meta['n_train_profiles']} 条 / 验证画像 {meta['n_val_profiles']} 条，"
        f"训练样本 {meta['n_train_samples']} 条（正负各半）",
        f"- 随机种子 {meta['seed']}，教师标签取前 {meta['label_top_k']} 名",
        "",
        "| K | Hit@K | Recall@K | MRR@K | NDCG@K |",
        "| ---: | ---: | ---: | ---: | ---: |",
    ]
    for k in EVAL_KS:
        item = payload["model"][str(k)]
        lines.append(
            f"| {k} | {item['hit'] * 100:.1f}% | {item['recall'] * 100:.1f}% | "
            f"{item['mrr']:.4f} | {item['ndcg']:.4f} |"
        )
    lines += [
        "",
        "对照基线（同一批验证画像、同一套教师标签）：",
        "",
        "| 基线 | Hit@5 | MRR@5 | NDCG@5 |",
        "| --- | ---: | ---: | ---: |",
    ]
    for name, label in (("random", "随机排序"), ("popularity", "技能热度（Σimportance）")):
        item = payload["baseline"][name][str(PRIMARY_K)]
        lines.append(f"| {label} | {item['hit'] * 100:.1f}% | {item['mrr']:.4f} | {item['ndcg']:.4f} |")
    lines += [
        "",
        "> 口径说明：教师是 matcher 的规则输出，不是真实用户标注。Hit@K 指教师第一名"
        "（主答案）是否出现在学生前 K 名；Recall@K 与 MRR@K 用教师前 K 名整组；"
        "NDCG@K 以教师名次作分级相关度。四种指标衡量的都是**学生复现教师排序的能力**，"
        "不代表线上推荐准确率。",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="合成画像 → matcher 伪标签 → Pipeline 训练与评估")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="报告输出目录")
    parser.add_argument("--seed", type=int, default=SEED, help="随机种子")
    parser.add_argument(
        "--per-occupation", type=int, default=PER_OCCUPATION_TRAIN, help="每个职业生成的训练画像数"
    )
    parser.add_argument(
        "--val-per-occupation", type=int, default=PER_OCCUPATION_VAL, help="每个职业的验证画像数"
    )
    parser.add_argument("--max-iter", type=int, default=1000, help="LogisticRegression 迭代上限")
    parser.add_argument("--quiet", action="store_true", help="只写文件，不打印")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    occupations_df, relations, skills_df = load_tables()
    skill_ids = [str(s) for s in skills_df["skill_id"]]
    occupations = [str(o) for o in occupations_df["occupation_id"]]
    level_matrix, weight_matrix = build_matrices(relations, skill_ids)

    rng_train = random.Random(args.seed)
    rng_val = random.Random(args.seed + 1)

    train_profiles = synthesize_profiles(rng_train, occupations, level_matrix, skill_ids, args.per_occupation)
    val_profiles = synthesize_profiles(rng_val, occupations, level_matrix, skill_ids, args.val_per_occupation)
    if not train_profiles or not val_profiles:
        raise RuntimeError("合成画像为空，检查 data/processed 三张表")

    features, labels = build_dataset(
        rng_train, train_profiles, occupations, skill_ids, level_matrix, weight_matrix
    )
    if len(set(labels.tolist())) < 2:
        raise RuntimeError("训练样本只有单一类别，教师标签失效，拒绝产出模型")

    model = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=args.max_iter, random_state=args.seed)),
        ]
    )
    model.fit(features, labels)

    model_metrics = evaluate(model, val_profiles, occupations, skill_ids, level_matrix, weight_matrix)
    baseline = baseline_metrics(val_profiles, occupations, weight_matrix, rng_val)

    meta: dict[str, Any] = {
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "model_version": MODEL_VERSION,
        "seed": args.seed,
        "feature_dim": int(features.shape[1]),
        "n_train_profiles": len(train_profiles),
        "n_val_profiles": int(model_metrics["n_profiles"]),
        "n_train_samples": int(len(labels)),
        "label_top_k": LABEL_TOP_K,
        "eval_ks": list(EVAL_KS),
        "primary_k": PRIMARY_K,
        "pipeline": "StandardScaler+LogisticRegression",
        "lr_max_iter": args.max_iter,
        "n_occupations": len(occupations),
        "n_skills": len(skill_ids),
        "metrics_by_k": {k: payload for k, payload in model_metrics.items() if k != "n_profiles"},
    }
    payload: dict[str, Any] = {
        "meta": meta,
        "model": {k: v for k, v in model_metrics.items() if k != "n_profiles"},
        "baseline": baseline,
    }

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "train_metrics.json"
    md_path = out_dir / "train_metrics.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(payload) + "\n", encoding="utf-8")

    if not args.quiet:
        print(render_markdown(payload))
        print(f"\n已写入 {json_path}")
        print(f"已写入 {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
