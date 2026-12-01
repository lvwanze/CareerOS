import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from packages.core.schemas import (
    ApiResponse,
    CareerRecommendation,
    DevelopmentNode,
    DevelopmentPath,
    ProfileInput,
    RecommendationRequest,
    RecommendationsResponse,
    RecommendationsResponseData,
    SkillOption,
)
from packages.training.inference import MODEL_VERSION, generate_recommendations

# 相对导入（.. 即 packages.service）：写成 from packages.service import knowledge 时，
# ruff 的 first-party 探测会把 packages.service 判成本地包、把 packages.training 判成三方包，
# 两个导入因此被要求分组加空行；而这个探测依赖运行目录，CI 与本机给出相反结论。
# 相对导入固定归入 local 组，不受探测影响，两边判断一致。
from .. import knowledge
from ..prediction_log import record_prediction

router = APIRouter(prefix="/api/v1", tags=["recommend"])
logger = logging.getLogger(__name__)


def _load_skill_catalog(used_only: bool = False) -> list[SkillOption]:
    """技能列表。默认全量 35 条并逐条标注 used_in_kb；used_only=True 只给可选项。

    读表与中文名回退统一走 knowledge.py——技能列表、职业详情、发展树三处
    各读各的，迟早会出现同一技能在三个接口里三种写法。
    """
    return knowledge.load_skill_options(used_only=used_only)


@router.get("/skills", response_model=ApiResponse)
async def list_skills(used_only: bool = False):
    """可用技能列表，对齐 api_spec §3.5。

    为什么默认返回 35 条而不是 33 条：used_in_kb 以前写死 True，两条零引用技能
    （Equipment Selection、Installation）被直接过滤掉，字段恒真等于没有信息量，
    前端也无从知道这两条为什么不在列表里。现在全量返回、逐条现算标注，
    前端照旧按 used_in_kb=true 过滤即可还原成 33 条可选项。
    """
    return ApiResponse(code=200, message="success", data=_load_skill_catalog(used_only=used_only))


def _load_known_skill_ids() -> set[str]:
    """知识库技能表全量 ID（35 条），不是只认被职业引用的 33 条。

    零引用技能传进来不会得出错误结论，只是不贡献分数；「技能表里根本没有」
    才是请求错误。前端可选项以 GET /api/v1/skills?used_only=true 为准。
    """
    return knowledge.load_skill_ids()


def _load_occupation_requirements() -> list[dict]:
    """推荐算法输入：每个职业 + 它的技能要求（含 IM 与要求等级）。"""
    return knowledge.load_occupation_requirements()


def _reject_unknown_skill_ids(profile: ProfileInput) -> JSONResponse | None:
    """技能 ID 必须存在于知识库。

    模型层只能保证 skill_id 是字符串，拼错的 ID 会一路进到算法，因匹配不到任何
    职业要求而贡献 0 分，接口却返回 200 —— 与「越界等级被静默丢弃」是同一类问题：
    调用方以为数据生效了，实际没有。这里按条目定位，一次列出全部无效 ID。
    """
    known_skill_ids = _load_known_skill_ids()
    errors = [
        {
            "field": f"profile.skills.{index}.skill_id",
            "message": f"技能 ID 不存在：{item.skill_id}",
        }
        for index, item in enumerate(profile.skills)
        if item.skill_id not in known_skill_ids
    ]
    if not errors:
        return None
    return JSONResponse(
        status_code=422,
        content=ApiResponse(
            code=422,
            message="请求参数不符合要求",
            data={"errors": errors},
        ).model_dump(),
    )


def _reject_empty_skills(profile: ProfileInput) -> JSONResponse | None:
    """skills 少于 1 条直接拒绝。冻结单要求至少 1 项。

    本函数只管条数；单条技能的 self_level 越界由 ProfileInput → SkillInput
    的 ge=0/le=4 在进入路由前拦成 422，不再走过滤式静默丢弃。
    """
    skills = profile.skills
    if isinstance(skills, list) and len(skills) >= 1:
        return None
    return JSONResponse(
        status_code=422,
        content=ApiResponse(
            code=422,
            message="请求参数不符合要求",
            data={"errors": [{"field": "profile.skills", "message": "至少填报 1 项技能"}]},
        ).model_dump(),
    )


TARGET_OCCUPATION_REASON = "目标方向：这是你在填报时选择的职业"


def _target_occupation_ids(profile: ProfileInput) -> list[str]:
    """画像里用户显式选择的职业方向（契约 §3.1 career_goals.target_occupations）。

    未知 ID 不报错：目标职业表达的是偏好而非查询条件，匹配不到时
    自然不出现在结果里，不影响其余推荐。
    """
    goals = profile.career_goals
    if goals is None:
        return []
    seen: set[str] = set()
    ids: list[str] = []
    for occupation_id in goals.target_occupations:
        if occupation_id and occupation_id not in seen:
            seen.add(occupation_id)
            ids.append(occupation_id)
    return ids


