#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""evaluate_deep.py — X2 深入评估入口：置信区间 / 切片守门 / 校准 / 错误分析 + X4 解释审计。

与 train_distill.py 同一份数据、同一切分、同一模型配方（seed 42 / 每职业 150），
产物 backend/reports/deep_eval.{json,md}，删除后重跑逐字节一致。

切片守门是自动检查：任一切片（样本量 ≥30）的 Hit@5 与整体差距超过阈值
（backend/packages/training/deep_eval.py 的 SLICE_GAP_MAX）即抛 SliceGapError、
本脚本以非零码退出——不让"某类人群明显变差"只停留在报告文字里。

用法（仓库根目录）：
    python backend/scripts/evaluate_deep.py
    python backend/scripts/evaluate_deep.py --bootstrap 200     # 调小重采样次数（更快出结果）
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import numpy as np  # noqa: E402
from packages.training import (  # noqa: E402
    deep_eval,
    distill,
    explain_audit,  # noqa: E402
)

LIMITATIONS = [
    "标签来自 matcher-v1 规则打分（蒸馏），四项评估衡量的都是对教师排序的拟合质量，不代表真实用户效果。",
    "bootstrap 只重抽测试样本、不重训模型，区间反映的是测试集有限样本的不确定性，不含训练随机性。",
    "校准指标（Brier/ECE）针对的是「模型预测类与教师 Top-1 一致」这一事件，不是真实用户偏好概率。",
    "合成画像的技能数高度同质（几乎全部落在 10+ 分箱），技能数切片接近退化；"
    "守门主力维度是「匹配难度三分位」（按教师最高分切三组，各约 219 条）。",
    "职业分组多数不足 30 条，只报告、不进守门；样本量门槛与差距阈值见 deep_eval.SLICE_MIN_SIZE / SLICE_GAP_MAX。",
]


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="CareerOS 深入评估（X2）与解释审计（X4）")
    parser.add_argument("--data-root", default=str(BACKEND / "data"), help="数据根目录，默认 backend/data")
    parser.add_argument("--reports-dir", default=str(BACKEND / "reports"), help="报告输出目录")
    parser.add_argument("--per-occupation", type=int, default=150, help="每职业合成画像数（与 train_distill 一致）")
    parser.add_argument("--seed", type=int, default=distill.DEFAULT_SEED, help="随机种子（与 train_distill 一致）")
    parser.add_argument("--bootstrap", type=int, default=1000, help="bootstrap 重采样次数，默认 1000")
    parser.add_argument("--probe-limit", type=int, default=200, help="解释审计的验证集抽样上限，默认 200")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    data_root = Path(args.data_root)
    reports_dir = Path(args.reports_dir)

    assets = distill.load_assets(data_root)
    index = distill.build_scoring_index(assets)
    profiles = distill.generate_profiles(assets, index, args.per_occupation, args.seed)
    matrix = distill.build_feature_matrix(profiles, assets.skill_ids)
    teacher = distill.rank_rows(
        distill.teacher_score_matrix(matrix, index, assets.occupation_ids), assets.occupation_ids
    )
    labels = [ranking[0] for ranking in teacher]
    train_idx, val_idx, test_idx = distill.stratified_split(labels, args.seed)

    model = distill.build_pipeline(args.seed)
    model.fit(matrix[train_idx], np.asarray(labels)[train_idx])
    class_ids = tuple(str(label) for label in model.classes_)

    test_matrix = matrix[test_idx]
    test_teacher = [teacher[i] for i in test_idx]
    test_proba = model.predict_proba(test_matrix)
    rankings = distill.rank_rows(test_proba, class_ids)
    overall = distill.evaluate_rankings(rankings, test_teacher)

    # X2 ①：bootstrap 置信区间（重抽测试样本，模型不重训）
    bootstrap = deep_eval.bootstrap_interval(rankings, test_teacher, n_boot=args.bootstrap, seed=args.seed)

    # X2 ②：切片评估与守门
    # 主力切片：匹配难度三分位（教师对其 Top-1 的打分高低，各约 1/3 测试样本）；
    # 辅以技能数分箱（合成画像近同质，多为 10+）与职业分组（多数不足 30 条，只报告）。
    test_profiles = [profiles[i] for i in test_idx]
    skill_bins = deep_eval.skill_count_bins(test_profiles)
    slice_skill = deep_eval.slice_report(rankings, test_teacher, skill_bins)
    slice_occupation = deep_eval.slice_report(rankings, test_teacher, [t[0] for t in test_teacher])
    scores = distill.teacher_score_matrix(matrix, index, assets.occupation_ids)
    position = {occupation_id: j for j, occupation_id in enumerate(assets.occupation_ids)}
    best_score = np.asarray([scores[i, position[teacher[i][0]]] for i in test_idx])
    cut_low, cut_high = np.quantile(best_score, [1 / 3, 2 / 3])
    difficulty_bins = [
        "低匹配" if value < cut_low else ("中匹配" if value < cut_high else "高匹配") for value in best_score
    ]
    slice_difficulty = deep_eval.slice_report(rankings, test_teacher, difficulty_bins)
    try:
        guard_difficulty = deep_eval.slice_gap_guard(slice_difficulty, overall)
        guard_skill = deep_eval.slice_gap_guard(slice_skill, overall)
    except deep_eval.SliceGapError as exc:
        print(f"[evaluate_deep] 切片守门未通过：{exc}")
        return 1
    guard = {"difficulty": guard_difficulty, "skill_count": guard_skill}

    # X2 ③：概率校准（多分类 Brier + top-1 ECE + 校准曲线）
    teacher_top1 = [t[0] for t in test_teacher]
    calibration = deep_eval.calibration_analysis(test_proba, class_ids, teacher_top1)
    confidence_slices = deep_eval.confidence_by_slice(test_proba, teacher_top1, class_ids, skill_bins)

    # X2 ④：错误分析（混淆对归类）
    predicted = [str(label) for label in model.predict(test_matrix)]
    errors = deep_eval.error_analysis(predicted, teacher_top1, [p["user_id"] for p in test_profiles])

    # X4 二档：解释审计三件套（背景=全训练集=人群期望，与模型包 background_mean_scaled 同源）
    mean_z = explain_audit.background_mean(model, matrix[train_idx])
    probe = matrix[val_idx][: args.probe_limit]
    probe_profiles = [profiles[i] for i in val_idx[: args.probe_limit]]
    stability = explain_audit.stability_audit(model, probe, matrix[train_idx])
    alignment = explain_audit.knowledge_alignment(model, mean_z, probe, assets.relations, assets.skill_ids)
    slice_diff = explain_audit.slice_interpretation_diff(
        model,
        mean_z,
        probe,
        list(assets.skill_ids),
        deep_eval.skill_count_bins(probe_profiles),
    )

    report = {
        "meta": {
            "generated_by": "backend/scripts/evaluate_deep.py",
            "seed": args.seed,
            "per_occupation": args.per_occupation,
            "n_profiles": len(profiles),
            "splits": {"train": len(train_idx), "validation": len(val_idx), "test": len(test_idx)},
            "label_source": distill.LABEL_SOURCE,
        },
        "test_set": {"size": len(test_idx), "metrics": overall},
        "bootstrap": bootstrap,
        "slices": {
            "difficulty": slice_difficulty,
            "skill_count": slice_skill,
            "occupation": slice_occupation,
        },
        "slice_guard": guard,
        "calibration": calibration,
        "confidence_by_slice": confidence_slices,
        "errors": errors,
        "explain_audit": {
            "background": f"全训练集 {len(train_idx)} 条（人群平均 = 各特征在训练样本上的期望值）",
            "stability": stability,
            "knowledge_alignment": alignment,
            "slice_diff": slice_diff,
        },
        "limitations": LIMITATIONS,
    }

    reports_dir.mkdir(parents=True, exist_ok=True)
    with (reports_dir / "deep_eval.json").open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    with (reports_dir / "deep_eval.md").open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(render_markdown(report))

    print(
        f"深入评估完成：测试集 {len(test_idx)} 条；Hit@5 {overall['hit_at_5']} "
        f"（bootstrap 95% CI {bootstrap['hit_at_5']['ci95']}）"
    )
    checked_total = len(guard["difficulty"]["checked"]) + len(guard["skill_count"]["checked"])
    print(
        f"切片守门：检查 {checked_total} 片"
        f"（匹配难度 {len(guard['difficulty']['checked'])} 片 + 技能数 {len(guard['skill_count']['checked'])} 片），"
        f"全部在阈值 {guard['difficulty']['max_gap_allowed']} 内"
    )
    print(
        f"校准：Brier {calibration['brier_multiclass']}，ECE {calibration['ece_top1']}；错误率 {errors['error_rate']}"
    )
    print(
        f"解释审计：背景稳定性最大漂移 {stability['worst_max_abs_delta_phi']}；领域对齐率 {alignment['mean_hit_rate']}"
    )
    print(f"报告：{reports_dir / 'deep_eval.json'}")
    print(f"报告：{reports_dir / 'deep_eval.md'}")
    return 0


