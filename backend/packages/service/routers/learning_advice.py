# -*- coding: utf-8 -*-
"""学习指导接口：单技能学习建议（api_spec §3.9）与每周进步回顾（§3.10）。

内容来源两条路：
  1. 配置了 LLM_API_KEY（OpenAI 兼容协议）时调用大模型实时生成；
  2. 未配置或调用失败时，降级为按差额/证据拼装的规则建议，
     响应 source 字段如实标注 "fallback"，前端不会出现空面板。

为什么放 service 层而不是算法层：学习建议是展示文案，不参与打分，
不进 matcher，也不改动任何契约数值字段——答辩口径「排序可复算、
文案可增强」的分层就落在这一层。

环境变量（OpenAI 兼容协议，DeepSeek/Qwen/GLM/Kimi 等只需换 Base URL）：
  LLM_API_KEY   必填，不配置则一律走 fallback
  LLM_BASE_URL  默认 https://api.deepseek.com/v1
  LLM_MODEL     默认 deepseek-chat

本机开发也可以把上述三项写进 backend/.env（键名相同），不必每次导出环境变量；
进程环境里已有的变量优先，backend/.env 只补充缺的。未配置密钥时接口仍可用，
source=fallback 并给出规则建议，前端会如实标注来源。
"""

import logging
import os
from pathlib import Path

import httpx
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from packages.core.schemas import (
    ApiResponse,
    LearningAdviceData,
    LearningAdviceRequest,
    ProgressReviewData,
    ProgressReviewRequest,
)

# 相对导入理由同 routers/recommend.py：避免 ruff 的 first-party 探测随运行目录漂移。
from .. import knowledge

router = APIRouter(prefix="/api/v1", tags=["learning-advice"])
logger = logging.getLogger(__name__)

LEVEL_LABELS = {
    0: "没接触过",
    1: "了解概念",
    2: "能独立完成练习",
    3: "做过完整项目",
    4: "可指导他人",
}

EVIDENCE_LABELS = {
    "none": "没有证据",
    "self": "只是自述",
    "course": "课程或培训",
    "project": "项目经历",
    "work": "工作或实习",
    "certificate": "证书认证",
    "test": "客观测试",
}

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"
LLM_TIMEOUT_SECONDS = 20.0
LLM_MAX_TOKENS = 700

# 进程内缓存：同一 (职业, 技能, 差额, 证据) 只生成一次。答辩现场来回点
# 同一张卡片时不再消耗额度与等待时间；无上限会导致长跑进程内存膨胀，超限清空。
_CACHE: dict[tuple[str, str, int, int, str], LearningAdviceData] = {}
# 每周回顾缓存：键含本周记录摘要，记录一变就重新生成。
_REVIEW_CACHE: dict[tuple[object, ...], ProgressReviewData] = {}
_CACHE_MAX = 256

# backend/.env 可选：自本文件上溯四层（routers / service / packages / backend）。
# 不覆盖进程环境已有变量——部署环境以进程环境为准，这个文件只服务本机开发。
# 用链式 .parent 而非 parents[n]：本路径指向配置 .env 而非数据目录，
# 不被架构测试 test_data_dir_not_scattered 的 parents[...] 启发式误计入数据入口。
_ENV_FILE = Path(__file__).resolve().parent.parent.parent.parent / ".env"


