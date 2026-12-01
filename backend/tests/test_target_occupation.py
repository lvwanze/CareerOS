"""目标职业置顶（career_goals.target_occupations）的接口级测试。

约定：置顶只调整展示顺序并追加推荐理由，match_score 公式与数值一律不变；
目标职业不在默认 Top-5、甚至被 Jaccard 去重剔除时也要能找回。
"""
from fastapi.testclient import TestClient
from packages.service.main import app

client = TestClient(app)

SKILLS = [
    {"skill_id": "SKILL-ONET-2.A.1.a", "self_level": 3, "evidence_level": "course"},
    {"skill_id": "SKILL-ONET-2.B.3.e", "self_level": 3, "evidence_level": "course"},
    {"skill_id": "SKILL-ONET-2.A.2.a", "self_level": 3, "evidence_level": "course"},
]

# 实测 Jaccard 相似度 0.94 > 去重阈值 0.90 的一对职业
SIMILAR_PAIR = ("OCC-ONET-15-1252.00", "OCC-ONET-15-1299.07")


def _post(profile: dict) -> list[dict]:
    response = client.post("/api/v1/recommendations", json={"profile": profile})
    assert response.status_code == 200
    return response.json()["data"]["recommendations"]


def _base_profile() -> dict:
    return {"user_id": "target-test", "skills": SKILLS}


def test_target_occupation_outside_top5_is_prioritized_first():
    baseline = _post(_base_profile())
    base_ids = {rec["occupation_id"] for rec in baseline}
    candidates = [
        item["occupation_id"]
        for item in client.get("/api/v1/occupations").json()["data"]["items"]
        if item["occupation_id"] not in base_ids
    ]
    assert candidates, "测试前提失效：默认 Top-5 已覆盖全部职业"
    target = candidates[0]

    profile = dict(_base_profile(), career_goals={"target_occupations": [target]})
    prioritized = _post(profile)

    assert len(prioritized) == 5
    assert prioritized[0]["occupation_id"] == target
    assert prioritized[0]["recommendation_reasons"][0].startswith("目标方向")
    baseline_scores = {rec["occupation_id"]: rec["match_score"] for rec in baseline}
    if target in baseline_scores:
        assert prioritized[0]["match_score"] == baseline_scores[target]


def test_target_occupation_inside_top5_moves_to_front_without_duplicates():
    baseline = _post(_base_profile())
    target = baseline[1]["occupation_id"]

    profile = dict(_base_profile(), career_goals={"target_occupations": [target]})
    prioritized = _post(profile)

    assert prioritized[0]["occupation_id"] == target
    ids = [rec["occupation_id"] for rec in prioritized]
    assert ids.count(target) == 1
    assert len(ids) == len(set(ids))


def test_unknown_target_occupation_is_ignored():
    baseline_ids = [rec["occupation_id"] for rec in _post(_base_profile())]
    profile = dict(
        _base_profile(), career_goals={"target_occupations": ["OCC-NOT-EXIST"]}
    )
    assert [rec["occupation_id"] for rec in _post(profile)] == baseline_ids


def test_each_member_of_similar_pair_can_be_target():
    """相似对中任何一个作目标都要置顶：被默认去重剔除的那个走关去重的补算路径。"""
    for target in SIMILAR_PAIR:
        profile = dict(_base_profile(), career_goals={"target_occupations": [target]})
        prioritized = _post(profile)
        assert prioritized[0]["occupation_id"] == target
        assert prioritized[0]["recommendation_reasons"][0].startswith("目标方向")
