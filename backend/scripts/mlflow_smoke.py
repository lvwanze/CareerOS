#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : mlflow_smoke.py
# @Path       : backend/scripts/mlflow_smoke.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-12-01 11:05:00
# @Version    : v1.0.0
"""MLflow 追踪链路的冒烟脚本：记 2 个 run，让 `mlflow ui` 里真的有东西可看。

这个脚本记的**不是**准确率
--------------------------
它能给的是"追踪链路通不通 + 推荐输出分布是什么样"：返回条数、首位分数、Top-5 均分。
Hit@5 / MRR / Top-1 需要一份人工标注的「画像 → 期望职业」标注集，那是 M2 的
`evaluation.py`（收尾清单 M2 第 5 条）负责的。在标注集落地之前就往 mlflow 里塞
"准确率"，答辩时被问"这 20 例谁标的、依据什么"会当场答不上来。
所以本脚本的指标只描述输出分布，不冒充效果评估，run 名也写成分布口径。

为什么用两份画像而不是跑两遍同一份
----------------------------------
参数（模型版本、θ、数据版本）相同、输入不同，才看出"输入变了输出会不会跟着变"。
两份画像一份只有 1 项技能、一份 3 项技能，正好对应推荐结果"少而高"与"多而平"
两种形态，两个 run 的指标放在一起对比是有意义的。

用法（仓库根目录）
------------------
    python backend/scripts/mlflow_smoke.py          # 首次会建 backend/.mlflow/mlflow.db
    mlflow ui --backend-store-uri sqlite:///backend/.mlflow/mlflow.db
    # 浏览器打开 http://127.0.0.1:5000 ，实验 careeros-evaluation 下应有 ≥2 个 run

注意：backend/.mlflow/ 已在 .gitignore 预留，属本地实验目录，不入库。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# run 名与指标前缀都带 distribution，避免被读成"效果评估"
PROFILES = (
    ("profile-single-skill", 1),
    ("profile-multi-skill", 3),
)


def main() -> int:
    backend_dir = Path(__file__).resolve().parents[1]
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    # 只导入子模块（packages.service.knowledge），不写 from packages.service import knowledge：
    # 仓库根还留着旧布局的空壳目录 packages/service/，ruff 会把"整包"导入判成 first-party、
    # 把子模块导入判成 third-party，于是同一批导入被要求分成两组、中间插一个空行。
    # 全部走子模块路径，分类一致、导入块干净。
    from packages.core.settings import get_settings
    from packages.service.knowledge import load_occupation_requirements, load_skill_options
    from packages.training.inference import MODEL_VERSION, generate_recommendations
    from packages.training.matcher import DIVERSITY_THETA, TOP_K_DEFAULT
    from packages.training.tracking import log_evaluation_run, resolve_tracking_uri

    settings = get_settings()
    manifest = json.loads((settings.data_dir / "manifest.json").read_text(encoding="utf-8"))
    requirements = load_occupation_requirements()
    tracking_uri = resolve_tracking_uri()

    # 技能 ID 从知识库现取，不硬编码：写死的 ID 一旦改表就静默变成"技能不存在"，
    # 脚本还会照常记一个 0 分的 run，看不出错。
    skill_ids = [option.skill_id for option in load_skill_options(used_only=True)]

    # 数据侧的固定口径（与 build_dataset.py 一致），记进 params 让 run 自证数据来源
    base_params = {
        "model_version": MODEL_VERSION,
        "top_k": TOP_K_DEFAULT,
        "diversity_theta": DIVERSITY_THETA,
        "im_min_threshold": 3.0,  # build_dataset.py 的入表筛选：只收 IM >= 3.0
        "dataset_version": manifest["version"],
    }
    for name, info in manifest["files"].items():
        base_params[f"sha256_{name.replace('.csv', '')}"] = info["sha256"]

    print(f"tracking 目标：{tracking_uri}")
    print(f"数据版本：{manifest['version']}（{len(requirements)} 个职业）\n")

    for label, skill_count in PROFILES:
        user_skills = {skill_id: {"level": 2, "evidence": "self"} for skill_id in skill_ids[:skill_count]}
        recommendations = generate_recommendations(user_skills, requirements)
        scores = [item.match_score for item in recommendations]
        metrics = {
            "distribution_returned_count": float(len(scores)),
            "distribution_top1_score": round(float(scores[0]), 4) if scores else 0.0,
            "distribution_mean_top5_score": round(sum(scores) / len(scores), 4) if scores else 0.0,
        }
        run_id = log_evaluation_run(
            params={**base_params, "profile_label": label, "profile_skill_count": skill_count},
            metrics=metrics,
            run_name=label,
        )
        print(f"  {label:<22} run_id={run_id}  {metrics}")

    print("\n查看方式：")
    if tracking_uri.startswith("sqlite:///"):
        database = tracking_uri.removeprefix("sqlite:///")
        print(f"  mlflow ui --backend-store-uri sqlite:///{database}")
        print("  （浏览器打开 http://127.0.0.1:5000 ，实验 careeros-evaluation）")
    else:
        print(f"  {tracking_uri} → 实验 careeros-evaluation")
    print("\n说明：以上是输出分布指标，不是 Hit@5 / MRR —— 准确率要等 M2 的标注集与 evaluation.py。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