def _prioritize_target_occupations(
    profile: ProfileInput,
    user_skills: dict,
    occupation_requirements: list[dict],
    recommendations: list[CareerRecommendation],
) -> list[CareerRecommendation]:
    """目标职业置顶：算分与去重逻辑不变，只调整展示顺序。

    命中规则：
    1. 目标职业已在 Top-5 里 → 提到最前，理由加「目标方向」；
    2. 不在 → 用全量结果找回（28 个职业的分数本来都算过），重排后再截 5；
    3. 全量里也没有 → 它被 Jaccard 去重剔除（阈值 0.90，当前数据存在一对
       相似度 0.94 的职业）。用户显式选择的职业不参与去重竞争，
       关掉去重补算一次，只取回目标本身。

    match_score 公式与数值一律不动，答辩时「分数可复算」的口径保持成立。
    """
    target_ids = _target_occupation_ids(profile)
    if not target_ids:
        return recommendations
    target_set = set(target_ids)

    pool = recommendations
    if not target_set.issubset({item.occupation_id for item in pool}):
        pool = generate_recommendations(user_skills, occupation_requirements, limit=len(occupation_requirements))
    missing = target_set - {item.occupation_id for item in pool}
    if missing:
        relaxed = generate_recommendations(
            user_skills,
            occupation_requirements,
            limit=len(occupation_requirements),
            diversity_theta=1.0,
        )
        pool = pool + [item for item in relaxed if item.occupation_id in missing]

    by_id: dict[str, CareerRecommendation] = {}
    for item in pool:
        by_id.setdefault(item.occupation_id, item)
    targets: list[CareerRecommendation] = []
    for occupation_id in target_ids:
        item = by_id.get(occupation_id)
        if item is None:
            continue
        if TARGET_OCCUPATION_REASON not in item.recommendation_reasons:
            item.recommendation_reasons.insert(0, TARGET_OCCUPATION_REASON)
        targets.append(item)
    if not targets:
        return recommendations
    rest = [item for item in pool if item.occupation_id not in target_set]
    # 契约要求 recommendations 最多 5 条（schemas.RecommendationsResponseData）
    return (targets + rest)[:5]


@router.post("/recommendations", response_model=RecommendationsResponse)
async def recommend(request: RecommendationRequest):
    profile = request.profile
    rejected = _reject_empty_skills(profile)
    if rejected is not None:
        return rejected
    invalid = _reject_unknown_skill_ids(profile)
    if invalid is not None:
        return invalid
    # 等级范围由 SkillInput 保证（0～4），越界请求在进入本函数前已被 422 拦下，
    # 因此这里不再做过滤，避免"越界条目被静默丢弃、接口仍返回 200"。
    user_skills = {
        item.skill_id: {
            "level": item.self_level,
            "evidence": item.evidence_level,
        }
        for item in profile.skills
    }
    occupation_requirements = _load_occupation_requirements()
    recommendations = generate_recommendations(user_skills, occupation_requirements)
    recommendations = _prioritize_target_occupations(profile, user_skills, occupation_requirements, recommendations)
    development_paths = []
    for recommendation in recommendations:
        gaps = [gap for gap in recommendation.skill_gaps if gap.gap > 0]
        development_paths.append(
            DevelopmentPath(
                path_id=f"PATH-{recommendation.occupation_id}",
                occupation_id=recommendation.occupation_id,
                nodes=[
                    DevelopmentNode(
                        node_id=f"{recommendation.occupation_id}-{gap.skill_id}",
                        skill_id=gap.skill_id,
                        name=gap.skill_name_zh or gap.skill_name or gap.skill_id,
                        status="not_started",
                        priority=index,
                        description=f"将技能水平从 {gap.current_level} 提升至 {gap.required_level}",
                    )
                    for index, gap in enumerate(gaps, start=1)
                ],
            )
        )
    # 旁路记录一次预测（加分项二）：写在 return 之前，保证"返回了几条"与记录一致；
    # 写失败只在日志留 warning，不影响本次响应（见 prediction_log.record_prediction）。
    record_prediction(profile, recommendations, MODEL_VERSION)
    return RecommendationsResponse(
        data=RecommendationsResponseData(
            user_id=profile.user_id if profile.user_id is not None else "anonymous",
            model_version=MODEL_VERSION,
            recommendations=recommendations,
            development_paths=development_paths,
        )
    )
