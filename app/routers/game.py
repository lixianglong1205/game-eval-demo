from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.models import AnalyzeRequest, CompareReport, GameReport
from app.services.report import (
    build_compare_report,
    build_single_report,
    get_dimension_comparison,
    get_persona_comparison,
    get_ranking_data,
)
from app.services.scraper import fetch_game_detail, fetch_reviews, search_games

logger = logging.getLogger(__name__)
router = APIRouter(tags=["game"])

_DEBUG_LOG_PATH = "/mnt/d/project/new_start-075-乐信圣文/vibe coding/.cursor/debug-790d8c.log"


def _agent_debug_log(*, run_id: str, hypothesis_id: str, location: str, message: str, data: dict[str, Any]) -> None:
    # region agent log
    try:
        payload = {
            "sessionId": "790d8c",
            "runId": run_id,
            "hypothesisId": hypothesis_id,
            "location": location,
            "message": message,
            "data": data,
            "timestamp": int(time.time() * 1000),
        }
        with open(_DEBUG_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        pass
    # endregion


_PACKAGE_ID_RE = re.compile(r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+$")


def _looks_like_package_id(value: str) -> bool:
    return bool(_PACKAGE_ID_RE.fullmatch(value))


def _extract_package_id_from_play_url(value: str) -> str | None:
    lowered = value.lower()
    if "play.google.com" not in lowered and "store/apps/details" not in lowered:
        return None
    m = re.search(r"[?&]id=([^&\s]+)", value)
    return m.group(1) if m else None


class CompareRequest(BaseModel):
    game_ids: list[str] = Field(..., min_length=2, description="至少两个 Google Play 包名")


class SearchAnalyzeRequest(BaseModel):
    query: str = Field(min_length=1, description="搜索关键词")
    top_n: int = Field(default=5, ge=2, le=10, description="分析 Top N 款游戏")


@router.post("/analyze")
async def analyze_game(payload: AnalyzeRequest) -> dict[str, Any]:
    """模式 I: 分析单个游戏，返回完整报告。"""
    _agent_debug_log(
        run_id="pre-fix",
        hypothesis_id="H1",
        location="app/routers/game.py:analyze_game",
        message="analyze_game payload received",
        data={
            "game_id_raw": payload.game_id,
            "game_id_stripped": payload.game_id.strip(),
            "has_whitespace": any(ch.isspace() for ch in payload.game_id),
        },
    )

    raw_input = payload.game_id.strip()
    extracted = _extract_package_id_from_play_url(raw_input)
    resolved_game_id = (extracted or raw_input).strip()

    if not _looks_like_package_id(resolved_game_id):
        _agent_debug_log(
            run_id="post-fix",
            hypothesis_id="H4",
            location="app/routers/game.py:analyze_game",
            message="reject non-package-id input",
            data={"input": raw_input, "extracted_game_id": extracted},
        )
        raise HTTPException(
            status_code=400,
            detail="单游戏分析仅支持输入 Google Play 包名（如 com.king.candycrushsaga）或粘贴包含 id= 的 Google Play 链接",
        )

    try:
        detail = fetch_game_detail(resolved_game_id)
        reviews = fetch_reviews(resolved_game_id)
    except Exception as e:
        _agent_debug_log(
            run_id="pre-fix",
            hypothesis_id="H1",
            location="app/routers/game.py:analyze_game",
            message="data scrape failed",
            data={
                "game_id": resolved_game_id,
                "error_type": type(e).__name__,
                "error": str(e),
            },
        )
        logger.exception("数据采集失败: %s", resolved_game_id)
        raise HTTPException(status_code=502, detail=f"数据采集失败: {e}") from e

    try:
        report = build_single_report(detail, reviews)
    except Exception as e:
        logger.exception("评估失败: %s", resolved_game_id)
        raise HTTPException(status_code=500, detail=f"评估失败: {e}") from e

    return report.model_dump(mode="json")


@router.post("/compare")
async def compare_games(payload: CompareRequest) -> dict[str, Any]:
    """模式 II: 对比多个指定游戏。"""
    reports: list[GameReport] = []
    for gid in payload.game_ids:
        try:
            detail = fetch_game_detail(gid)
            reviews = fetch_reviews(gid)
            report = build_single_report(detail, reviews)
            reports.append(report)
        except Exception:
            logger.exception("处理游戏 %s 时出错，跳过", gid)

    if len(reports) < 2:
        raise HTTPException(status_code=400, detail="成功分析的游戏不足 2 款，无法对比")

    compare = build_compare_report(reports)
    return {
        "compare": compare.model_dump(mode="json"),
        "ranking": get_ranking_data(reports),
        "dimensions": get_dimension_comparison(reports),
        "personas": get_persona_comparison(reports),
    }


@router.post("/search-analyze")
async def search_and_analyze(payload: SearchAnalyzeRequest) -> dict[str, Any]:
    """模式 III: 按关键词搜索 Top N 游戏并对比分析。"""
    try:
        search_results = search_games(payload.query, n_hits=payload.top_n)
    except Exception as e:
        logger.exception("搜索失败: %s", payload.query)
        raise HTTPException(status_code=502, detail=f"搜索失败: {e}") from e

    if not search_results:
        raise HTTPException(status_code=404, detail="未找到相关游戏")

    reports: list[GameReport] = []
    for item in search_results:
        gid = item.get("game_id", "")
        if not gid:
            continue
        try:
            detail = fetch_game_detail(gid)
            reviews = fetch_reviews(gid)
            report = build_single_report(detail, reviews)
            reports.append(report)
        except Exception:
            logger.exception("处理游戏 %s 时出错，跳过", gid)

    if not reports:
        raise HTTPException(status_code=500, detail="所有游戏分析均失败")

    if len(reports) == 1:
        return {"report": reports[0].model_dump(mode="json")}

    compare = build_compare_report(reports)
    return {
        "search_query": payload.query,
        "compare": compare.model_dump(mode="json"),
        "ranking": get_ranking_data(reports),
        "dimensions": get_dimension_comparison(reports),
        "personas": get_persona_comparison(reports),
    }


@router.get("/search")
async def search(q: str, n: int = 10) -> list[dict[str, Any]]:
    """搜索游戏列表（不进行评估，仅返回基础信息）。"""
    try:
        return search_games(q, n_hits=n)
    except Exception as e:
        logger.exception("搜索失败: %s", q)
        raise HTTPException(status_code=502, detail=f"搜索失败: {e}") from e
