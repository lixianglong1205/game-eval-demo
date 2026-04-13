from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.auth import require_user_id
from app.db.database import get_connection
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


def _save_query_history_best_effort(
    *,
    user_id: int,
    name: str,
    query_type: str,
    query_params: dict[str, Any],
    result_data: dict[str, Any] | None,
) -> None:
    try:
        conn = get_connection()
        try:
            # 对单游戏分析做去重：同一用户同一 game_id 不重复新增历史，只更新最近一条
            existing_id: int | None = None
            if query_type == "single":
                gid = query_params.get("game_id")
                if isinstance(gid, str) and gid:
                    rows = conn.execute(
                        """
                        SELECT id, query_params
                        FROM query_history
                        WHERE user_id = ? AND query_type = 'single'
                        ORDER BY updated_at DESC, created_at DESC
                        LIMIT 50
                        """,
                        (user_id,),
                    ).fetchall()
                    for r in rows:
                        try:
                            qp = json.loads(r["query_params"])
                        except Exception:
                            continue
                        if isinstance(qp, dict) and qp.get("game_id") == gid:
                            existing_id = int(r["id"])
                            break

            if existing_id is not None:
                conn.execute(
                    """
                    UPDATE query_history
                    SET name = ?, query_params = ?, result_data = ?, updated_at = strftime('%s','now')
                    WHERE id = ? AND user_id = ?
                    """,
                    (
                        name,
                        json.dumps(query_params, ensure_ascii=False),
                        json.dumps(result_data, ensure_ascii=False) if result_data is not None else None,
                        existing_id,
                        user_id,
                    ),
                )
                conn.commit()
                return

            conn.execute(
                """
                INSERT INTO query_history (user_id, name, query_type, query_params, result_data)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    name,
                    query_type,
                    json.dumps(query_params, ensure_ascii=False),
                    json.dumps(result_data, ensure_ascii=False) if result_data is not None else None,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        logger.exception("保存查询历史失败（将忽略，不影响本次响应）")


@router.post("/analyze")
async def analyze_game(payload: AnalyzeRequest, request: Request, user_id: int = Depends(require_user_id)) -> dict[str, Any]:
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

    response = report.model_dump(mode="json")
    skip_history = request.headers.get("x-skip-history") == "1"
    if not skip_history:
        _save_query_history_best_effort(
            user_id=user_id,
            name=f"单游戏分析: {resolved_game_id}",
            query_type="single",
            query_params={"game_id": resolved_game_id},
            result_data=response,
        )
    return response


@router.post("/compare")
async def compare_games(payload: CompareRequest, user_id: int = Depends(require_user_id)) -> dict[str, Any]:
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
    response = {
        "compare": compare.model_dump(mode="json"),
        "ranking": get_ranking_data(reports),
        "dimensions": get_dimension_comparison(reports),
        "personas": get_persona_comparison(reports),
    }
    _save_query_history_best_effort(
        user_id=user_id,
        name="对比分析: " + ", ".join(payload.game_ids[:3]) + ("..." if len(payload.game_ids) > 3 else ""),
        query_type="compare",
        query_params={"game_ids": payload.game_ids},
        result_data=response,
    )
    return response


@router.post("/search-analyze")
async def search_and_analyze(payload: SearchAnalyzeRequest, user_id: int = Depends(require_user_id)) -> dict[str, Any]:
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
        response = {"report": reports[0].model_dump(mode="json")}
        _save_query_history_best_effort(
            user_id=user_id,
            name=f"搜索分析(单个): {payload.query}",
            query_type="search",
            query_params={"query": payload.query, "top_n": payload.top_n, "game_ids": [reports[0].game.game_id]},
            result_data=response,
        )
        return response

    compare = build_compare_report(reports)
    response = {
        "search_query": payload.query,
        "compare": compare.model_dump(mode="json"),
        "ranking": get_ranking_data(reports),
        "dimensions": get_dimension_comparison(reports),
        "personas": get_persona_comparison(reports),
    }
    _save_query_history_best_effort(
        user_id=user_id,
        name=f"搜索分析: {payload.query}",
        query_type="search",
        query_params={
            "query": payload.query,
            "top_n": payload.top_n,
            "game_ids": [r.game.game_id for r in reports],
        },
        result_data=response,
    )
    return response


@router.get("/search")
async def search(q: str, n: int = 10, _user_id: int = Depends(require_user_id)) -> list[dict[str, Any]]:
    """搜索游戏列表（不进行评估，仅返回基础信息）。"""
    try:
        return search_games(q, n_hits=n)
    except Exception as e:
        logger.exception("搜索失败: %s", q)
        raise HTTPException(status_code=502, detail=f"搜索失败: {e}") from e
