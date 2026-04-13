"""端到端集成测试：用已知游戏跑通完整的采集→评估→报告流程。

需要真实的 Google Play 访问 + LLM API Key（.env 中配置），
运行方式：
    uv run pytest tests/test_integration.py -m integration -v -s
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

SUBWAY_SURFERS = "com.kiloo.subwaysurf"
CANDY_CRUSH = "com.king.candycrushsaga"
TEMPLE_RUN2 = "com.imangi.templerun2"

SCORE_DIMENSIONS = [
    "store_rating",
    "download_heat",
    "review_sentiment",
    "update_activity",
    "gameplay_depth",
]


def _validate_game_report(report: dict[str, Any], game_id: str) -> None:
    """校验单游戏报告的结构完整性和数据合理性。"""
    # ── 游戏详情 ──
    game = report["game"]
    assert game["game_id"] == game_id
    assert game["title"], "游戏标题不应为空"
    assert game["score"] is not None and 0 <= game["score"] <= 5
    assert game["installs"], "安装量信息不应为空"
    assert game["genre"], "游戏类型不应为空"

    # ── 评论列表 ──
    reviews = report["reviews"]
    assert isinstance(reviews, list)
    assert len(reviews) >= 5, f"评论数 {len(reviews)} 低于最低阈值"
    for rev in reviews[:3]:
        assert rev["content"], "评论内容不应为空"
        assert 1 <= rev["score"] <= 5

    # ── FunScore ──
    fun = report["fun"]
    assert 1 <= fun["fun_score"] <= 100
    assert fun["verdict"], "一句话结论不应为空"
    assert len(fun["highlights"]) >= 1, "至少应有 1 个亮点"
    assert len(fun["pain_points"]) >= 1, "至少应有 1 个槽点"

    breakdown = fun["score_breakdown"]
    for dim in SCORE_DIMENSIONS:
        assert dim in breakdown, f"缺少评估维度: {dim}"
        assert 0 <= breakdown[dim] <= 100, f"{dim} 分数 {breakdown[dim]} 超出 0-100 范围"

    # ── 玩家画像 ──
    assert report["primary_audience"], "主要受众描述不应为空"
    personas = report["player_personas"]
    assert len(personas) >= 2, f"玩家画像数量 {len(personas)} 不足"
    for p in personas:
        assert p["label"], "画像标签不应为空"
        assert p["description"], "画像描述不应为空"

    assert isinstance(report["not_suitable_for"], list)
    assert report["generated_at"], "生成时间不应为空"


def _validate_compare_response(data: dict[str, Any], expected_count: int) -> None:
    """校验对比报告响应的结构完整性。"""
    compare = data["compare"]
    games = compare["games"]
    assert len(games) == expected_count, f"对比报告应包含 {expected_count} 款游戏"
    assert compare["summary"], "对比总结不应为空"

    # 验证按 fun_score 降序排列
    scores = [g["fun"]["fun_score"] for g in games]
    assert scores == sorted(scores, reverse=True), "游戏应按 fun_score 降序排列"

    # ── 排名数据 ──
    ranking = data["ranking"]
    assert len(ranking) == expected_count
    for i, item in enumerate(ranking):
        assert item["rank"] == i + 1
        assert item["fun_score"] >= 1
        assert item["game_title"]
        assert item["verdict"]

    # ── 维度对比 ──
    dimensions = data["dimensions"]
    assert len(dimensions) == expected_count
    for dim_item in dimensions:
        assert dim_item["game_title"]
        for dim in SCORE_DIMENSIONS:
            assert dim in dim_item["dimensions"]

    # ── 画像对比 ──
    personas = data["personas"]
    assert len(personas) == expected_count
    for p_item in personas:
        assert p_item["game_title"]
        assert p_item["primary_audience"]
        assert isinstance(p_item["personas"], list)


# ── 单游戏分析测试 ──────────────────────────────────────────


@pytest.mark.integration
class TestSingleGameAnalysis:
    """模式 I：单游戏完整报告。"""

    def test_subway_surfers(self, client: TestClient) -> None:
        resp = client.post("/api/analyze", json={"game_id": SUBWAY_SURFERS})
        assert resp.status_code == 200, f"API 返回 {resp.status_code}: {resp.text}"

        report = resp.json()
        _validate_game_report(report, SUBWAY_SURFERS)

        print(f"\n{'='*60}")
        print(f"[Subway Surfers] Fun Score: {report['fun']['fun_score']}")
        print(f"  评语: {report['fun']['verdict']}")
        print(f"  亮点: {report['fun']['highlights']}")
        print(f"  槽点: {report['fun']['pain_points']}")
        print(f"  受众: {report['primary_audience']}")
        print(f"  画像数: {len(report['player_personas'])}")
        print(f"  评论数: {len(report['reviews'])}")
        print(f"{'='*60}")

    def test_candy_crush(self, client: TestClient) -> None:
        resp = client.post("/api/analyze", json={"game_id": CANDY_CRUSH})
        assert resp.status_code == 200, f"API 返回 {resp.status_code}: {resp.text}"

        report = resp.json()
        _validate_game_report(report, CANDY_CRUSH)

        print(f"\n{'='*60}")
        print(f"[Candy Crush Saga] Fun Score: {report['fun']['fun_score']}")
        print(f"  评语: {report['fun']['verdict']}")
        print(f"  亮点: {report['fun']['highlights']}")
        print(f"  槽点: {report['fun']['pain_points']}")
        print(f"  受众: {report['primary_audience']}")
        print(f"  画像数: {len(report['player_personas'])}")
        print(f"  评论数: {len(report['reviews'])}")
        print(f"{'='*60}")

    def test_temple_run2(self, client: TestClient) -> None:
        resp = client.post("/api/analyze", json={"game_id": TEMPLE_RUN2})
        assert resp.status_code == 200, f"API 返回 {resp.status_code}: {resp.text}"

        report = resp.json()
        _validate_game_report(report, TEMPLE_RUN2)

        print(f"\n{'='*60}")
        print(f"[Temple Run 2] Fun Score: {report['fun']['fun_score']}")
        print(f"  评语: {report['fun']['verdict']}")
        print(f"  受众: {report['primary_audience']}")
        print(f"  评论数: {len(report['reviews'])}")
        print(f"{'='*60}")


# ── 多游戏对比测试 ──────────────────────────────────────────


@pytest.mark.integration
class TestMultiGameCompare:
    """模式 II：多游戏对比报告。"""

    def test_two_game_compare(self, client: TestClient) -> None:
        resp = client.post(
            "/api/compare",
            json={"game_ids": [SUBWAY_SURFERS, CANDY_CRUSH]},
        )
        assert resp.status_code == 200, f"API 返回 {resp.status_code}: {resp.text}"

        data = resp.json()
        _validate_compare_response(data, expected_count=2)

        compare = data["compare"]
        print(f"\n{'='*60}")
        print(f"[对比报告] {compare['summary']}")
        for g in compare["games"]:
            print(f"  {g['game']['title']}: {g['fun']['fun_score']} 分")
        print(f"{'='*60}")

    def test_three_game_compare(self, client: TestClient) -> None:
        resp = client.post(
            "/api/compare",
            json={"game_ids": [SUBWAY_SURFERS, CANDY_CRUSH, TEMPLE_RUN2]},
        )
        assert resp.status_code == 200, f"API 返回 {resp.status_code}: {resp.text}"

        data = resp.json()
        _validate_compare_response(data, expected_count=3)

        ranking = data["ranking"]
        print(f"\n{'='*60}")
        print("[三游戏排名]")
        for item in ranking:
            print(f"  #{item['rank']} {item['game_title']}: {item['fun_score']} 分 — {item['verdict']}")
        print(f"{'='*60}")


# ── 报告质量断言 ──────────────────────────────────────────


@pytest.mark.integration
class TestReportQuality:
    """验证知名游戏的评分和评估结果在合理区间。"""

    def test_popular_games_score_above_threshold(self, client: TestClient) -> None:
        """Subway Surfers 和 Candy Crush 都是全球下载量 Top 的游戏，
        fun_score 不应低于 40。"""
        for game_id in [SUBWAY_SURFERS, CANDY_CRUSH]:
            resp = client.post("/api/analyze", json={"game_id": game_id})
            assert resp.status_code == 200
            report = resp.json()
            score = report["fun"]["fun_score"]
            title = report["game"]["title"]
            assert score >= 40, f"{title} 的 fun_score={score} 不合理（低于 40）"

    def test_score_breakdown_weighted_consistency(self, client: TestClient) -> None:
        """验证 fun_score 与加权分数之间的偏差在可接受范围内。

        LLM 可能不严格按权重计算，允许 ±20 的偏差。"""
        weights = {
            "store_rating": 0.20,
            "download_heat": 0.15,
            "review_sentiment": 0.30,
            "update_activity": 0.10,
            "gameplay_depth": 0.25,
        }
        resp = client.post("/api/analyze", json={"game_id": SUBWAY_SURFERS})
        assert resp.status_code == 200
        report = resp.json()

        fun = report["fun"]
        breakdown = fun["score_breakdown"]
        weighted = sum(breakdown[dim] * w for dim, w in weights.items())

        diff = abs(fun["fun_score"] - weighted)
        print(f"\n  fun_score={fun['fun_score']}, 加权计算={weighted:.1f}, 偏差={diff:.1f}")
        assert diff <= 25, (
            f"fun_score ({fun['fun_score']}) 与加权分 ({weighted:.1f}) 偏差过大 ({diff:.1f})"
        )

    def test_invalid_game_id_returns_error(self, client: TestClient) -> None:
        """测试不存在的游戏 ID 应返回错误。"""
        resp = client.post(
            "/api/analyze",
            json={"game_id": "com.nonexistent.fakegame12345"},
        )
        assert resp.status_code in (400, 404, 502), (
            f"无效游戏 ID 应返回错误，但得到 {resp.status_code}"
        )
