#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : prediction_log.py
# @Path       : backend/packages/service/prediction_log.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-11-26 16:10:00
# @Version    : v1.0.0
"""预测记录：每次推荐成功后追加一行 JSONL（清单「加分项二：预测记录与回流」）。

为什么值得做：
    服务是无状态的，"这次推荐用了哪版模型、什么样的画像、返回了什么"过一小时就查不到。
    预测记录把一次请求固化成一行，同一行里的 request_id 与响应体、响应头、日志是同一个，
    于是"线上发生了什么"第一次可以被事后复现。这也是漂移监控（加分项三）的数据来源。

为什么写失败绝不能影响响应：
    记录是旁路（清单原文"旁路"）。磁盘满、权限错、路径被占，都只应该打一条 warning，
    让调用方照常拿到推荐结果——把观测能力做成故障源，是这类功能最常见的翻车方式。
    所有异常都在 record_prediction 内部吞掉，调用点不需要 try。

为什么路径从 core.settings 取：
    架构测试锁定"数据目录推算点不得新增"。本模块不写 parents[N]，
    改为读 settings.predictions_path——既满足约束，也符合"配置与路径收敛到一处"
    的方向（ADR-011 复审条件③）。

写与读放在同一个模块：
    JSONL 的行结构就是这里的 build_record 定义的。回读逻辑如果另起一份，
    字段一改就是"写的时候叫 match_score、读的时候找 score"，两边各自都能跑，
    合起来没人对得上。所以 read_records / aggregate_by_occupation 也放这里，
    格式的唯一定义点只有这一个文件。

文件位置与生命周期：
    backend/predictions.jsonl，已在 .gitignore 第 18 行预留（不提交，属运行时产物）。
    演示与验收时删掉重来即可，不影响任何冻结数据。
"""

import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from packages.core.request_context import current_request_id
from packages.core.settings import get_settings

logger = logging.getLogger(__name__)

# 路径统一由 core.settings 给（data_dir 的上一级 = backend，落 backend/predictions.jsonl）。
# 原来写的是 knowledge.DATA_DIR.parent——同一件事依赖"knowledge 里那常量正好是
# backend/data"这个隐含约定，读代码要翻过去确认；settings.predictions_path 把约定写成属性。
PREDICTIONS_PATH = get_settings().predictions_path

# 画像里可能出现的"每周投入时长"字段名（前端传参口径不统一时逐个试）
_WEEKLY_HOUR_KEYS = ("weekly_hours", "hours_per_week", "weekly_hours_invested")


def _profile_digest(profile) -> dict:
    """画像摘要：技能数、每周时长、逐条自评等级。

    只记能解释推荐结果的最小集合，不记 user_id 等可识别信息——
    预测记录是运行日志，不是用户档案。
    """
    skills = getattr(profile, "skills", None) or []
    digest = {
        "skill_count": len(skills),
        "skills": {item.skill_id: item.self_level for item in skills},
        # 证据等级是 ADR-013 三项监控里的第三项；不记的话 monitor.py 永远只能算两项。
        # 未传时记 "none"，与 training.matcher._normalize_evidence 的归一结果一致。
        "evidence_levels": {item.skill_id: item.evidence_level or "none" for item in skills},
    }
    extra = getattr(profile, "model_extra", None) or {}
    for key in _WEEKLY_HOUR_KEYS:
        if key in extra and extra[key] is not None:
            digest["weekly_hours"] = extra[key]
            break
    return digest


def _contributions(top_recommendation) -> list[dict]:
    """第一条推荐的逐项贡献：importance × gap，取前 5 条。

    与 matcher 的打分口径一致：差距越大、该技能越重要，对排序的影响越大。
    这里只做记录，不参与打分，避免"记录逻辑反过来影响结果"。
    """
    gaps = getattr(top_recommendation, "skill_gaps", None) or []
    scored = []
    for gap in gaps:
        if gap.gap <= 0:
            continue
        importance = gap.importance if gap.importance is not None else 0.0
        scored.append(
            {
                "skill_id": gap.skill_id,
                "gap": gap.gap,
                "importance": round(float(importance), 4),
                "weight": round(float(importance) * gap.gap, 4),
            }
        )
    scored.sort(key=lambda item: item["weight"], reverse=True)
    return scored[:5]


