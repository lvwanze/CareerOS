"""架构约束的显式放行清单（baseline allowlist）。

设计（清单 M5 P1「架构测试」）：
    架构测试扫描生产代码，检出违反分层/路径规范的越界；与本清单比对后：
      * 越界在清单内（已登记、有理由、有归属）→ 放行，不算违规；
      * 越界不在清单内（新引入）            → 构建失败。
    这样既让架构测试"进入 CI 且违反时构建失败"，又不把他人存量的、已有
    决策依据的现状判红——M5 不越界修改生产代码是本项目一贯边界。

每条放行项记录四要素：位置、约束、理由、依据/归属。删除或整改越界后，
应同步删除对应放行项；架构测试会在放行项"已不存在"时提示清理基线。

归属：M5 薛宏博（测试与质量）。依据：方案 A1「架构测试」、
《CareerOS 答辩验收清单》6.3 M5 P1。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Allowance:
    rule: str          # 约束名，与 test_*.py 中的 RULE 常量一致
    target: str        # 越界对象：模块导入路径 或 文件:行特征
    reason: str        # 为什么放行
    basis: str         # 依据（ADR 编号 / 清单条目 / 负责人）


# ---------------------------------------------------------------------------
# 约束 1：service 不依赖 training
# ---------------------------------------------------------------------------
# docs/decisions.md ADR-009「工程模块边界」要求：
#   "service 不直接调用 training 的训练脚本或训练入口。"
# recommend.py 导入的是 training.inference.generate_recommendations（**推理**入口，
# 非训练脚本/训练入口），按 ADR-009 字面不在禁止之列；README:335 亦写明
# "service 调用算法"属业务允许。新清单 5.2 指出这与方案 A1「api 只依赖 core」
# 存在口径冲突，须由 M3 代旭补专门 ADR 或收敛数据入口后再收紧。
# 故此处按 ADR-009 放行"推理调用"这一种，禁止任何新的 service→training 依赖。
SERVICE_TRAINING = [
    Allowance(
        rule="service_not_import_training",
        target="packages.service.routers.recommend -> packages.training.inference",
        reason=(
            "调用的是推理入口 generate_recommendations，非训练脚本/训练入口；"
            "README:335 允许 service 调用算法。"
        ),
        basis="ADR-009（docs/decisions.md）；M3 代旭待补专门 ADR 或数据入口层后收紧",
    ),
]

# ---------------------------------------------------------------------------
# 约束 2：生产代码禁止 sys.path / os.chdir
# ---------------------------------------------------------------------------
# 越界位置 conftest.py 与 smoke_test.py 均在 backend/tests/（**测试代码**），
# 不在本约束扫描范围 backend/packages/（生产代码）内，故生产代码当前 0 处越界，
# 此项放行清单为空 —— 测试一旦在 packages/ 下发现 sys.path/os.chdir 即失败。
# 清单点名的 conftest sys.path 属测试引导结构无关机制（见 acceptance/conftest.py），
# 由 P0-1/P0-2 的测试侧边界负责，不作为生产代码架构违规。
PROD_PATH_HACKS: list[Allowance] = []

# ---------------------------------------------------------------------------
# 约束 3：数据目录推算不散落（集中到统一 data 入口）
# ---------------------------------------------------------------------------
# 历史：2026-11-25 时有 4 处各算一次（knowledge.py、routers/health.py、
# routers/occupations.py、training/matcher.py），当时作为存量基线放行，
# 并写明复审条件"数据入口收敛完成后同步删除"（ADR-011 复审条件③）。
# 2026-12-01 已收敛：路径只在 packages/core/settings.py 里算一次（parents[2]），
# 上面 4 处全部改为读 get_settings()。原 4 条放行项按约定删除，
# 只留 settings.py 这 1 条——它就是"统一数据入口"本身，删了这条就没有合法位置。
# 新增第 2 处推算即失败。
DATA_DIR_RESOLUTION = [
    Allowance(
        rule="data_dir_not_scattered",
        target="packages/core/settings.py:DATA_DIR=parents[2]",
        reason=(
            "全仓唯一的数据目录推算点（BACKEND_DIR）。其余模块一律读 get_settings()，"
            "此处保留是收敛后的目标形态，不是待整改的存量"
        ),
        basis="ADR-011 复审条件③；2026-12-01 M3 代旭 收敛（原 4 处基线已删）",
    ),
]

ALL_ALLOWANCES = SERVICE_TRAINING + PROD_PATH_HACKS + DATA_DIR_RESOLUTION


def allowances_for(rule: str) -> list[Allowance]:
    return [a for a in ALL_ALLOWANCES if a.rule == rule]
