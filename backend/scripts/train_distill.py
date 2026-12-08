#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""train_distill.py — M5 蒸馏训练入口（另一条 train.py 是 M2 收尾的 pointwise 实现，两者并存）：合成画像 → matcher 伪标签 → Pipeline → 报告与模型包。

用法（仓库根目录）：
    python backend/scripts/train_distill.py               # 训练 + backend/reports/ + backend/models/
    python backend/scripts/train_distill.py --explain     # 追加 SHAP 全局解释与蜂群图（M6）

验收口径：
    reports/train_report.json 与 train_report.md 由本脚本生成；
    删除 reports/ 后重跑，内容逐字节一致（固定种子、键排序、浮点截断）。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from packages.training import distill, tracking, train_config  # noqa: E402
from packages.training.bundle import build_meta, save_bundle  # noqa: E402

MODEL_VERSION = "distill-v1.0.0"

LIMITATIONS = [
    "标签来自 matcher-v1 规则打分（行为克隆 / 蒸馏），指标衡量的是对教师排序的拟合程度，不代表真实用户效果。",
    "特征只有 35 个技能的自评等级；证据等级影响 matcher 的状态标签但不参与打分，因此未入模。",
    "LogisticRegression 是线性分类器，教师打分含 min(level/required,1) 截断，边界区域存在系统性不可拟合，Top-1 一致率有天然上限。",
    "合成画像的分布由生成规则决定（要求技能 ±抖动 + 12% 随机技能），真实用户可能落在训练分布之外。",
    "该模型是离线蒸馏链路（M5/M6/M7）的交付物，当前线上推荐仍由 matcher-v1 规则服务，两者不是同一流程。",
]


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="CareerOS 蒸馏训练入口（教师：matcher-v1）")
    parser.add_argument(
        "--data-root",
        default=str(BACKEND / "data"),
        help="数据根目录（含 processed/ 三表与 manifest.json），默认 backend/data",
    )
    parser.add_argument("--models-dir", default=str(BACKEND / "models"), help="模型包输出目录")
    parser.add_argument("--reports-dir", default=str(BACKEND / "reports"), help="报告输出目录")
    parser.add_argument(
        "--per-occupation",
        type=int,
        default=None,
        help=f"每个职业生成的合成画像数（默认读配置，当前 {train_config.DEFAULTS.per_occupation}）",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help=f"随机种子（默认读配置，当前 {train_config.DEFAULTS.seed}）",
    )
    parser.add_argument("--explain", action="store_true", help="生成 SHAP 全局解释、置换重要性对照与蜂群图")
    parser.add_argument(
        "--track",
        action="store_true",
        help="把训练 run 记入 MLflow（默认不记，保持报告/模型包逐字节确定）",
    )
    parser.add_argument(
        "--register",
        action="store_true",
        help="记录训练 run 并把模型登记为注册表新版本（隐含 --track；默认打 challenger 别名）",
    )
    parser.add_argument(
        "--model-name",
        default=tracking.DEFAULT_REGISTRY_MODEL,
        help="MLflow 注册表模型名，默认 careeros-matcher-distill",
    )
    parser.add_argument(
        "--tracking-uri",
        default=None,
        help="MLflow tracking URI；缺省读 CAREEROS_MLFLOW_TRACKING_URI，再缺省用本地 SQLite",
    )
    parser.add_argument(
        "--tracking-alias",
        default=tracking.DEFAULT_CHALLENGER_ALIAS,
        help="注册后打的别名，默认 challenger；传空串则不打别名",
    )
    parser.add_argument(
        "--tracking-result",
        default=None,
        help="把 run_id / 注册版本 / 指标写成 JSON（供 mlops_pipeline.py 消费）",
    )
    return parser.parse_args(argv)


def build_config(config: train_config.TrainingConfig, seed: int, per_occupation: int) -> dict:
    """报告/模型包里记录的训练配置；键与顺序保持历史格式，指纹可逐位复现。"""
    return {
        "seed": seed,
        "per_occupation": per_occupation,
        "split_ratios": list(config.split_ratios),
        "k_options": list(config.k_options),
        "k_criterion": (f"验证集 Hit@K 达到 K={max(config.k_options)} 时 Hit 的 {config.k_efficiency:.0%} 的最小 K"),
        "model": {
            "type": "LogisticRegression",
            "max_iter": config.logistic_max_iter,
            "C": config.logistic_c,
            "scaler": "StandardScaler",
        },
        "features": "skills.csv 全列顺序，自评等级 0-4，未填写按 0",
        "label_source": distill.LABEL_SOURCE,
    }


