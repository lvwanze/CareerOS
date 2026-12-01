"""离线排序质量评估：Top-1 / Hit@K / MRR。

一条命令出指标表（cwd=backend）：

    python -m packages.training.evaluation

评估对象是 ``matcher.recommend`` 的排序结果，标注集见
``data/eval/relevance_cases.json``。标注方式为**弱标注**：画像按 O*NET
职业-技能要求构造，期望职业即画像的来源职业，因此算法有「看到答案」的
机会，指标属于上限估计。文件中同时存了一份 ``profile_generic``（只含
importance 最高的通用技能），用来量化「画像信息量不足」时的表现。

所有数字都可以重跑复现：随机基线用固定种子，标签置换用固定种子。
"""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Sequence

import pandas as pd
from packages.training.matcher import DATA_DIR, DIVERSITY_THETA, recommend

# 复用 matcher 已经定位好的 processed 目录，不另起一个 parents[...] 推算点：
# 架构测试要求数据目录推算点保持收敛，散落会让「数据在哪」变成多份口径。
CASES_PATH = DATA_DIR.parent / "eval" / "relevance_cases.json"
PROCESSED_DIR = DATA_DIR

DEFAULT_K = 5
DEFAULT_TRIALS = 20000
SEED = 20261201

Ranked = list[str]
Predictor = Callable[[dict[str, Any]], Ranked]

STRATUM_LABELS = {
    "few": "技能少（12-15 条）",
    "mid": "技能中（16-19 条）",
    "many": "技能多（20-24 条）",
}


# --------------------------------------------------------------------------
# 标注集与指标
# --------------------------------------------------------------------------
def load_cases(path: Path = CASES_PATH) -> list[dict[str, Any]]:
    """读标注集，缺字段或空集直接报错，不返回空结论。"""
    payload: Any = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"标注集格式错误：{path} 顶层应为对象")
    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"标注集为空：{path}")
    for case in cases:
        for field in ("case_id", "occupation_id", "profile"):
            if field not in case:
                raise ValueError(f"标注集缺少字段 {field}：{case.get('case_id')}")
    return cases


def ranks_of(orders: Sequence[Ranked], targets: Sequence[str], k: int) -> list[int]:
    """每例期望职业的排名；未进前 k 记 0。"""
    out = []
    for order, target in zip(orders, targets):
        top = order[:k]
        out.append(top.index(target) + 1 if target in top else 0)
    return out


def metrics_of(ranks: Sequence[int], k: int) -> dict[str, float]:
    """由排名序列算 Top-1 / Hit@K / MRR@K。"""
    total = len(ranks)
    if total == 0:
        raise ValueError("排名序列为空")
    top1 = sum(1 for r in ranks if r == 1) / total
    hitk = sum(1 for r in ranks if 1 <= r <= k) / total
    mrr = sum((1.0 / r) for r in ranks if r > 0) / total
    return {"top1": top1, "hitk": hitk, "mrr": mrr}


def evaluate(predict: Predictor, cases: Sequence[dict[str, Any]], k: int) -> dict[str, Any]:
    """跑一遍预测并返回总体指标与逐例明细。"""
    orders = [predict(case) for case in cases]
    targets = [str(case["occupation_id"]) for case in cases]
    ranks = ranks_of(orders, targets, k)
    detail = [
        {
            "case_id": case["case_id"],
            "occupation_name": case.get("occupation_name", targets[i]),
            "stratum": case.get("stratum", "unknown"),
            "rank": ranks[i],
            "top1_name": orders[i][0] if orders[i] else "",
        }
        for i, case in enumerate(cases)
    ]
    return {"ranks": ranks, "metrics": metrics_of(ranks, k), "detail": detail}


def stratified(detail: Sequence[dict[str, Any]], k: int) -> dict[str, dict[str, float]]:
    """按 strata 分组算指标，用于暴露「职业技能数越多越难命中」的偏差。"""
    buckets: dict[str, list[int]] = defaultdict(list)
    for item in detail:
        buckets[str(item["stratum"])].append(int(item["rank"]))
    return {name: metrics_of(ranks, k) for name, ranks in sorted(buckets.items())}


# --------------------------------------------------------------------------
# 三个基线
# --------------------------------------------------------------------------
def matcher_predictor(
    profile_key: str = "profile",
    top_k: int = 28,
    diversity_theta: float = DIVERSITY_THETA,
) -> Predictor:
    """把 matcher.recommend 包成「画像 -> 职业 ID 排序」的预测函数。

    diversity_theta 设 >= 1.0 即关闭相似职业去重，用于区分「打分排不上」与
    「打分对了但被去重剔除」这两种未命中。
    """

    def predict(case: dict[str, Any]) -> Ranked:
        profile = case.get(profile_key)
        if not isinstance(profile, dict):
            raise ValueError(f"{case.get('case_id')} 缺少画像字段 {profile_key}")
        results = recommend(profile, top_k=top_k, diversity_theta=diversity_theta)
        return [str(item["occupation_id"]) for item in results]

    return predict


def random_baseline(
    universe: Sequence[str],
    cases: Sequence[dict[str, Any]],
    k: int,
    trials: int = DEFAULT_TRIALS,
    seed: int = SEED,
) -> dict[str, float]:
    """随机基线：每例从全部职业里随机抽 k 个，蒙特卡洛取均值。

    理论上 Top-1 期望 1/28、Hit@K 期望 k/28，这里用实测值验证标注集没被
    特殊挑选过——两者应吻合。
    """
    rng = random.Random(seed)
    targets = [str(case["occupation_id"]) for case in cases]
    acc = {"top1": 0.0, "hitk": 0.0, "mrr": 0.0}
    for _ in range(trials):
        ranks = []
        for target in targets:
            pick = rng.sample(list(universe), k)
            ranks.append(pick.index(target) + 1 if target in pick else 0)
        once = metrics_of(ranks, k)
        for key in acc:
            acc[key] += once[key]
    return {key: value / trials for key, value in acc.items()}