def render_markdown(report: dict) -> str:
    """由 report dict 渲染一页 Markdown（数字全部来自同一份计算结果）。"""
    meta = report["meta"]
    bootstrap = report["bootstrap"]
    overall = report["test_set"]["metrics"]
    calibration = report["calibration"]
    errors = report["errors"]
    guard = report["slice_guard"]
    audit = report["explain_audit"]

    lines = [
        "# 深入评估报告（X2 四项 + X4 解释审计）",
        "",
        "> 本报告由 `backend/scripts/evaluate_deep.py` 生成，不要手改；删掉后重跑内容不变。",
        f"> 数据切分与模型配方与训练报告一致：seed {meta['seed']}，每职业 {meta['per_occupation']} 条，"
        f"训练/验证/测试 = {meta['splits']['train']}/{meta['splits']['validation']}/{meta['splits']['test']}。",
        "",
        "## 1. 测试集指标与 bootstrap 95% 置信区间",
        "",
        f"重采样 {bootstrap['n_boot']} 次（种子 {bootstrap['seed']}，{bootstrap['resampled']}）。",
        "",
        "| 指标 | 点估计 | 重采样均值 | 95% CI |",
        "|---|---|---|---|",
    ]
    for name in ("top1_agreement", "hit_at_5", "mrr", "ndcg_at_5"):
        item = bootstrap[name]
        lines.append(f"| {name} | {item['point']} | {item['mean']} | [{item['ci95'][0]}, {item['ci95'][1]}] |")

    lines.extend(
        [
            "",
            "## 2. 切片评估与差距守门",
            "",
            f"守门规则：样本量 ≥{guard['difficulty']['min_slice_size']} 的切片，Hit@5 与整体"
            f"（{overall['hit_at_5']}）差距超过 {guard['difficulty']['max_gap_allowed']} 即报错；"
            f"本次检查 {len(guard['difficulty']['checked'])} + {len(guard['skill_count']['checked'])} 片全部通过。",
            "",
            "### 2.1 匹配难度三分位（按教师对其 Top-1 的打分切三组，参与守门）",
            "",
            "| 切片 | 样本 | Hit@5 | 与整体差距 |",
            "|---|---|---|---|",
        ]
    )
    difficulty_gaps = {item["slice"]: item["gap"] for item in guard["difficulty"]["checked"]}
    for name in ("低匹配", "中匹配", "高匹配"):
        item = report["slices"]["difficulty"][name]
        gap = difficulty_gaps.get(name)
        gap_text = f"{gap:+.4f}" if gap is not None else "—（样本不足，跳过守门）"
        lines.append(f"| {name} | {item['size']} | {item['hit_at_5']} | {gap_text} |")

    lines.extend(
        [
            "",
            "### 2.2 技能数分箱（参与守门；合成画像近同质，多数落 10+）",
            "",
            "| 切片 | 样本 | Hit@5 | 与整体差距 |",
            "|---|---|---|---|",
        ]
    )
    skill_gaps = {item["slice"]: item["gap"] for item in guard["skill_count"]["checked"]}
    for name, item in report["slices"]["skill_count"].items():
        gap = skill_gaps.get(name)
        gap_text = f"{gap:+.4f}" if gap is not None else "—（样本不足，跳过守门）"
        lines.append(f"| {name} | {item['size']} | {item['hit_at_5']} | {gap_text} |")

    lines.extend(
        [
            "",
            "### 职业分组（样本量差异大，不参与守门，只报告）",
            "",
            "| 分组数 | 最小片 | 最大片 | Hit@5 最低片 | Hit@5 最高片 |",
            "|---|---|---|---|---|",
        ]
    )
    occ = report["slices"]["occupation"]
    sizes = [item["size"] for item in occ.values()]
    low = min(occ.items(), key=lambda kv: (kv[1]["hit_at_5"], kv[0]))
    high = max(occ.items(), key=lambda kv: (kv[1]["hit_at_5"], kv[0]))
    lines.append(
        f"| {len(occ)} | {min(sizes)} | {max(sizes)} | {low[0]}（{low[1]['hit_at_5']}） | "
        f"{high[0]}（{high[1]['hit_at_5']}） |"
    )

    lines.extend(
        [
            "",
            "## 3. 概率校准",
            "",
            f"多分类 Brier：**{calibration['brier_multiclass']}**；top-1 置信度 ECE（{calibration['n_bins']} 箱）："
            f"**{calibration['ece_top1']}**。口径：{calibration['note']}。",
            "",
            "| 置信度箱 | 样本 | 平均置信度 | 准确率 |",
            "|---|---|---|---|",
        ]
    )
    for item in calibration["bins"]:
        if item["count"] == 0:
            continue
        lines.append(
            f"| {item['range'][0]}–{item['range'][1]} | {item['count']} | {item['avg_confidence']} | {item['accuracy']} |"
        )

    lines.extend(
        [
            "",
            "## 4. 错误分析",
            "",
            f"测试集错分 {errors['error_count']} / {errors['total_samples']}（错误率 {errors['error_rate']}）。"
            "按（教师第一, 模型第一）混淆对齐，取数量最多的前 5 对：",
            "",
            "| 教师 Top-1 | 模型预测 | 数量 | 占错误比 | 样例（user_id） |",
            "|---|---|---|---|---|",
        ]
    )
    for item in errors["top_confusions"]:
        lines.append(
            f"| {item['teacher_label']} | {item['model_label']} | {item['count']} | "
            f"{item['share_of_errors']} | {', '.join(item['examples'])} |"
        )

    stability = audit["stability"]
    alignment = audit["knowledge_alignment"]
    slice_diff = audit["slice_diff"]
    lines.extend(
        [
            "",
            "## 5. 解释审计（X4 二档三件套）",
            "",
            f"背景：{audit['background']}。",
            "",
            "### 5.1 背景稳定性（换背景子集，与全量背景对比）",
            "",
            "| 种子 | 背景子集 | 基准值最大偏移 | 贡献最大偏移（logit） |",
            "|---|---|---|---|",
        ]
    )
    for run in stability["runs"]:
        lines.append(
            f"| {run['seed']} | {run['background_size']} | {run['max_abs_delta_base']} | {run['max_abs_delta_phi']} |"
        )
    lines.extend(
        [
            "",
            f"最大贡献偏移 **{stability['worst_max_abs_delta_phi']}** logit；越小说明解释对背景抽样越不敏感。",
            "",
            "### 5.2 领域合理性（预测职业要求技能 vs 正贡献 top-k）",
            "",
            f"每条样本取正贡献前 {alignment['top_k']} 个特征，统计其中属于预测职业要求技能"
            f"（required_level ≥ {alignment['required_level_min']}）的比例："
            f"**平均 {alignment['mean_hit_rate']}**（{alignment['samples']} 条样本）。",
            "",
            "### 5.3 切片解释差异（各切片 mean|SHAP| top-k 与整体的重合度）",
            "",
            "| 切片 | 样本 | top-10 Jaccard 重合度 |",
            "|---|---|---|",
        ]
    )
    for name, item in slice_diff["slices"].items():
        lines.append(f"| {name} | {item['size']} | {item['top_overlap']} |")

    lines.extend(["", "## 6. 局限", ""])
    lines.extend(f"- {item}" for item in report["limitations"])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