def main(argv=None) -> int:
    args = parse_args(argv)
    config = train_config.load()
    seed = args.seed if args.seed is not None else config.seed
    per_occupation = args.per_occupation if args.per_occupation is not None else config.per_occupation
    data_root = Path(args.data_root)
    models_dir = Path(args.models_dir)
    reports_dir = Path(args.reports_dir)

    assets = distill.load_assets(data_root)
    index = distill.build_scoring_index(assets)
    profiles = distill.generate_profiles(assets, index, per_occupation, seed)
    matrix = distill.build_feature_matrix(profiles, assets.skill_ids)
    teacher_scores = distill.teacher_score_matrix(matrix, index, assets.occupation_ids)
    teacher = distill.rank_rows(teacher_scores, assets.occupation_ids)
    labels = [ranking[0] for ranking in teacher]
    label_array = np.asarray(labels)

    train_idx, val_idx, test_idx = distill.stratified_split(labels, seed, ratios=config.split_ratios)

    model = distill.build_pipeline(seed, max_iter=config.logistic_max_iter, c=config.logistic_c)
    model.fit(matrix[train_idx], label_array[train_idx])
    class_ids = tuple(str(label) for label in model.classes_)

    # X1：第二个学习模型（决策树），同切分同测试集同指标，只进报告不进模型包
    comparison_tree = distill.build_comparison_tree(seed, max_depth=config.tree_max_depth)
    comparison_tree.fit(matrix[train_idx], label_array[train_idx])
    tree_class_ids = tuple(str(label) for label in comparison_tree.classes_)

    val_rankings = distill.rank_rows(model.predict_proba(matrix[val_idx]), class_ids)
    decision_rule = distill.select_k(
        val_rankings,
        [teacher[i] for i in val_idx],
        k_options=config.k_options,
        efficiency=config.k_efficiency,
    )

    test_rankings = distill.rank_rows(model.predict_proba(matrix[test_idx]), class_ids)
    tree_rankings = distill.rank_rows(comparison_tree.predict_proba(matrix[test_idx]), tree_class_ids)
    test_teacher = [teacher[i] for i in test_idx]
    test_size = len(test_idx)
    popularity = distill.popularity_baseline_ranking([labels[i] for i in train_idx], assets.occupation_ids)
    metrics = {
        "model": distill.evaluate_rankings(test_rankings, test_teacher),
        "comparison_model": distill.evaluate_rankings(tree_rankings, test_teacher),
        "baselines": {
            "random": distill.evaluate_rankings(
                distill.random_baseline_rankings(assets.occupation_ids, test_size, seed + 1),
                test_teacher,
            ),
            "popularity": distill.evaluate_rankings([popularity] * test_size, test_teacher),
        },
    }

    config_dict = build_config(config, seed, per_occupation)
    fingerprint = distill.data_fingerprint(data_root)
    counts = Counter(labels)
    report = {
        "meta": {
            "model_name": "careeros-matcher-distill",
            "model_version": MODEL_VERSION,
            "label_source": distill.LABEL_SOURCE,
            "seed": seed,
            "per_occupation": per_occupation,
            "n_profiles": len(profiles),
            "generated_by": "backend/scripts/train_distill.py",
        },
        "data": {
            "occupation_count": len(assets.occupation_ids),
            "skill_count": len(assets.skill_ids),
            "relation_count": len(assets.relations),
            "splits": {
                "train": len(train_idx),
                "validation": len(val_idx),
                "test": len(test_idx),
            },
            "label_count_min": min(counts.values()),
            "label_count_max": max(counts.values()),
            "fingerprint": fingerprint,
        },
        "config": config_dict,
        "config_fingerprint": distill.config_fingerprint(config_dict),
        "dependencies": distill.dependency_versions(),
        "metrics": metrics,
        "decision_rule": decision_rule,
        "limitations": LIMITATIONS,
    }

    if args.explain:
        from packages.training import explain as explain_mod

        # X4：背景取全训练集——基准值 = 训练人群平均（各特征在训练样本上的期望值），
        # 与随包导出的 background_mean_scaled 同源，单条解释可逐位复算。
        background = matrix[train_idx]
        comps = explain_mod.explain_samples(model, background, matrix[val_idx])
        feature_names = [f"{skill_id}（{assets.skill_names[skill_id]}）" for skill_id in assets.skill_ids]
        shap_top = explain_mod.mean_abs_shap(comps, feature_names)
        perm_top = explain_mod.permutation_importance_top(
            model,
            matrix[val_idx],
            label_array[val_idx],
            feature_names,
            seed=seed,
        )
        comparison, merged = explain_mod.compare_with_permutation(shap_top, perm_top)
        figure_path = reports_dir / "figures" / "shap_beeswarm.png"
        explain_mod.save_beeswarm(comps, matrix[val_idx], feature_names, figure_path)
        report["explanation"] = {
            "unit": "logit（预测类的对数几率）",
            "background": f"训练集全量 {len(background)} 条（人群平均 = 各特征在训练样本上的期望值）",
            "max_additivity_residual": round(comps["max_residual"], 10),
            "top_features": merged,
            "comparison": comparison,
            "figure": figure_path.relative_to(reports_dir).as_posix(),
        }

    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "train_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (reports_dir / "train_report.md").write_text(distill.render_markdown(report), encoding="utf-8")

    meta = build_meta(
        model_version=MODEL_VERSION,
        label_source=distill.LABEL_SOURCE,
        feature_list=list(assets.skill_ids),
        occupation_ids=list(class_ids),
        occupation_names=dict(assets.occupation_names),
        skill_names=dict(assets.skill_names),
        skill_names_zh=distill.load_zh_skill_names(data_root),
        background_mean_scaled=_background_mean(model, matrix[train_idx]),
        decision_rule=decision_rule,
        training_metrics={
            "test": metrics["model"],
            "baselines": metrics["baselines"],
            "chosen_k": decision_rule["k"],
        },
        config=config_dict,
        config_fingerprint=report["config_fingerprint"],
        data_fingerprint=fingerprint,
        dependencies=report["dependencies"],
    )
    paths = save_bundle(model, meta, models_dir)

    # 平台化 MLOps：默认不碰 MLflow；--track/--register 才记录 run，注册时把
    # run_id 与注册版本写回 bundle_meta.json。默认路径的产物保持逐字节确定。
    tracking_result = None
    if args.track or args.register:
        if not tracking.mlflow_available():
            print(f"错误：未安装 mlflow，无法记录训练 run。安装：{tracking.INSTALL_HINT}", file=sys.stderr)
            return 2
        if args.register and not args.track:
            print("说明：--register 隐含 --track。")
        tracking_metrics = _tracking_metrics(metrics, decision_rule)
        try:
            tracking_result = tracking.log_training_run(
                model=model,
                meta=meta,
                bundle_dir=models_dir,
                reports_dir=reports_dir,
                params=_tracking_params(args, config, seed, per_occupation, report, assets, fingerprint),
                metrics=tracking_metrics,
                input_example=pd.DataFrame([{skill_id: 0.0 for skill_id in assets.skill_ids}]),
                model_name=args.model_name,
                register=args.register,
                alias=args.tracking_alias or None,
                run_name=f"train-{args.model_name}-{MODEL_VERSION}-seed{seed}",
                tracking_uri=args.tracking_uri,
            )
        except Exception as exc:
            print(f"错误：MLflow 记录/注册失败：{exc}", file=sys.stderr)
            return 2

        result_path = Path(args.tracking_result) if args.tracking_result else None
        if result_path is not None:
            result_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "run_id": tracking_result["run_id"],
                "model_uri": tracking_result["model_uri"],
                "registry": tracking_result["registry"],
                "model_version": MODEL_VERSION,
                "metrics": tracking_metrics,
                "data_fingerprint": fingerprint,
            }
            result_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )

    model_metrics = metrics["model"]
    print(f"训练完成：{len(profiles)} 条合成画像，训练/验证/测试 = {len(train_idx)}/{len(val_idx)}/{len(test_idx)}")
    print(
        "测试集：Top-1 一致率 {top1_agreement}，Hit@5 {hit_at_5}，MRR {mrr}，NDCG@5 {ndcg_at_5}".format(**model_metrics)
    )
    print(
        "对比（决策树）：Top-1 一致率 {top1_agreement}，Hit@5 {hit_at_5}，MRR {mrr}，NDCG@5 {ndcg_at_5}".format(
            **metrics["comparison_model"]
        )
    )
    print(f"决策规则：K={decision_rule['k']}（验证集选定）")
    if fingerprint["matches_manifest"]:
        print("数据指纹：与 manifest {0} 一致".format(fingerprint["manifest_version"]))
    else:
        print("警告：数据文件 sha256 与 manifest 不一致（可能是换行符差异），报告已如实标注。")
    print(f"报告：{reports_dir / 'train_report.json'}")
    print(f"报告：{reports_dir / 'train_report.md'}")
    print(f"模型包：{paths['model']}")
    print(f"模型包：{paths['meta']}")
    if args.explain:
        print(f"解释图：{reports_dir / 'figures' / 'shap_beeswarm.png'}")
    if tracking_result is not None:
        registry = tracking_result["registry"]
        print(f"MLflow run：{tracking_result['run_id']}（{registry['tracking_uri']}）")
        if registry["version"]:
            print(
                f"注册模型：{registry['model_name']} v{registry['version']}"
                f"（alias {registry['alias']}；champion 需经门禁晋升）"
            )
        else:
            print("模型注册：未启用（只记录了 run）")
        if args.tracking_result:
            print(f"追踪结果：{args.tracking_result}")
    return 0