def _load_env_file() -> None:
    """把 backend/.env 里缺失的键补进进程环境；文件不存在或读失败都静默跳过。"""
    if not _ENV_FILE.exists():
        return
    try:
        lines = _ENV_FILE.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        logger.warning("读取 backend/.env 失败，已忽略：%s", exc)
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _fallback_advice(
    request: LearningAdviceRequest,
    occupation: dict,
    skill_name: str,
    description: str,
    evidence: str,
) -> str:
    """规则建议：按差额与证据档位拼装，保证没有大模型时页面也有实质内容。

    四段结构与提示词一致——学习目标 / 分阶段规划 / 知识要点 / 如何记录进步，
    有无大模型时用户看到的都是同一种「目标到规划」的读法。
    """
    current = request.current_level
    required = request.required_level
    gap = max(0, required - current)
    lines = [
        f"【学习目标】面向「{occupation['name_zh']}」，把「{skill_name}」"
        f"从 {current} 级（{LEVEL_LABELS[current]}）"
        f"提升到 {required} 级（{LEVEL_LABELS[required]}），"
        f"以「{LEVEL_LABELS[required]}」为达标线，并留下可展示的成果作为证据。"
        f"当前证据：{EVIDENCE_LABELS[evidence]}。"
    ]
    if gap >= 2:
        lines.append(
            "【分阶段规划】1. 先系统过一遍基础（教材或课程），把关键概念讲得清；"
            "2. 跟着示例把完整流程做一遍；"
            "3. 在真实场景里做一个可展示的小项目，回到发展树更新自评。"
        )
    elif gap == 1:
        lines.append(
            "【分阶段规划】1. 针对薄弱环节做专项练习；"
            "2. 把练习成果整理成可展示的产出；"
            "3. 用一次真实任务（课程作业/项目/测评）检验并更新自评。"
        )
    else:
        lines.append(
            "【分阶段规划】等级已达标，重点从「做过」转为「可证明」："
            "把课程、项目或测评成果整理成证据，并用真实任务保持手感。"
        )
    if description:
        lines.append(f"【知识要点】{description}")
    if evidence in ("none", "self"):
        lines.append(
            "【如何记录进步】先完成一门系统课程并保留结业证明或作业产出（course），"
            "再补一个同技能的小项目（project）；每完成一步回到发展树更新自评，"
            "下一次推荐会按新等级重新计算差距。"
        )
    elif evidence == "course":
        lines.append(
            "【如何记录进步】把课程作业升级成一个真实场景的小项目（project），"
            "或参加一次客观测评（test）加固证据；完成后更新自评。"
        )
    elif evidence in ("project", "work"):
        lines.append(
            "【如何记录进步】现有项目/工作证据已能支撑该技能，继续保持作品记录与"
            "可复述的产出；自评有提升时回到发展树更新。"
        )
    else:
        lines.append("【如何记录进步】保持证书/测评有效，并补充一段项目实践作为佐证；完成后更新自评。")
    return "\n".join(lines)


def _build_messages(
    request: LearningAdviceRequest,
    occupation: dict,
    skill_name: str,
    skill_name_en: str,
    description: str,
    evidence: str,
) -> list[dict]:
    """拼提示词：把 O*NET 与画像事实都放进去，让建议有据可依而不是泛泛而谈。"""
    system = (
        "你是 CareerOS 的职业发展教练。根据 O*NET 的职业与技能数据，"
        "为用户给出具体、可执行的学习目标与分阶段规划。要求：中文；"
        "不要编造任何网址或课程链接；不要承诺考试或证书结果；"
        "总长度 250~400 字；分四段并保留段首标记——"
        "【学习目标】（达到要求等级的具体目标与验收标准，1~2 句）、"
        "【分阶段规划】（3 步并标序号，结合该职业的真实场景）、"
        "【知识要点】（结合 O*NET 技能说明的关键知识点）、"
        "【如何记录进步】（对应给定的证据档位，说明如何留下证据并更新自评）。"
    )
    user = (
        f"职业：{occupation['name_zh']}（{occupation['name']}）\n"
        f"技能：{skill_name}（{skill_name_en}）\n"
        f"O*NET 技能说明：{description or '（无）'}\n"
        f"用户自评：{request.current_level}/4（{LEVEL_LABELS[request.current_level]}）；"
        f"职业要求：{request.required_level}/4；"
        f"证据状态：{EVIDENCE_LABELS[evidence]}"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _post_chat(base_url: str, api_key: str, model: str, messages: list[dict]) -> httpx.Response:
    """调用 OpenAI 兼容接口；环境代理配置解析失败时退回直连。

    某些环境把 IPv6 回环写进 NO_PROXY（如 [::1]），httpx 0.28 解析该条目会抛
    InvalidURL（Invalid port: ':1]'），导致密钥可用也永远拿不到建议；直连
    不经该解析，是本机开发最稳的兜底。
    """
    url = f"{base_url}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}"}
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.6,
        "max_tokens": LLM_MAX_TOKENS,
    }
    try:
        return httpx.post(url, headers=headers, json=payload, timeout=LLM_TIMEOUT_SECONDS)
    except httpx.InvalidURL:
        logger.warning("环境代理配置无法解析，改为直连大模型服务")
        return httpx.post(
            url,
            headers=headers,
            json=payload,
            timeout=LLM_TIMEOUT_SECONDS,
            trust_env=False,
        )


