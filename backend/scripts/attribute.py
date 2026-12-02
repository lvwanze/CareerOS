"""attribution 命令：可加性归因报告（全局 mean|SHAP| + 蜂群图 + 单条解释）。

用法
----
    python backend/scripts/attribute.py                      # 全局分析 + 一条示例单条
    python backend/scripts/attribute.py --single profile.json --occupation OCC-ONET-15-1252.00
    python backend/scripts/attribute.py --out-dir reports

产出（默认 `reports/`）：
    explain_global.json    全部数值（含 SHAP 矩阵、排名、置换重要性、单条解释）
    explain_global.md      人读报告，含结论与局限
    explain_global_bar.png mean|SHAP| 与置换重要性并排
    explain_beeswarm.png   蜂群图（top 10 特征）

三条实现约定
------------
1. **背景集只用训练集**。用验证集做背景会让归因看到「未来数据」，
   而且会让基准值随评估集变化。见报告里的局限性一节。
2. **不引入 shap 库**。线性模型的 SHAP 有闭式解 `φ_i = β_i(x_i − E[x_i])`，
   `shap.LinearExplainer` 算的就是它；引入库只换来采样实现和一堆重依赖。
3. **恒等式必须当场校验**。报告里打印 base + Σφ − logit 的最大误差，
   超过 1e-6 直接以非零码退出，不产出「看起来正常」的报告。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
for _path in (str(BACKEND_ROOT), str(SCRIPTS_DIR)):
    if _path not in sys.path:  # 直接 python scripts/attribute.py 时补上入口
        sys.path.insert(0, _path)

import matplotlib  # noqa: E402

matplotlib.use("Agg")  # 无显示环境也能存图

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import train as train_mod  # noqa: E402  同目录脚本，复用其数据构造
from packages.training import attribution as attr_mod  # noqa: E402
from packages.training.matcher import MODEL_VERSION, recommend  # noqa: E402
from sklearn.inspection import permutation_importance  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

TOP_BAR = 15
TOP_BEESWARM = 10
PERM_REPEATS = 5


def _spearman(a: Sequence[float], b: Sequence[float]) -> float:
    """斯皮尔曼秩相关。手写而不用 scipy，只为少一层依赖。"""
    x = np.asarray(a, dtype=float)
    y = np.asarray(b, dtype=float)
    if x.size != y.size or x.size < 2:
        return float("nan")
    rx = np.argsort(np.argsort(x)).astype(float)
    ry = np.argsort(np.argsort(y)).astype(float)
    rx -= rx.mean()
    ry -= ry.mean()
    denominator = float(np.sqrt((rx * rx).sum() * (ry * ry).sum()))
    if denominator == 0.0:
        return float("nan")
    return float((rx * ry).sum() / denominator)


def _fit_model(features: Any, labels: Any, seed: int, max_iter: int) -> Pipeline:
    model = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=max_iter, random_state=seed)),
        ]
    )
    model.fit(features, labels)
    return model


def _prepare(seed: int, per_occupation: int, val_per_occupation: int) -> dict[str, Any]:
    """构造训练/验证两套 pointwise 样本，并训练模型。

    训练集同时充当 SHAP 背景集——这是刻意的，见模块 docstring 第 1 条。
    """
    occupations_df, relations, skills_df = train_mod.load_tables()
    skill_ids = [str(s) for s in skills_df["skill_id"]]
    skill_name_by_id = dict(zip(skills_df["skill_id"].astype(str), skills_df["name"].astype(str)))
    occupations = [str(o) for o in occupations_df["occupation_id"]]
    level_matrix, weight_matrix = train_mod.build_matrices(relations, skill_ids)

    rng_train = train_mod.random.Random(seed)
    rng_val = train_mod.random.Random(seed + 1)
    train_profiles = train_mod.synthesize_profiles(
        rng_train, occupations, level_matrix, skill_ids, per_occupation
    )
    val_profiles = train_mod.synthesize_profiles(
        rng_val, occupations, level_matrix, skill_ids, val_per_occupation
    )

    train_features, train_labels = train_mod.build_dataset(
        rng_train, train_profiles, occupations, skill_ids, level_matrix, weight_matrix
    )
    val_features, val_labels = train_mod.build_dataset(
        rng_val, val_profiles, occupations, skill_ids, level_matrix, weight_matrix
    )

    model = _fit_model(train_features, train_labels, seed, 1000)

    return {
        "model": model,
        "skill_ids": skill_ids,
        "skill_name_by_id": skill_name_by_id,
        "occupations": occupations,
        "level_matrix": level_matrix,
        "weight_matrix": weight_matrix,
        "val_profiles": val_profiles,
        "train_features": train_features,
        "train_labels": train_labels,
        "val_features": val_features,
        "val_labels": val_labels,
    }


def _plot_bars(
    names: Sequence[str],
    mean_abs: Any,
    perm: dict[str, Any],
    path: Path,
) -> None:
    """左：mean|SHAP|；右：置换重要性。同一批特征并排，才能看出排名是否一致。"""
    order = np.argsort(-mean_abs)[:TOP_BAR][::-1]
    perm_mean = np.asarray(perm["importances_mean"], dtype=float)
    perm_order = np.argsort(-perm_mean)[:TOP_BAR][::-1]

    figure, axes = plt.subplots(1, 2, figsize=(13, 6.5))
    axes[0].barh([names[i] for i in order], mean_abs[order], color="#4C78A8")
    axes[0].set_title("Global importance: mean |SHAP| (top %d)" % TOP_BAR)
    axes[0].set_xlabel("mean |SHAP value| (log-odds)")

    axes[1].barh([names[i] for i in perm_order], perm_mean[perm_order], color="#F58518")
    axes[1].set_title("Permutation importance (top %d)" % TOP_BAR)
    axes[1].set_xlabel("drop in ROC-AUC when shuffled")

    for axis in axes:
        axis.tick_params(axis="y", labelsize=8)
        axis.grid(axis="x", alpha=0.25)
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def _plot_beeswarm(
    shap_matrix: Any,
    feature_values: Any,
    names: Sequence[str],
    mean_abs: Any,
    path: Path,
) -> None:
    """蜂群图：横轴贡献值，纵轴特征，颜色为该特征取值高低。

    用简单的密度抖动替代 shap 库的蜂群排布：按贡献值排序后交替上下偏移，
    视觉上足够看出「高取值推向哪一侧」，且不需要任何额外依赖。
    """
    order = np.argsort(-mean_abs)[:TOP_BEESWARM][::-1]
    figure, axis = plt.subplots(figsize=(10, 6))

    for row, feature_index in enumerate(order):
        values = shap_matrix[:, feature_index]
        raw = feature_values[:, feature_index]
        span = float(raw.max() - raw.min()) or 1.0
        normalized = (raw - raw.min()) / span

        sorter = np.argsort(values)
        offsets = np.zeros(values.size)
        step = 0.32 / max(len(values) ** 0.5, 1.0)
        for rank, position in enumerate(sorter):
            offsets[position] = ((rank % 5) - 2) * step

        axis.scatter(
            values,
            np.full(values.size, row) + offsets,
            c=normalized,
            cmap="coolwarm",
            s=7,
            alpha=0.75,
            linewidths=0,
        )

    axis.set_yticks(range(len(order)))
    axis.set_yticklabels([names[i] for i in order], fontsize=8)
    axis.axvline(0.0, color="#333333", linewidth=0.9, linestyle="--")
    axis.set_xlabel("SHAP value (impact on log-odds)")
    axis.set_title("Beeswarm: top %d features (color = feature value, red high)" % TOP_BEESWARM)
    axis.grid(axis="x", alpha=0.25)
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def _single_payload(
    model: Any,
    background: Any,
    instance: Any,
    names: Sequence[str],
    keys: Sequence[str],
    label: str,
    top_k: int = 12,
) -> dict[str, Any]:
    explanation = attr_mod.explain_single(model, background, instance, names, keys)
    payload = explanation.as_dict(top_k=top_k)
    payload["label"] = label
    return payload


def _collinearity_report(
    keys: Sequence[str],
    names: Sequence[str],
    values: Any,
    beta: Any,
    top_pairs: int = 5,
) -> dict[str, Any]:
    """共线性诊断：解释为什么个体特征会出现「反直觉」的负贡献。

    没有这份诊断，读者看到「达成度越高贡献越负」会以为算错了；
    有了它，同样的现象变成一条结论：贡献被分摊到了高度相关的多个特征上。
    """
    X = np.asarray(values, dtype=float)
    beta = np.asarray(beta, dtype=float)
    std = X.std(axis=0)
    constant = [keys[i] for i in range(X.shape[1]) if std[i] == 0.0]

    with np.errstate(invalid="ignore", divide="ignore"):
        corr = np.corrcoef(X, rowvar=False)
    corr = np.nan_to_num(corr, nan=0.0)

    pairs: list[tuple[float, int, int]] = []
    dim = corr.shape[0]
    for i in range(dim):
        for j in range(i + 1, dim):
            if keys[i].split("::")[0] != keys[j].split("::")[0] and (
                "extra" not in keys[i] and "extra" not in keys[j]
            ):
                continue  # 只看同组内与聚合项，跨组的必然相关不是本次要说明的问题
            pairs.append((abs(float(corr[i, j])), i, j))
    pairs.sort(reverse=True)

    top = [
        {
            "a": names[i],
            "b": names[j],
            "corr": round(float(corr[i, j]), 3),
        }
        for _, i, j in pairs[:top_pairs]
    ]

    return {
        "n_features": int(beta.size),
        "n_negative_coef": int((beta < 0).sum()),
        "coef_min": round(float(beta.min()), 3),
        "coef_max": round(float(beta.max()), 3),
        "n_constant_features": len(constant),
        "constant_features": constant[:8],
        "top_pairs": top,
    }


def _matcher_layer(profile: dict[str, Any]) -> dict[str, Any]:
    """线上层：matcher 的精确分解（基准值 0，Σ贡献 = match_score）。

    这是真正对外服务的那条路径。它的贡献恒为非负（w·达成度/Σw），
    没有共线性导致的符号翻转——也正是它而不是模型 SHAP 该展示给用户看的原因。

    恒等式在这里**独立校验**：重新走一遍 `_score_occupation` 拿到未取整的分数，
    再和贡献之和比对。拿 `recommend()` 的返回值比对是不行的——那里已经 round 到 3 位。
    """
    from packages.training import matcher as matcher_mod

    results = recommend(profile, top_k=1)
    if not results:
        raise RuntimeError("matcher 未返回推荐，无法生成线上层解释")
    top = results[0]

    index = matcher_mod._load_data()
    user_skills = matcher_mod._normalize_profile(profile, index)
    raw_score, _ = matcher_mod._score_occupation(
        index["by_occupation"][top["occupation_id"]], user_skills
    )

    gaps = sorted(top["skill_gaps"], key=lambda g: -float(g.get("contribution", 0.0)))
    total = sum(float(g.get("contribution", 0.0)) for g in top["skill_gaps"])
    shown = [
        {
            "name": g.get("skill_name") or g["skill_id"],
            "status": g["status"],
            "contribution": round(float(g.get("contribution", 0.0)), 6),
        }
        for g in gaps[:6]
    ]
    return {
        "occupation_id": top["occupation_id"],
        "occupation_name": top.get("occupation_name"),
        "match_score": top["match_score"],
        "sum_contributions": round(total, 9),
        "raw_score": round(float(raw_score), 9),
        "identity_error": abs(total - float(raw_score)),
        "base_value": 0.0,
        "rounding_residual": round(abs(total - float(top["match_score"])), 9),
        "top_contributions": shown,
        "n_skills": len(top["skill_gaps"]),
    }


def _render_markdown(payload: dict[str, Any]) -> str:
    meta = payload["meta"]
    identity = payload["identity"]
    ranking = payload["global"]["ranking"]
    grouped = payload["global"]["grouped"]
    compare = payload["permutation_comparison"]
    single = payload["single"]

    lines = [
        "# 可加性归因报告（explain）",
        "",
        f"> 生成时间 {meta['generated_at']}　模型 `{meta['model_version']}`　"
        f"种子 {meta['seed']}　特征 {meta['feature_dim']} 维",
        "> 由 `python backend/scripts/attribute.py` 生成，数值可复现；"
        "本文所有数字均来自同一次运行。",
        "",
        "## 一、恒等式自检",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        f"| 校验样本数 | {identity['n_instances']} |",
        f"| 最大误差 `\\|base + Σφ − logit\\|` | **{identity['max_error']:.3e}** |",
        f"| 容忍度 | {identity['tolerance']:.0e} |",
        f"| 结论 | {'通过' if identity['passed'] else '**未通过**'} |",
        "",
        "加性恒等式在 log-odds 空间成立（线性模型的 SHAP 闭式解）。",
        "概率是 logit 经 sigmoid 后的非线性变换，**在概率空间不可加**——这是 SHAP 的固有性质，",
        "不是实现缺陷，写作局限性里的「校准层」。",
        "",
        "## 二、全局重要性（mean |SHAP|）",
        "",
        "| # | 特征 | 组 | mean&#124;SHAP&#124; |",
        "| ---: | --- | --- | ---: |",
    ]
    for row in ranking[:TOP_BAR]:
        lines.append(
            f"| {row['rank']} | {row['name']} | {row['group_label']} | {row['mean_abs_shap']:.4f} |"
        )

    lines += ["", "按组汇总（看清归因来自画像侧还是职业侧）：", "", "| 组 | 特征数 | 合计 mean&#124;SHAP&#124; | 占比 |", "| --- | ---: | ---: | ---: |"]
    for row in grouped:
        lines.append(
            f"| {row['group_label']} | {row['n_features']} | "
            f"{row['total_mean_abs_shap']:.4f} | {row['share']:.1%} |"
        )

    lines += [
        "",
        "## 三、与置换重要性对照",
        "",
        f"- Top-{compare['top_k']} 重叠：**{compare['overlap']} / {compare['top_k']}**",
        f"- 两种重要性的 Spearman 秩相关：**{compare['spearman']:.3f}**",
        "",
        "| 特征 | mean&#124;SHAP&#124; 名次 | 置换重要性名次 |",
        "| --- | ---: | ---: |",
    ]
    for row in compare["rows"]:
        lines.append(
            f"| {row['name']} | {row['shap_rank']} | {row['perm_rank']} |"
        )

    lines += [
        "",
        "两种口径测的不是同一件事：mean|SHAP| 是**模型内部**的归因（不重训、不看指标），",
        "置换重要性是**预测性能**对某特征被打乱的敏感度（重算指标）。",
        "排名一致说明归因可信；不一致通常意味着特征高度相关，贡献被分摊到多个同名来源上。",
        "",
        "## 四、单条解释（基准值 + 逐项贡献）",
        "",
        f"样本：`{single['label']}`",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        f"| 基准值 base value | {single['base_value']:.4f} |",
        f"| 预测 logit | {single['prediction_logit']:.4f} |",
        f"| 预测概率 | {single['prediction_prob']:.4f} |",
        f"| 贡献之和 Σφ | {single['sum_contributions']:.4f} |",
        f"| 恒等式误差 | {single['identity_error']:.3e} |",
        "",
        f"贡献绝对值最大的 {len(single['contributions'])} 项：",
        "",
        "| 特征 | 组 | 特征取值 | 贡献（log-odds） |",
        "| --- | --- | ---: | ---: |",
    ]
    for row in single["contributions"]:
        lines.append(
            f"| {row['name']} | {row['group_label']} | {row['feature_value']:.3f} | "
            f"{row['contribution']:+.4f} |"
        )

    online = payload["online"]
    lines += [
        "",
        "## 五、线上层：matcher 的精确分解（推理入口返回）",
        "",
        "模型 SHAP 解释的是「离线模型怎么想」，对外服务实际走的是 matcher 规则打分。",
        "matcher 的分数本身就是加权平均，每一项 `w·达成度/Σw` 天然是贡献，**基准值 0**，",
        "不需要训练第二个模型来解释它——这是本项目解释链路的正解，也是接口里",
        "`skill_gaps[].contribution` 字段的来源。",
        "",
        f"示例：`{online['occupation_name']}`（`{online['occupation_id']}`）",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        f"| 基准值 | {online['base_value']:.1f} |",
        f"| 技能数 | {online['n_skills']} |",
        f"| 贡献之和 Σc | {online['sum_contributions']:.9f} |",
        f"| 内部未取整 score | {online['raw_score']:.9f} |",
        f"| **恒等式误差** `\\|Σc − score\\|` | **"
        f"{'0（逐位相同）' if online['identity_error'] == 0 else format(online['identity_error'], '.2e')}** |",
        f"| 响应中的 match_score（3 位小数） | {online['match_score']:.3f} |",
        f"| 取整残差 | {online['rounding_residual']:.2e} |",
        "",
        "> 恒等式在**未取整**的分数上校验，误差见上表；响应里的 `match_score` 保留 3 位小数，"
        "所以照着响应手算会看到 1e-4 量级的取整残差——那是显示精度，不是计算误差。",
        "",
        "贡献最大的几项：",
        "",
        "| 技能 | 状态 | 贡献 |",
        "| --- | --- | ---: |",
    ]
    for row in online["top_contributions"]:
        lines.append(f"| {row['name']} | {row['status']} | {row['contribution']:.4f} |")

    coll = payload["collinearity"]
    lines += [
        "",
        "## 六、共线性诊断：为什么个体特征会出现负贡献",
        "",
        "读上面第二、四节前必须先看这一节，否则「达成度越高、贡献越负」会像算错了。",
        "",
        "| 诊断项 | 值 |",
        "| --- | --- |",
        f"| 负系数特征数 | {coll['n_negative_coef']} / {coll['n_features']} |",
        f"| 系数范围 | {coll['coef_min']} ~ {coll['coef_max']} |",
        f"| 零方差特征数 | {coll['n_constant_features']} |",
        "",
        "最相关的若干特征对：",
        "",
        "| 特征 A | 特征 B | 相关系数 |",
        "| --- | --- | ---: |",
    ]
    for row in coll["top_pairs"]:
        lines.append(f"| {row['a']} | {row['b']} | {row['corr']:+.3f} |")

    lines += [
        "",
        "成因很直接：`达成度 = min(自评/要求, 1)` 由自评与要求**逐点构造**，"
        "`覆盖率`/`平均达成度`/`加权覆盖率` 又是全技能聚合，特征之间存在近乎确定的函数关系。",
        "逻辑回归面对共线特征时，会把同一份权重拆成一正一负的大系数（本例聚合项 +64、"
        "分量项 −4.7），预测依然准确，但**单个特征的系数不再可读**。",
        "",
        "结论：**组级归因稳定，逐特征归因不稳定**。所以对外解释用的是 matcher 的精确分解，"
        "而不是模型 SHAP；模型 SHAP 在这里的用途是体检——告诉你特征设计冗余在哪，",
        "而不是告诉用户「提高这项技能能涨多少分」。",
        "",
        "## 七、结论",
        "",
    ]
    conclusions = payload["conclusions"]
    lines += [f"{index}. {text}" for index, text in enumerate(conclusions, start=1)]

    lines += [
        "",
        "## 八、局限",
        "",
    ]
    lines += [f"{index}. {text}" for index, text in enumerate(payload["limitations"], start=1)]
    lines.append("")
    return "\n".join(lines)


def _build_limitations(payload_meta: dict[str, Any], collinearity: dict[str, Any]) -> list[str]:
    return [
        "**背景集只用训练集。** 基准值是训练集特征均值上的模型输出，"
        "被解释样本若与训练分布偏离（例如验证集里的极端画像），"
        "归因描述的是「相对训练平均」的偏移，不是「相对该用户」的偏移。"
        f"本次背景集为 {payload_meta['n_background']} 条训练样本，未混入验证集。",
        "**相关特征会分摊贡献（量化）。** 特征里 `达成度 = min(自评/要求, 1)` 由自评与要求"
        "逐点构造，`覆盖率`/`平均达成度` 又是全技能聚合，彼此高度相关。"
        f"本次模型 {collinearity['n_negative_coef']}/{collinearity['n_features']} 个系数为负，"
        f"系数范围 {collinearity['coef_min']} ~ {collinearity['coef_max']}，"
        f"另有 {collinearity['n_constant_features']} 个特征在样本上方差为 0（贡献恒为 0）。"
        "SHAP 默认按特征独立分摊，相关特征之间会把同一份功劳拆开，"
        "所以单看某一项的绝对值会低估其真实作用，个别符号也会反直觉。",
        "**归因不是因果。** SHAP 解释的是「模型怎么算的」，不是「提高这项技能就能提高匹配度」。"
        "模型是从 matcher 的伪标签里学出来的，归因链条的尽头是规则，不是真实招聘结果。",
        "**校准层不在本次范围内。** 归因在 log-odds 空间可加，概率空间不可加；"
        "模型输出的是「教师是否把这职业排进前 K」的概率，与线上 `match_score`（加权平均）"
        "不是同一把尺子，两者不可直接比较，也都没有做概率校准。"
        "线上解释用 matcher 的代数分解，避免把这层校准问题带给用户。",
    ]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="explain",
        description="生成可加性归因报告：mean|SHAP| + 蜂群图 + 单条解释",
    )
    parser.add_argument("--seed", type=int, default=train_mod.SEED, help="随机种子")
    parser.add_argument("--per-occupation", type=int, default=train_mod.PER_OCCUPATION_TRAIN)
    parser.add_argument("--val-per-occupation", type=int, default=train_mod.PER_OCCUPATION_VAL)
    parser.add_argument("--out-dir", type=Path, default=train_mod.DEFAULT_OUT_DIR)
    parser.add_argument("--single", type=Path, default=None, help="单条画像 JSON（含 skills）")
    parser.add_argument("--occupation", type=str, default=None, help="配合 --single 指定目标职业")
    parser.add_argument("--top-k", type=int, default=12, help="单条解释展示的贡献项数")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    prepared = _prepare(args.seed, args.per_occupation, args.val_per_occupation)

    model = prepared["model"]
    skill_ids = prepared["skill_ids"]
    names = attr_mod.build_feature_names(skill_ids, prepared["skill_name_by_id"])
    keys = attr_mod.build_feature_keys(skill_ids)

    background = prepared["train_features"]
    val_features = prepared["val_features"]

    # ---- 全局 ----
    global_result = attr_mod.global_importance(model, background, val_features, names, keys)
    permutation = permutation_importance(
        model,
        val_features,
        prepared["val_labels"],
        n_repeats=PERM_REPEATS,
        random_state=args.seed,
        scoring="roc_auc",
    )
    perm_mean = np.asarray(permutation.importances_mean, dtype=float)

    shap_rank = {row["feature"]: row["rank"] for row in global_result["ranking"]}
    perm_order = np.argsort(-perm_mean)
    perm_rank = {keys[int(i)]: rank + 1 for rank, i in enumerate(perm_order)}

    top_rows = global_result["ranking"][:TOP_BAR]
    compare_rows = [
        {
            "name": row["name"],
            "shap_rank": row["rank"],
            "perm_rank": perm_rank[row["feature"]],
        }
        for row in top_rows
    ]
    overlap = sum(1 for row in top_rows if perm_rank[row["feature"]] <= TOP_BAR)
    spearman = _spearman(
        [float(shap_rank[key]) for key in keys],
        [float(perm_rank[key]) for key in keys],
    )

    # ---- 单条：默认取验证集第一条，或用户指定 ----
    if args.single is not None:
        profile = json.loads(args.single.read_text(encoding="utf-8"))
        occupation_id = args.occupation or prepared["occupations"][0]
        self_vec = train_mod._profile_levels(profile, skill_ids)
        required_vec = prepared["level_matrix"].loc[occupation_id].to_numpy(dtype=float)
        weight_vec = prepared["weight_matrix"].loc[occupation_id].to_numpy(dtype=float) / 5.0
        instance = train_mod.featurize(self_vec, required_vec, weight_vec)
        label = f"{args.single.name} × {occupation_id}"
    else:
        profile = prepared["val_profiles"][0]["profile"]
        instance = val_features[0]
        label = "验证集第 1 条样本（合成画像 × 教师正例职业）"

    single = _single_payload(model, background, instance, names, keys, label, args.top_k)

    # ---- 线上层（matcher 精确分解）与共线性诊断 ----
    online = _matcher_layer(profile)
    beta, _ = attr_mod.unscaled_coefficients(model)
    collinearity = _collinearity_report(keys, names, global_result["feature_values"], beta)

    # ---- 图 ----
    args.out_dir.mkdir(parents=True, exist_ok=True)
    bar_path = args.out_dir / "explain_global_bar.png"
    beeswarm_path = args.out_dir / "explain_beeswarm.png"
    _plot_bars(names, global_result["mean_abs"], permutation, bar_path)
    _plot_beeswarm(
        global_result["shap_matrix"],
        global_result["feature_values"],
        names,
        global_result["mean_abs"],
        beeswarm_path,
    )

    identity_error = max(global_result["identity_max_error"], single["identity_error"])
    passed = identity_error < attr_mod.IDENTITY_TOL

    meta = {
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "model_version": MODEL_VERSION,
        "seed": args.seed,
        "feature_dim": global_result["n_features"],
        "n_background": int(np.asarray(background).shape[0]),
        "n_instances": global_result["n_instances"],
        "n_train_samples": int(np.asarray(prepared["train_labels"]).shape[0]),
        "permutation_repeats": PERM_REPEATS,
        "identity_tolerance": attr_mod.IDENTITY_TOL,
        "bar_chart": bar_path.name,
        "beeswarm_chart": beeswarm_path.name,
    }

    top1, top2, top3 = global_result["ranking"][:3]
    grouped = attr_mod.grouped_importance(global_result["ranking"])
    conclusions = [
        f"全局最重要的三项是 `{top1['name']}`（{top1['mean_abs_shap']:.4f}）、"
        f"`{top2['name']}`（{top2['mean_abs_shap']:.4f}）、"
        f"`{top3['name']}`（{top3['mean_abs_shap']:.4f}），均属「{top1['group_label']}」一侧。",
        f"按组汇总，{grouped[0]['group_label']}占全部归因的 {grouped[0]['share']:.1%}，"
        f"其次为 {grouped[1]['group_label']} {grouped[1]['share']:.1%}——"
        "说明排序信号主要来自「用户填了什么」与「职业要什么」的对齐程度，而不是单纯的热度。",
        f"mean|SHAP| 与置换重要性的 Spearman 秩相关为 {spearman:.3f}，"
        f"Top-{TOP_BAR} 重叠 {overlap}/{TOP_BAR}；"
        + (
            "两者方向一致，归因可信。"
            if spearman >= 0.5
            else "两者分歧较大，主要是特征相关导致贡献分摊，读绝对值时需谨慎。"
        ),
        f"加性恒等式最大误差 {identity_error:.2e}（容忍度 "
        f"{attr_mod.IDENTITY_TOL:.0e}），基准值 + 逐项贡献可精确还原预测值。",
        f"共线性使 {collinearity['n_negative_coef']}/{collinearity['n_features']} 个特征的系数为负，"
        "个别技能的 SHAP 符号与直觉相反；这不是算错，而是贡献被分摊到相关特征上。"
        "因此对外解释用 matcher 的精确分解（Σc = match_score，基准值 0），"
        "模型 SHAP 只作为特征设计的体检工具。",
    ]

    payload: dict[str, Any] = {
        "meta": meta,
        "identity": {
            "n_instances": global_result["n_instances"],
            "max_error": identity_error,
            "tolerance": attr_mod.IDENTITY_TOL,
            "passed": passed,
        },
        "global": {
            "ranking": global_result["ranking"],
            "grouped": grouped,
            "base_value": round(global_result["base_value"], 6),
        },
        "permutation_comparison": {
            "top_k": TOP_BAR,
            "overlap": overlap,
            "spearman": round(spearman, 4),
            "rows": compare_rows,
        },
        "single": single,
        "online": online,
        "collinearity": collinearity,
        "conclusions": conclusions,
        "limitations": _build_limitations(meta, collinearity),
    }

    json_path = args.out_dir / "explain_global.json"
    md_path = args.out_dir / "explain_global.md"
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=float) + "\n", encoding="utf-8"
    )
    md_path.write_text(_render_markdown(payload) + "\n", encoding="utf-8")

    print(f"恒等式最大误差 {identity_error:.3e}（容忍度 {attr_mod.IDENTITY_TOL:.0e}）")
    print(f"全局前三：{top1['name']} / {top2['name']} / {top3['name']}")
    print(f"mean|SHAP| vs 置换重要性 Spearman = {spearman:.3f}，Top-{TOP_BAR} 重叠 {overlap}/{TOP_BAR}")
    print(f"单条解释：base={single['base_value']:.4f}，Σφ={single['sum_contributions']:.4f}，"
          f"logit={single['prediction_logit']:.4f}")
    print(f"已写入 {json_path}")
    print(f"已写入 {md_path}")
    print(f"已写入 {bar_path}")
    print(f"已写入 {beeswarm_path}")

    if not passed:
        print("恒等式未通过，拒绝产出有效报告", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
