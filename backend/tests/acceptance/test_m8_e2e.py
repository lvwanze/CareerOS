# -*- coding: utf-8 -*-
"""M8 质量门：小表 fixture 的端到端链路用例（骨架）。

验证三件事：
  1. e2e 用 tmp_path 拷贝 fixture 到临时目录再跑，结束自动清理，不回写只读源；
  2. 通过 ``KNOWLEDGE_DATA_DIR`` 切换数据目录后，接口确实读小表而非冻结真实数据
     （返回恰好 3 个职业，而不是冻结表的 28 个）；
  3. golden：分数降序、职业 ID 不重复、完整期望列表，而不是只查长度。

启用条件
--------
薛宏博的读取入口（``resolve_data_dir()`` + ``KNOWLEDGE_DATA_DIR``，
service 与 training 一次 setenv 两侧同时生效、缓存按目录分键）已于 8cbec18 落地，
本用例默认启用。仅在需要临时关闭时设 ``M8_E2E_READY=0``：

    M8_E2E_READY=0 pytest tests/acceptance/test_m8_e2e.py -q   # 临时跳过

画像基于 ``factories.base_profile()``，但**去掉 career_goals**：
新接口有「目标职业置顶」逻辑（``_prioritize_target_occupations``），
base_profile 默认带 target_occupations=OCC-ONET-15-2051.00（DS），
会把 DS 提到首位使顺序变 [0.904, 1.0, 1.0] 而非降序。
去掉目标后走纯分数排序，golden 与 fixture README 一致。

与薛宏博 golden 模板（``test_knowledge_data_dir_override.py``）的差异：
他那套小表三个职业技能集合全相同（Jaccard=1.0），需 diversity_theta=1.0
才能留全 3 条；本 fixture 故意用 7 条关联让三个职业技能集合互不相同，
默认 diversity_theta=0.90 即可返回全部 3 条，无需关去重。
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from factories import base_profile, payload

BACKEND = Path(__file__).resolve().parents[2]
FIXTURE = BACKEND / "tests" / "fixtures" / "m8_small"
TABLES = ("occupations.csv", "skills.csv", "occupation_skills.csv")

pytestmark = pytest.mark.skipif(
    os.environ.get("M8_E2E_READY") == "0",
    reason="M8_E2E_READY=0 临时关闭（读取入口已落地，默认启用）",
)

# golden：经 inference.generate_recommendations 实跑确认
# 同分按 occupation_id 升序，DS 因 Mathematics 未达标得 0.904
GOLDEN = [
    ("OCC-ONET-13-1082.00", 1.0),
    ("OCC-ONET-15-1252.00", 1.0),
    ("OCC-ONET-15-2051.00", 0.904),
]


def golden_profile():
    """去掉目标职业置顶，走纯分数排序，才能用降序 golden 断言。"""
    profile = base_profile()
    profile.pop("career_goals", None)
    return profile


@pytest.fixture
def small_data_dir(tmp_path: Path, monkeypatch) -> Path:
    """把只读 fixture 拷到 tmp，设 KNOWLEDGE_DATA_DIR 指向它，结束自动清理。"""
    target = tmp_path / "m8_small"
    target.mkdir()
    for name in TABLES:
        shutil.copy2(FIXTURE / name, target / name)
    monkeypatch.setenv("KNOWLEDGE_DATA_DIR", str(target))
    # 数据入口有模块级缓存的话，这里由薛宏博的 load_knowledge 负责失效；
    # 用例不直接改生产模块内部变量，避免把实现细节绑死在测试里。
    return target


@pytest.mark.e2e
def test_e2e_reads_small_data_and_golden(client, recommend_path, small_data_dir: Path) -> None:
    """接口读小表：返回 3 个职业、golden 完整列表、分数降序、ID 不重复。"""
    response = client.post(recommend_path, json=payload(golden_profile()))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["code"] == 200

    recs = body["data"]["recommendations"]
    # Top-5 断言按 min(5, 职业数)：小表只有 3 个职业，不是写死 5
    assert len(recs) == min(5, 3)

    ids = [r["occupation_id"] for r in recs]
    scores = [float(r["match_score"]) for r in recs]
    assert len(ids) == len(set(ids)), "职业 ID 不应重复"
    assert scores == sorted(scores, reverse=True), "match_score 应降序"

    expected_ids = [occ_id for occ_id, _ in GOLDEN]
    expected_scores = [score for _, score in GOLDEN]
    assert ids == expected_ids, f"golden 顺序不符：实际 {ids}，期望 {expected_ids}"
    assert scores == pytest.approx(expected_scores, abs=0.001)

    # 关键隔离证据：小表只有 3 个职业，读到 28 个说明没切到 KNOWLEDGE_DATA_DIR
    assert len(recs) < 28


@pytest.mark.e2e
def test_fixture_not_written_back(client, recommend_path, small_data_dir: Path) -> None:
    """跑完一轮请求后，只读 fixture 三表内容不变。"""
    before = {name: (FIXTURE / name).read_bytes() for name in TABLES}
    client.post(recommend_path, json=payload(golden_profile()))
    after = {name: (FIXTURE / name).read_bytes() for name in TABLES}
    assert before == after, "e2e 不得回写只读 fixture"