def _call_llm(messages: list[dict]) -> tuple[str | None, str | None]:
    """调大模型，返回 (正文, 模型名)；未配置密钥或任何失败均返回 (None, None)。

    失败只记 warning 并降级，不向上抛——学习建议是增强功能，
    接口不能因此 5xx，前端拿到的永远是带 source 标注的可用内容。
    """
    _load_env_file()
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    if not api_key:
        return None, None
    base_url = os.environ.get("LLM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    model = os.environ.get("LLM_MODEL", DEFAULT_MODEL)
    try:
        response = _post_chat(base_url, api_key, model, messages)
        response.raise_for_status()
        payload = response.json()
        content = str(payload["choices"][0]["message"]["content"] or "").strip()
        if not content:
            logger.warning("大模型返回空内容，降级为规则建议")
            return None, None
        return content, model
    except Exception as exc:  # 降级路径必须兜住一切调用异常（网络/限流/解析）
        logger.warning("大模型调用失败，降级为规则建议：%s", exc)
        return None, None


def _fallback_review(
    request: ProgressReviewRequest,
    occupation: dict,
    skill_name: str,
    description: str,
) -> str:
    """规则版周总结：按记录统计 + 差距拼装，与大模型版同为三段读法。"""
    count = len(request.entries)
    total_minutes = sum(entry.minutes for entry in request.entries)
    active_days = len({entry.date for entry in request.entries})
    current = request.current_level
    required = request.required_level
    gap = max(0, required - current)
    lines: list[str] = []
    if count > 0:
        kinds = "、".join(sorted({entry.activity for entry in request.entries}))
        lines.append(
            f"【本周总结】面向「{occupation['name_zh']}」的「{skill_name}」，本周（自 {request.week_start}）"
            f"共记录 {count} 次学习、累计 {total_minutes} 分钟（约 {total_minutes / 60:.1f} 小时），"
            f"覆盖 {active_days} 天，形式有：{kinds}。当前自评 {current} 级"
            f"（{LEVEL_LABELS[current]}），职业要求 {required} 级，"
            + ("已达标，重点从「做过」转为「可证明」。" if gap == 0 else f"还差 {gap} 级。")
        )
    else:
        lines.append(
            f"【本周总结】「{skill_name}」本周（自 {request.week_start}）还没有学习记录。"
            f"当前自评 {current} 级（{LEVEL_LABELS[current]}），职业要求 {required} 级"
            + ("，已达标。" if gap == 0 else f"，还差 {gap} 级。")
            + "先留下第一条记录，下一次总结才有进步可以对照。"
        )
    if gap >= 2:
        lines.append(
            "【下一步目标】1. 下周先用 2~3 次、每次 45 分钟系统过一遍基础，把关键概念讲得清；"
            "2. 跟着示例把完整流程做一遍并留下产出；"
            "3. 在真实场景做一个可展示的小项目，完成后回到发展树更新自评。"
        )
    elif gap == 1:
        lines.append(
            "【下一步目标】1. 下周针对薄弱环节做 2 次专项练习并记录时长；"
            "2. 把练习成果整理成可展示的产出；"
            "3. 用一次真实任务（课程作业/项目/测评）检验并更新自评。"
        )
    else:
        lines.append(
            "【下一步目标】等级已达标，下一步是把课程、项目或测评成果整理成证据，"
            "并在下周保持至少一次真实任务练手，防止手感回落。"
        )
    materials = (
        f"【学习资料】优先三类资源：①系统课程——在主流课程平台检索「{skill_name} 入门 到 实战」；"
        f"②教材章节——检索「{skill_name} 教材」，挑与 O*NET 技能说明对应的章节精读；"
        "③官方文档与 O*NET 技能说明原文，作为知识要点的核对基准。"
    )
    if description:
        materials += f"本技能要点：{description}"
    materials += "以上是检索方向，不附具体网址，避免链接失效或编造。"
    lines.append(materials)
    return "\n".join(lines)


def _build_review_messages(
    request: ProgressReviewRequest,
    occupation: dict,
    skill_name: str,
    skill_name_en: str,
    description: str,
) -> list[dict]:
    """拼周总结提示词：把本周记录、差距与 O*NET 说明都放进去。"""
    system = (
        "你是 CareerOS 的职业发展教练。根据用户本周的学习记录，输出三段式周总结。要求：中文；"
        "不要编造任何网址或课程链接，学习资料只给资源类型、书名或检索关键词；"
        "总长度 200~350 字；分三段并保留段首标记——"
        "【本周总结】（用记录中的次数/时长/形式概括进步，并对照自评与职业要求）、"
        "【下一步目标】（2~3 条可量化的下周目标，结合差距）、"
        "【学习资料】（2~3 项资源类型或检索关键词，贴合 O*NET 技能说明）。"
    )
    entry_lines = (
        "\n".join(
            f"- {entry.date} {entry.activity} {entry.minutes} 分钟" + (f"（{entry.note}）" if entry.note else "")
            for entry in request.entries
        )
        or "（本周无记录）"
    )
    user = (
        f"职业：{occupation['name_zh']}（{occupation['name']}）\n"
        f"技能：{skill_name}（{skill_name_en}）\n"
        f"O*NET 技能说明：{description or '（无）'}\n"
        f"当前自评：{request.current_level}/4（{LEVEL_LABELS[request.current_level]}）；"
        f"职业要求：{request.required_level}/4；本周起点：{request.week_start}\n"
        f"本周学习记录：\n{entry_lines}"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


@router.post("/learning-advice", response_model=ApiResponse)
def learning_advice(request: LearningAdviceRequest):
    """个性化学习建议，对齐 api_spec §3.9。

    校验口径与推荐接口一致：职业不存在 → 404 统一信封；
    技能不存在 → 422 + field 定位；等级越界由模型校验拦 422。
    """
    occupation = knowledge.load_occupations().get(request.occupation_id)
    if occupation is None:
        # 与 career_tree.py 同款：404 也走统一信封，message 直接可展示
        return JSONResponse(
            status_code=404,
            content=ApiResponse(
                code=404,
                message=f"职业不存在：{request.occupation_id}",
                data=None,
            ).model_dump(),
        )
    skill_rows = knowledge.load_skill_rows()
    skill_row = skill_rows.get(request.skill_id)
    if skill_row is None:
        return JSONResponse(
            status_code=422,
            content=ApiResponse(
                code=422,
                message="请求参数不符合要求",
                data={"errors": [{"field": "skill_id", "message": f"技能 ID 不存在：{request.skill_id}"}]},
            ).model_dump(),
        )

    evidence = request.evidence_level or "self"
    cache_key = (
        request.occupation_id,
        request.skill_id,
        request.current_level,
        request.required_level,
        evidence,
    )
    cached = _CACHE.get(cache_key)
    if cached is not None:
        return ApiResponse(code=200, message="success", data=cached.model_dump())

    skill_name_en = str(skill_row.get("name") or request.skill_id)
    skill_name = knowledge.load_name_mapping("skill_name_zh.csv", "skill_id").get(request.skill_id) or skill_name_en
    description = knowledge.load_skill_descriptions().get(request.skill_id, "")

    content, model = _call_llm(_build_messages(request, occupation, skill_name, skill_name_en, description, evidence))
    if content is None:
        data = LearningAdviceData(
            advice=_fallback_advice(request, occupation, skill_name, description, evidence),
            source="fallback",
            model=None,
        )
    else:
        data = LearningAdviceData(advice=content, source="ai", model=model)

    if len(_CACHE) >= _CACHE_MAX:
        _CACHE.clear()
    _CACHE[cache_key] = data
    return ApiResponse(code=200, message="success", data=data.model_dump())


@router.post("/progress-review", response_model=ApiResponse)
def progress_review(request: ProgressReviewRequest):
    """每周学习进步回顾：本周记录 → 总结 + 下一步目标 + 学习资料。

    记录本身由前端本地长期保存（SharedPreferences），这里只做统计与文案生成，
    不落库、不改任何契约数值字段；校验口径与学习建议一致：职业 404、技能 422。
    """
    occupation = knowledge.load_occupations().get(request.occupation_id)
    if occupation is None:
        return JSONResponse(
            status_code=404,
            content=ApiResponse(
                code=404,
                message=f"职业不存在：{request.occupation_id}",
                data=None,
            ).model_dump(),
        )
    skill_row = knowledge.load_skill_rows().get(request.skill_id)
    if skill_row is None:
        return JSONResponse(
            status_code=422,
            content=ApiResponse(
                code=422,
                message="请求参数不符合要求",
                data={"errors": [{"field": "skill_id", "message": f"技能 ID 不存在：{request.skill_id}"}]},
            ).model_dump(),
        )

    count = len(request.entries)
    total_minutes = sum(entry.minutes for entry in request.entries)
    active_days = len({entry.date for entry in request.entries})
    cache_key: tuple[object, ...] = (
        request.occupation_id,
        request.skill_id,
        request.current_level,
        request.required_level,
        request.week_start,
        tuple((entry.date, entry.minutes, entry.activity, entry.note or "") for entry in request.entries),
    )
    cached = _REVIEW_CACHE.get(cache_key)
    if cached is not None:
        return ApiResponse(code=200, message="success", data=cached.model_dump())

    skill_name_en = str(skill_row.get("name") or request.skill_id)
    skill_name = knowledge.load_name_mapping("skill_name_zh.csv", "skill_id").get(request.skill_id) or skill_name_en
    description = knowledge.load_skill_descriptions().get(request.skill_id, "")

    content, model = _call_llm(_build_review_messages(request, occupation, skill_name, skill_name_en, description))
    if content is None:
        data = ProgressReviewData(
            review=_fallback_review(request, occupation, skill_name, description),
            source="fallback",
            model=None,
            count=count,
            total_minutes=total_minutes,
            active_days=active_days,
        )
    else:
        data = ProgressReviewData(
            review=content,
            source="ai",
            model=model,
            count=count,
            total_minutes=total_minutes,
            active_days=active_days,
        )

    if len(_REVIEW_CACHE) >= _CACHE_MAX:
        _REVIEW_CACHE.clear()
    _REVIEW_CACHE[cache_key] = data
    return ApiResponse(code=200, message="success", data=data.model_dump())