def _tracking_params(args, config, seed, per_occupation, report, assets, fingerprint):
    """MLflow 参数：放"这次跑的是哪套配置和哪份数据"，便于按 run 横向比较。"""
    computed = fingerprint.get("sha256_computed") or {}
    return {
        "model_name": args.model_name,
        "model_version": MODEL_VERSION,
        "seed": seed,
        "per_occupation": per_occupation,
        "split_ratios": list(config.split_ratios),
        "k_options": list(config.k_options),
        "k_efficiency": config.k_efficiency,
        "logistic_max_iter": config.logistic_max_iter,
        "logistic_c": config.logistic_c,
        "tree_max_depth": config.tree_max_depth,
        "config_fingerprint": report["config_fingerprint"],
        "dataset_version": fingerprint.get("manifest_version"),
        "sha256_occupations": computed.get("occupations.csv"),
        "sha256_skills": computed.get("skills.csv"),
        "sha256_occupation_skills": computed.get("occupation_skills.csv"),
        "label_source": distill.LABEL_SOURCE,
        "feature_count": len(assets.skill_ids),
        "occupation_count": len(assets.occupation_ids),
    }


def _tracking_metrics(metrics, decision_rule):
    """MLflow 指标：测试集四项 + 验证集 K 选择依据 + 两条基线与决策树对照。"""
    model_metrics = metrics["model"]
    comparison = metrics["comparison_model"]
    baselines = metrics["baselines"]
    tracked = {
        "test_top1_agreement": model_metrics["top1_agreement"],
        "test_hit_at_5": model_metrics["hit_at_5"],
        "test_mrr": model_metrics["mrr"],
        "test_ndcg_at_5": model_metrics["ndcg_at_5"],
        "comparison_tree_hit_at_5": comparison["hit_at_5"],
        "baseline_random_hit_at_5": baselines["random"]["hit_at_5"],
        "baseline_popularity_hit_at_5": baselines["popularity"]["hit_at_5"],
    }
    for k, value in (decision_rule.get("hit_at_k_on_validation") or {}).items():
        tracked[f"validation_hit_at_{k}"] = float(value)
    return tracked


def _background_mean(model, train_matrix):
    from packages.training import explain as explain_mod

    return explain_mod.background_mean(model, train_matrix)


if __name__ == "__main__":
    raise SystemExit(main())
