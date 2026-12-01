#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @File       : health.py
# @Path       : backend/packages/service/routers/health.py
# @Project    : CareerOS
# @Author     : 2428324206代旭
# @Date       : 2026-11-19 15:05:00
# @Version    : v1.0.0
"""存活探针与就绪探针。

两个探针的职责必须分开（这是课程硬要求，也是编排器的通用约定）：
- /health 只判断进程还活着，依赖挂了也要返 200，否则编排器会把一个正在等数据的
  服务反复重启；
- /ready 判断能不能干活，三表读不到就返 503，让流量别进来。

就绪检查是真读文件，不是 return True。答辩时把 data/processed 移走再打一次，
必须看到 503 —— 这是这套探针唯一的价值证明。
"""

import csv
import time

from fastapi import APIRouter
from fastapi.responses import JSONResponse

# 相对导入（... = packages）：写成 from packages.core.settings import ... 时，
# ruff 的 first-party 探测在 Windows 与 CI 的 Linux 上会给出相反结论——同一个
# `packages.core.settings` 在 knowledge.py 里判 first-party、在本文件判 third-party，
# 于是两边要求的空行不同，本机全绿、CI 报 I001。相对导入固定归 local 组，两边一致。
# （recommend.py / prediction_log.py 里是同一个坑，处理方式相同。）
from ...core.settings import get_settings

router = APIRouter(tags=["health"])

# 数据目录统一取 core.settings，不再在本文件用 parents[3] 自己推（ADR-011 复审条件③）。
# 保留 DATA_DIR / PROCESSED_DIR 两个名字：test_health.py 会 monkeypatch PROCESSED_DIR
# 指向临时目录来验证 503 分支，改名会把那条测试一起改坏。
DATA_DIR = get_settings().data_dir
PROCESSED_DIR = get_settings().processed_dir

# 必需列：缺一列就说明数据包不是 V1.0 那一份，宁可 503 也不要带病返回
REQUIRED_COLUMNS = {
    "occupations.csv": ("occupation_id", "name", "description", "category"),
    "skills.csv": ("skill_id", "name", "category"),
    "occupation_skills.csv": ("occupation_id", "skill_id", "importance", "required_level"),
}

CACHE_SECONDS = 10.0
_cache = {"checked_at": 0.0, "payload": None, "ready": False}


def _read_id_column(filename: str, column: str) -> set[str]:
    with (PROCESSED_DIR / filename).open(encoding="utf-8", newline="") as file:
        return {row[column] for row in csv.DictReader(file)}


def _probe_knowledge_base() -> tuple[bool, dict]:
    """真读三表：文件在、列齐、行数非空、关联表无孤儿外键。"""
    counts: dict[str, int] = {}

    for filename, required in REQUIRED_COLUMNS.items():
        path = PROCESSED_DIR / filename
        if not path.is_file():
            return False, {"reason": f"数据文件缺失: {filename}"}

        with path.open(encoding="utf-8", newline="") as file:
            reader = csv.DictReader(file)
            header = tuple(reader.fieldnames or ())
            missing = [column for column in required if column not in header]
            if missing:
                return False, {"reason": f"{filename} 缺列: {missing}"}
            counts[filename.replace(".csv", "")] = sum(1 for _ in reader)

        if counts[filename.replace(".csv", "")] <= 0:
            return False, {"reason": f"{filename} 是空表"}

    occupation_ids = _read_id_column("occupations.csv", "occupation_id")
    skill_ids = _read_id_column("skills.csv", "skill_id")

    orphan_occupation = 0
    orphan_skill = 0
    with (PROCESSED_DIR / "occupation_skills.csv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if row["occupation_id"] not in occupation_ids:
                orphan_occupation += 1
            if row["skill_id"] not in skill_ids:
                orphan_skill += 1

    if orphan_occupation or orphan_skill:
        return False, {
            "reason": "关联表存在孤儿外键",
            "orphan_occupation": orphan_occupation,
            "orphan_skill": orphan_skill,
        }

    return True, counts


def _readiness_payload(force_refresh: bool) -> tuple[bool, dict]:
    now = time.monotonic()
    if not force_refresh and _cache["payload"] is not None and now - _cache["checked_at"] < CACHE_SECONDS:
        return _cache["ready"], _cache["payload"]

    ready, detail = _probe_knowledge_base()
    if ready:
        payload = {
            "status": "ready",
            # 原来写死 "stub"：那是后端还没接真实算法时的标记。现在数据是三张真实
            # 冻结表、推荐走 training.matcher 真实加权，再返回 stub 会让人误判服务
            # 还在用桩数据（答辩现场必被问）。改用 "real"，与验收测试里
            # conftest 的 real/stub 二分口径保持一致。
            "engine": "real",
            "contract_version": "V1.0",
            "data": detail,
        }
    else:
        payload = {"status": "not_ready", **detail}

    _cache["checked_at"] = now
    _cache["payload"] = payload
    _cache["ready"] = ready
    return ready, payload


def reset_cache() -> None:
    """清就绪缓存。测试里换了数据目录必须调用。"""
    _cache["checked_at"] = 0.0
    _cache["payload"] = None
    _cache["ready"] = False


@router.get("/health")
def health_check():
    return {"status": "ok", "message": "CareerOS API is running"}


@router.get("/ready")
def readiness_check(refresh: int = 0):
    ready, payload = _readiness_payload(force_refresh=bool(refresh))
    if not ready:
        return JSONResponse(status_code=503, content=payload)
    return payload