def popularity_ranking(universe: Sequence[str]) -> Ranked:
    """技能热度基线：按「挂载技能的 importance 之和」降序，不看用户画像。"""
    relations = pd.read_csv(PROCESSED_DIR / "occupation_skills.csv")
    weights = relations.groupby("occupation_id")["importance"].sum()
    ordered = [oid for oid in weights.sort_values(ascending=False).index if oid in set(universe)]
    missing = [oid for oid in universe if oid not in set(ordered)]
    return [str(oid) for oid in ordered + missing]


def constant_predictor(order: Ranked) -> Predictor:
    """固定推荐列表：对任何输入都返回同一个排序。"""

    def predict(_: dict[str, Any]) -> Ranked:
        return list(order)

    return predict


def permutation_baseline(
    orders: Sequence[Ranked],
    targets: Sequence[str],
    k: int,
    trials: int = DEFAULT_TRIALS,
    seed: int = SEED,
) -> dict[str, float]:
    """标签置换基线：复用真实预测结果，把期望职业在样本间随机重排。

    如果指标仍然显著高于随机基线，说明预测排序和职业之间存在真实对应关系
    之外还有泄漏；正常应回落到随机水平。
    """
    rng = random.Random(seed)
    pool = list(targets)
    acc = {"top1": 0.0, "hitk": 0.0, "mrr": 0.0}
    for _ in range(trials):
        shuffled = pool[:]
        rng.shuffle(shuffled)
        once = metrics_of(ranks_of(orders, shuffled, k), k)
        for key in acc:
            acc[key] += once[key]
    return {key: value / trials for key, value in acc.items()}


# --------------------------------------------------------------------------
# 输出
# --------------------------------------------------------------------------
def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def render(results: dict[str, dict[str, float]], strat: dict[str, dict[str, float]], case_count: int, k: int) -> str:
    lines = [
        f"## 离线排序质量（Top-K={k}，样本 {case_count} 例）",
        "",
        "| 口径 | Top-1 | Hit@%d | MRR@%d |" % (k, k),
        "| --- | ---: | ---: | ---: |",
    ]
    for name, item in results.items():
        lines.append(f"| {name} | {_pct(item['top1'])} | {_pct(item['hitk'])} | {item['mrr']:.4f} |")
    lines += [
        "",
        "## 分层（按目标职业挂载技能数）",
        "",
        "| 层 | Top-1 | Hit@%d | MRR@%d |" % (k, k),
        "| --- | ---: | ---: | ---: |",
    ]
    for name, item in strat.items():
        label = STRATUM_LABELS.get(name, name)
        lines.append(f"| {label} | {_pct(item['top1'])} | {_pct(item['hitk'])} | {item['mrr']:.4f} |")
    return "\n".join(lines)


def render_detail(detail: Sequence[dict[str, Any]], k: int) -> str:
    lines = [
        "",
        f"## 逐例明细（rank 为期望职业在 Top-{k} 内的位置，0=未命中）",
        "",
        "| 用例 | 期望职业 | 层 | rank | 实际 Top-1 |",
        "| --- | --- | --- | ---: | --- |",
    ]
    for item in detail:
        lines.append(
            f"| {item['case_id']} | {item['occupation_name']} | {item['stratum']} | "
            f"{int(item['rank']) or '-'} | {item['top1_name']} |"
        )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="离线排序质量评估（Top-1 / Hit@K / MRR）")
    parser.add_argument("--cases", type=Path, default=CASES_PATH, help="标注集路径")
    parser.add_argument("--top-k", type=int, default=DEFAULT_K, help="K 值，默认 5")
    parser.add_argument("--trials", type=int, default=DEFAULT_TRIALS, help="蒙特卡洛次数")
    parser.add_argument("--detail", action="store_true", help="输出逐例明细")
    parser.add_argument("--out", type=Path, default=None, help="把 markdown 写入文件")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cases = load_cases(args.cases)
    k = args.top_k

    universe = sorted({str(case["occupation_id"]) for case in cases})
    all_ids = sorted(pd.read_csv(PROCESSED_DIR / "occupations.csv")["occupation_id"])

    main_run = evaluate(matcher_predictor("profile"), cases, k)
    generic_run = evaluate(matcher_predictor("profile_generic"), cases, k)
    dedup_off_run = evaluate(matcher_predictor("profile", diversity_theta=1.0), cases, k)
    orders = [matcher_predictor("profile")(case) for case in cases]

    results = {
        "matcher（区分画像，方向性技能）": main_run["metrics"],
        "matcher（区分画像，关闭相似去重）": dedup_off_run["metrics"],
        "matcher（通用画像，只填通用技能）": generic_run["metrics"],
        "基线：随机（蒙特卡洛）": random_baseline(all_ids, cases, k, args.trials),
        "基线：技能热度（固定排序，不看用户）": evaluate(constant_predictor(popularity_ranking(all_ids)), cases, k)[
            "metrics"
        ],
        "基线：标签置换（复用真实预测）": permutation_baseline(
            orders, [str(c["occupation_id"]) for c in cases], k, args.trials
        ),
    }
    strat = stratified(main_run["detail"], k)

    text = render(results, strat, len(cases), k)
    if args.detail:
        text += "\n" + render_detail(main_run["detail"], k)

    if args.json:
        payload = {
            "case_count": len(cases),
            "top_k": k,
            "universe_size": len(all_ids),
            "results": results,
            "stratified": strat,
            "cases_seen": universe,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(text)

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
        print(f"\n已写入 {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
