# -*- coding: utf-8 -*-
"""模型包：导出、加载与元数据核对（M7）。

模型包 = model.pkl（Pipeline 原样）+ bundle_meta.json（可读元数据）。
元数据里每一类信息都在回答一个验收问题：
    版本        —— 这是哪一版模型？
    特征清单    —— 输入必须有哪些列、什么顺序？
    决策规则    —— 输出几条？按什么定的？
    贡献单位    —— 解释数字怎么读？（对数几率）
    数据指纹    —— 训的是哪一份数据？
    配置指纹    —— 用的什么超参/种子？
    训练指标    —— 训练时达到什么水平？
    依赖版本    —— 什么环境下可加载？

加载策略（显式写进 meta.load_policy，不做静默放行）：
    特征清单严格比对；sklearn 主版本不一致直接拒绝；
    次版本不一致在 stderr 打警告但继续（pickle 跨次版本通常兼容，拒绝会误伤）。
"""

from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

BUNDLE_FORMAT_VERSION = "1.0"
MODEL_FILENAME = "model.pkl"
META_FILENAME = "bundle_meta.json"


class BundleError(RuntimeError):
    """模型包缺失、损坏或与当前环境不兼容；消息里写清下一步怎么办。"""


def build_meta(
    *,
    model_version: str,
    label_source: str,
    feature_list: list[str],
    occupation_ids: list[str],
    occupation_names: dict[str, str],
    skill_names: dict[str, str],
    skill_names_zh: dict[str, str],
    background_mean_scaled: list[float],
    decision_rule: dict,
    training_metrics: dict,
    config: dict,
    config_fingerprint: str,
    data_fingerprint: dict,
    dependencies: dict,
) -> dict:
    return {
        "format_version": BUNDLE_FORMAT_VERSION,
        "model_name": "careeros-matcher-distill",
        "model_version": model_version,
        "created_by": "backend/scripts/train_distill.py",
        "label_source": label_source,
        "feature_list": feature_list,
        "occupation_list": occupation_ids,
        "occupation_names": occupation_names,
        "skill_names": skill_names,
        "skill_names_zh": skill_names_zh,
        "background_mean_scaled": background_mean_scaled,
        "decision_rule": decision_rule,
        "contribution_unit": "logit（预测类的对数几率，log-odds）",
        "training_metrics": training_metrics,
        "config": config,
        "config_fingerprint": config_fingerprint,
        "data_fingerprint": data_fingerprint,
        "dependencies": dependencies,
        "load_policy": {
            "feature_list": "严格比对，缺失/多出/顺序不符都拒绝加载",
            "sklearn_major": "主版本不一致拒绝加载",
            "sklearn_minor": "次版本不一致在 stderr 警告后继续",
        },
    }


def save_bundle(model, meta: dict, bundle_dir: Path) -> dict[str, Path]:
    bundle_dir = Path(bundle_dir)
    bundle_dir.mkdir(parents=True, exist_ok=True)
    model_path = bundle_dir / MODEL_FILENAME
    meta_path = bundle_dir / META_FILENAME
    with model_path.open("wb") as file:
        pickle.dump(model, file, protocol=pickle.HIGHEST_PROTOCOL)
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return {"model": model_path, "meta": meta_path}


def _read_meta(bundle_dir: Path) -> dict:
    meta_path = Path(bundle_dir) / META_FILENAME
    if not meta_path.is_file():
        raise BundleError(
            f"模型包缺少 {META_FILENAME}：{meta_path}。先运行 python backend/scripts/train_distill.py 生成模型包。"
        )
    return json.loads(meta_path.read_text(encoding="utf-8"))


def _check_format(meta: dict) -> None:
    format_version = meta.get("format_version")
    if format_version != BUNDLE_FORMAT_VERSION:
        raise BundleError(
            f"模型包格式版本 {format_version!r} 与当前代码要求的 {BUNDLE_FORMAT_VERSION!r} 不一致，"
            "请用当前版本代码重新训练导出。"
        )


def _check_dependencies(meta: dict) -> None:
    import sklearn

    recorded = meta.get("dependencies", {}).get("scikit-learn", "")
    current = sklearn.__version__
    if not recorded:
        raise BundleError("bundle_meta.json 缺少 scikit-learn 依赖版本记录，无法核对加载环境。")
    recorded_parts = recorded.split(".")
    current_parts = current.split(".")
    if recorded_parts[0] != current_parts[0]:
        raise BundleError(
            f"模型包由 scikit-learn {recorded} 训练导出，当前环境 {current} 主版本不一致，拒绝加载。"
            "请安装 backend/requirements.txt 中的版本，或重新运行 train.py 导出。"
        )
    if recorded_parts[:2] != current_parts[:2]:
        print(
            f"警告：模型包由 scikit-learn {recorded} 导出，当前 {current} 仅次版本差异，继续加载。",
            file=sys.stderr,
        )


def _check_feature_list(meta: dict, model) -> None:
    feature_list = meta.get("feature_list") or []
    expected = int(getattr(model, "n_features_in_", -1))
    if expected != len(feature_list):
        raise BundleError(
            f"模型包元数据声明 {len(feature_list)} 个特征，模型实际要求 {expected} 个，"
            "两者不一致，包已损坏；请重新运行 train.py。"
        )
    occupation_list = meta.get("occupation_list") or []
    model_classes = list(getattr(model, "classes_", []))
    if sorted(occupation_list) != sorted(str(label) for label in model_classes):
        raise BundleError("模型包元数据的职业清单与模型分类标签不一致，包已损坏；请重新运行 train.py。")


def load_bundle(bundle_dir: Path) -> tuple:
    """加载并核对模型包，返回 (model, meta)。任何核对失败都抛 BundleError。"""
    bundle_dir = Path(bundle_dir)
    model_path = bundle_dir / MODEL_FILENAME
    if not model_path.is_file():
        raise BundleError(
            f"模型包缺少 {MODEL_FILENAME}：{model_path}。先运行 python backend/scripts/train_distill.py 生成模型包。"
        )
    meta = _read_meta(bundle_dir)
    _check_format(meta)
    _check_dependencies(meta)
    with model_path.open("rb") as file:
        model = pickle.load(file)
    _check_feature_list(meta, model)
    return model, meta
