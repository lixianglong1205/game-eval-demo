from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.config import get_llm_config
from app.models import (
    CompareReport,
    FunScore,
    GameDetail,
    GameReport,
    PlayerPersona,
    ReviewItem,
)
from app.services.evaluator import evaluate_fun_score, evaluate_player_profile

logger = logging.getLogger(__name__)

_SCORE_DIMENSIONS = [
    "store_rating",
    "download_heat",
    "review_sentiment",
    "update_activity",
    "gameplay_depth",
]

_DIMENSION_LABELS = {
    "store_rating": "商店评分",
    "download_heat": "下载热度",
    "review_sentiment": "评论情感",
    "update_activity": "运营活跃",
    "gameplay_depth": "玩法深度",
}

_DIMENSION_WEIGHTS = {
    "store_rating": 0.20,
    "download_heat": 0.15,
    "review_sentiment": 0.30,
    "update_activity": 0.10,
    "gameplay_depth": 0.25,
}


def build_single_report(
    detail: GameDetail,
    reviews: list[ReviewItem],
) -> GameReport:
    """模式 I: 生成单个游戏的完整评测报告。

    流程：调用 evaluator 的两步评估，将结果组装为 GameReport。
    """
    logger.info("生成单游戏报告: %s (%s)", detail.title, detail.game_id)

    fun_score = evaluate_fun_score(detail, reviews)

    profile = evaluate_player_profile(detail.game_id, reviews)
    personas = [PlayerPersona(**p) for p in profile.get("player_personas", [])]

    try:
        model_name = get_llm_config()["model"]
    except RuntimeError:
        model_name = None

    return GameReport(
        game=detail,
        reviews=reviews,
        fun=fun_score,
        primary_audience=profile.get("primary_audience"),
        player_personas=personas,
        not_suitable_for=profile.get("not_suitable_for", []),
        generated_at=datetime.now(tz=timezone.utc),
        model=model_name,
    )


def build_compare_report(
    reports: list[GameReport],
) -> CompareReport:
    """模式 II/III: 根据已生成的多个 GameReport 生成对比报告。

    包含：按 fun_score 排名、各维度对比、品类总结。
    """
    if not reports:
        return CompareReport(
            games=[],
            summary="无可对比的游戏数据。",
            generated_at=datetime.now(tz=timezone.utc),
        )

    ranked = sorted(reports, key=lambda r: r.fun.fun_score, reverse=True)

    summary_parts = [
        f"共对比 {len(ranked)} 款游戏，",
        f"综合评分最高: {ranked[0].game.title} ({ranked[0].fun.fun_score}分)",
    ]

    if len(ranked) > 1:
        summary_parts.append(
            f"，最低: {ranked[-1].game.title} ({ranked[-1].fun.fun_score}分)"
        )

    best_per_dim = _find_best_per_dimension(ranked)
    dim_highlights = []
    for dim, label in _DIMENSION_LABELS.items():
        winner = best_per_dim.get(dim)
        if winner:
            dim_highlights.append(f"{label}最佳: {winner}")
    if dim_highlights:
        summary_parts.append("。" + "；".join(dim_highlights))

    summary_parts.append("。")

    return CompareReport(
        games=ranked,
        summary="".join(summary_parts),
        generated_at=datetime.now(tz=timezone.utc),
    )


def build_compare_report_from_data(
    games_data: list[tuple[GameDetail, list[ReviewItem]]],
) -> CompareReport:
    """便捷方法：从原始数据批量生成单游戏报告后汇总为对比报告。"""
    reports = [build_single_report(detail, reviews) for detail, reviews in games_data]
    return build_compare_report(reports)


# ── 辅助函数 ──────────────────────────────────────────────


def _find_best_per_dimension(
    reports: list[GameReport],
) -> dict[str, str | None]:
    """每个评估维度找出得分最高的游戏名称。"""
    best: dict[str, str | None] = {}
    for dim in _SCORE_DIMENSIONS:
        top_report = max(
            reports,
            key=lambda r: r.fun.score_breakdown.get(dim, 0),
        )
        best[dim] = top_report.game.title
    return best


def get_dimension_comparison(
    reports: list[GameReport],
) -> list[dict]:
    """生成维度对比数据，供前端 ECharts 雷达图使用。

    返回格式:
    [
      {
        "game_title": "游戏名",
        "game_id": "包名",
        "dimensions": {"store_rating": 80, ...}
      },
      ...
    ]
    """
    return [
        {
            "game_title": r.game.title,
            "game_id": r.game.game_id,
            "dimensions": {
                dim: r.fun.score_breakdown.get(dim, 0) for dim in _SCORE_DIMENSIONS
            },
        }
        for r in reports
    ]


def get_ranking_data(reports: list[GameReport]) -> list[dict]:
    """生成排名数据，供前端柱状图使用。按 fun_score 降序排列。"""
    ranked = sorted(reports, key=lambda r: r.fun.fun_score, reverse=True)
    return [
        {
            "rank": i + 1,
            "game_title": r.game.title,
            "game_id": r.game.game_id,
            "fun_score": r.fun.fun_score,
            "verdict": r.fun.verdict,
        }
        for i, r in enumerate(ranked)
    ]


def get_persona_comparison(reports: list[GameReport]) -> list[dict]:
    """生成玩家画像对比数据，供前端对比矩阵使用。"""
    return [
        {
            "game_title": r.game.title,
            "game_id": r.game.game_id,
            "primary_audience": r.primary_audience,
            "personas": [p.model_dump(mode="json") for p in r.player_personas],
            "not_suitable_for": r.not_suitable_for,
        }
        for r in reports
    ]