def build_record(profile, recommendations, model_version: str) -> dict:
    """组装一行记录。字段对齐清单要求：id、时间、模型版本、画像摘要、返回与贡献。

    model_version 由调用方传入而不是这里 import training 的常量：
    架构测试禁止 service 新增对 training 的依赖（ADR-009 只放行 recommend.py 的推理入口），
    记录模块没必要为了一个字符串去踩这条线。
    """
    return {
        "request_id": current_request_id(),
        "ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "model_version": model_version,
        "profile": _profile_digest(profile),
        "returns": [
            {
                "occupation_id": item.occupation_id,
                "match_score": round(float(item.match_score), 4),
            }
            for item in recommendations
        ],
        "contributions": _contributions(recommendations[0]) if recommendations else [],
    }


def record_prediction(profile, recommendations, model_version: str) -> None:
    """追加一行预测记录。任何失败都只在日志里留痕，不抛给调用方。"""
    try:
        record = build_record(profile, recommendations, model_version)
        PREDICTIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with PREDICTIONS_PATH.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
    except (OSError, TypeError, ValueError) as exc:
        # 旁路失败：warning 即可，绝不把 500 抛给前端
        logger.warning("预测记录写入失败（不影响本次响应）：%s", exc)


def read_records(path: Path | None = None) -> tuple[list[dict], list[str]]:
    """读回预测记录，返回 (合法记录, 坏行说明)。

    为什么不 json.load 整个文件：JSONL 是逐行追加的，进程被杀、磁盘满，
    都可能留下半行。整文件解析一次失败就把前面所有好记录一起废掉，
    回读脚本从此不可用——观测数据本身成了新的故障点，得不偿失。
    所以逐行解析，坏行只计数并说明原因，不影响其余行。

    文件不存在不算错误：还没发过推荐就是这个状态，返回空列表由调用方决定怎么提示。
    """
    target = path or PREDICTIONS_PATH
    records: list[dict] = []
    broken: list[str] = []
    if not target.is_file():
        return records, broken

    with target.open(encoding="utf-8") as file:
        for lineno, raw_line in enumerate(file, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                broken.append(f"第 {lineno} 行不是合法 JSON：{exc.msg}")
                continue
            if not isinstance(record, dict) or not isinstance(record.get("returns"), list):
                broken.append(f"第 {lineno} 行不是一条预测记录（缺 returns 列表）")
                continue
            records.append(record)
    return records, broken


@dataclass
class _OccupationStat:
    """单个职业的汇总累加器。用 dataclass 而不是套 dict，是为了让字段名带上类型。"""

    occupation_id: str
    exposures: int = 0
    score_sum: float = 0.0
    max_score: float = 0.0
    top1_count: int = 0


def aggregate_by_occupation(records: Iterable[dict]) -> list[dict]:
    """按职业汇总曝光情况：曝光次数、平均分、最高分、拿过几次第一名。

    这是"回流"的读数口径，三个数各自回答一个问题：
      * exposures 高、avg_score 低 → 它总在兜底位被推上来，说明技能库覆盖够不着用户；
      * exposures 为 0             → 当前画像分布压根没碰过它，不是"表现好"；
      * top1_count / exposures     → 把它推给用户时，有多大概率是真首选。
    只做统计、不自动回流训练：分数怎么用、阈值多少要人看数据后定，
    脚本替人拍板等于把"监控"变成"猜"。
    """
    stats: dict[str, _OccupationStat] = {}
    for record in records:
        for rank, item in enumerate(record.get("returns") or []):
            if not isinstance(item, dict):
                continue
            occupation_id = str(item.get("occupation_id") or "")
            if not occupation_id:
                continue
            stat = stats.setdefault(occupation_id, _OccupationStat(occupation_id))
            score = float(item.get("match_score") or 0.0)
            stat.exposures += 1
            stat.score_sum += score
            stat.max_score = max(stat.max_score, score)
            if rank == 0:
                stat.top1_count += 1

    rows = [
        {
            "occupation_id": stat.occupation_id,
            "exposures": stat.exposures,
            "avg_score": round(stat.score_sum / stat.exposures, 4),
            "max_score": round(stat.max_score, 4),
            "top1_count": stat.top1_count,
        }
        for stat in stats.values()
    ]
    # 曝光多的在前；同样多时平均分高的在前，方便一眼看出"谁被兜底推上来"
    rows.sort(key=lambda row: (row["exposures"], row["avg_score"]), reverse=True)
    return rows
