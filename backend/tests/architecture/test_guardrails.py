# -*- coding: utf-8 -*-
"""X16 规则守门测试：质量门的命令与道数、lint 规则、豁免登记、契约字段。

四条守的都是「团队约定本身」，不是业务逻辑：
1. scripts/ci.py 的质量门命令与道数不允许被悄悄删减（与 AGENTS.md §3 逐字对应）；
2. pyproject 的 ruff 规则组不允许被悄悄放宽（E4/E7/E9/F/I 必须仍在）；
3. 所有 per-file-ignores / mypy overrides 必须在 docs/decisions.md ADR-014 登记
   （这里维护登记快照；新增豁免须同时改 ADR-014 与本快照，两处缺一即红；
   修复后删除豁免属于收紧，允许通过）；
4. 契约模型的关键字段不允许被删除（新增字段不拦）。

"不许改 sys.path" 由同目录 test_architecture.py::test_production_no_syspath_or_chdir 守护。
每条都做过「改掉它 → 测试变红 → 复原」实验，记录见 docs/self-assessment.md 的 X16 行。
"""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

from packages.core import schemas

ROOT = Path(__file__).resolve().parents[3]

# 与 AGENTS.md §3 / scripts/ci.py 逐字对应的质量门命令（PY 渲染为 <PY> 占位）
REQUIRED_COMMANDS = [
    "<PY> -m ruff check backend scripts/ci.py",
    "<PY> -m ruff format --check backend scripts/ci.py",
    "<PY> -m mypy backend/packages",
    "<PY> -m pytest backend/tests/architecture -q",
    "<PY> -m pytest backend/tests -q",
    "<PY> -m coverage erase",
    "<PY> -m coverage run --source=backend/packages -m pytest backend/tests -q",
    "<PY> -m coverage report",
]
EXPECTED_STEPS = {"ruff-lint", "ruff-format", "mypy", "architecture", "pytest", "coverage"}

# 与 docs/decisions.md ADR-014 登记表一致；新增豁免必须先改 ADR-014 再改这里
REGISTERED_PER_FILE_IGNORES = {
    "backend/packages/core/schemas.py": {"F401", "I001"},
    "backend/packages/service/routers/occupations.py": {"I001"},
    "backend/packages/training/inference.py": {"I001"},
    "backend/scripts/analyze_lagou.py": {"F541"},
    "backend/scripts/build_dataset.py": {"E731"},
    "backend/tests/test_api_contract.py": {"I001"},
    "backend/tests/test_health.py": {"F401", "I001"},
    "backend/tests/test_name_mapping.py": {"F401", "I001"},
    "backend/tests/test_recommend.py": {"I001"},
    "backend/tests/test_response_envelope.py": {"I001"},
    "backend/tests/smoke_test.py": {"F541"},
}
REGISTERED_MYPY_OVERRIDES = {
    "packages.core.schemas",
    "packages.training.matcher",
    "packages.service.routers.recommend",
    "packages.service.routers.health",
}

# 契约关键字段快照（只守删除，不拦新增）
CONTRACT_FIELDS = {
    "SkillInput": {"skill_id", "self_level", "evidence_level"},
    "CareerGoalsInput": {"target_occupations"},
    "ProfileInput": {"user_id", "skills", "career_goals"},
    "RecommendationRequest": {"profile"},
    "ApiResponse": {"code", "message", "data", "request_id"},
    "CareerRecommendation": {"occupation_id", "occupation_name", "match_score", "skill_gaps"},
    "RecommendResponseData": {"user_id", "model_version", "recommendations"},
    "RecommendationsResponseData": {"user_id", "model_version", "recommendations", "development_paths"},
    "DevelopmentNode": {"node_id", "skill_id", "name", "status", "priority"},
    "DevelopmentPath": {"path_id", "occupation_id", "nodes"},
    "TreeNode": {"node_id", "parent_id", "node_type", "level", "order", "status", "priority"},
}


def _render_run_call(node: ast.AST) -> str | None:
    """把 run([...]) 调用的字面量参数渲染为命令字符串；PY 变量渲染为 <PY>。"""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "run"):
        return None
    if len(node.args) != 1 or not isinstance(node.args[0], ast.List):
        return None
    tokens: list[str] = []
    for element in node.args[0].elts:
        if isinstance(element, ast.Constant) and isinstance(element.value, str):
            tokens.append(element.value)
        elif isinstance(element, ast.Name):
            tokens.append(f"<{element.id}>")
        else:
            return None
    return " ".join(tokens)


def _parse_gate() -> tuple[list[str], list[str]]:
    source = (ROOT / "scripts" / "ci.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    commands: list[str] = []
    steps: list[str] = []
    for node in ast.walk(tree):
        rendered = _render_run_call(node)
        if rendered:
            commands.append(rendered)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "append"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "results"
            and node.args
            and isinstance(node.args[0], ast.Tuple)
            and node.args[0].elts
            and isinstance(node.args[0].elts[0], ast.Constant)
        ):
            steps.append(str(node.args[0].elts[0].value))
    return commands, steps


def test_quality_gate_commands_intact():
    """质量门的关键命令一条都不能少（删/改任何一条都会红）。"""
    commands, _ = _parse_gate()
    missing = [command for command in REQUIRED_COMMANDS if command not in commands]
    assert not missing, f"质量门缺少命令：{missing}；当前命令：{commands}"


def test_quality_gate_steps_not_reduced():
    """质量门的道数（results 记录项）不允许减少，六项缺一即红。"""
    _, steps = _parse_gate()
    assert EXPECTED_STEPS <= set(steps), f"质量门步骤缺失：{EXPECTED_STEPS - set(steps)}"


def test_lint_rules_not_relaxed():
    """ruff 规则组不允许被删减：E4/E7/E9/F/I 必须仍全部在 select 中。"""
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    select = set(config["tool"]["ruff"]["lint"]["select"])
    assert {"E4", "E7", "E9", "F", "I"} <= select, f"ruff 规则被放宽：{sorted({'E4', 'E7', 'E9', 'F', 'I'} - select)}"


def test_exemptions_registered():
    """每一条 per-file-ignore / mypy override 都必须在 ADR-014 登记快照内。"""
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    per_file = config["tool"]["ruff"]["lint"].get("per-file-ignores", {})
    unregistered = {
        path: sorted(set(codes) - REGISTERED_PER_FILE_IGNORES.get(path, set()))
        for path, codes in per_file.items()
        if set(codes) - REGISTERED_PER_FILE_IGNORES.get(path, set())
    }
    assert not unregistered, f"未在 ADR-014 登记的 per-file-ignores：{unregistered}"

    override_modules = set()
    for override in config["tool"]["mypy"].get("overrides", []):
        override_modules.update(override.get("module", []))
    unregistered_modules = override_modules - REGISTERED_MYPY_OVERRIDES
    assert not unregistered_modules, f"未在 ADR-014 登记的 mypy overrides：{sorted(unregistered_modules)}"

    decisions = (ROOT / "docs" / "decisions.md").read_text(encoding="utf-8")
    assert "ADR-014" in decisions, "docs/decisions.md 缺少 ADR-014 登记表"


def test_contract_fields_intact():
    """契约模型的已登记字段不允许删除（字段被删即红）。"""
    missing: dict[str, list[str]] = {}
    for class_name, expected in CONTRACT_FIELDS.items():
        model = getattr(schemas, class_name, None)
        assert model is not None, f"契约类被删除：{class_name}"
        absent = expected - set(model.model_fields)
        if absent:
            missing[class_name] = sorted(absent)
    assert not missing, f"契约字段被删除：{missing}"
