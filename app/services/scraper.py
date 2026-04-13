from __future__ import annotations

import json
import logging
import random
import time
from urllib.error import URLError
from datetime import datetime, timezone
from typing import Any

from google_play_scraper import Sort
from google_play_scraper import app as gp_app
from google_play_scraper import reviews as gp_reviews
from google_play_scraper import search as gp_search

from app.db.cache import get_cached, set_cached
from app.models import GameDetail, ReviewItem

logger = logging.getLogger(__name__)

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

_DEFAULT_LANG = "en"
_DEFAULT_COUNTRY = "us"
_MAX_REVIEWS = 300
_MIN_REVIEWS_THRESHOLD = 5


def _anti_scrape_delay() -> None:
    """随机延迟 2-5 秒，降低被反爬风险。"""
    time.sleep(random.uniform(2, 5))  # noqa: S311


def _parse_detail(raw: dict[str, Any]) -> GameDetail:
    updated = raw.get("updated")
    if isinstance(updated, (int, float)):
        updated = datetime.fromtimestamp(updated, tz=timezone.utc)
    elif isinstance(updated, str):
        try:
            updated = datetime.fromisoformat(updated)
        except ValueError:
            updated = None

    return GameDetail(
        game_id=raw.get("appId", ""),
        title=raw.get("title"),
        summary=raw.get("summary"),
        description=raw.get("description"),
        developer=raw.get("developer"),
        developer_email=raw.get("developerEmail"),
        developer_website=raw.get("developerWebsite"),
        genre=raw.get("genre"),
        category=raw.get("genreId"),
        content_rating=raw.get("contentRating"),
        icon=raw.get("icon"),
        url=raw.get("url"),
        score=raw.get("score"),
        ratings=raw.get("ratings"),
        reviews=raw.get("reviews"),
        installs=raw.get("installs"),
        updated=updated,
        raw=raw,
    )


def _parse_review(raw: dict[str, Any]) -> ReviewItem:
    return ReviewItem(
        review_id=raw.get("reviewId"),
        user_name=raw.get("userName"),
        score=raw.get("score"),
        content=raw.get("content", ""),
        at=raw.get("at"),
        thumbs_up_count=raw.get("thumbsUpCount"),
        reply_content=raw.get("replyContent"),
        replied_at=raw.get("repliedAt"),
    )


# ── 公开 API ──────────────────────────────────────────────


def fetch_game_detail(
    game_id: str,
    lang: str = _DEFAULT_LANG,
    country: str = _DEFAULT_COUNTRY,
) -> GameDetail:
    """获取单个游戏的详情，优先使用 24h 缓存。"""
    _agent_debug_log(
        run_id="pre-fix",
        hypothesis_id="H2",
        location="app/services/scraper.py:fetch_game_detail",
        message="fetch_game_detail called",
        data={
            "game_id_raw": game_id,
            "game_id_stripped": game_id.strip(),
            "has_whitespace": any(ch.isspace() for ch in game_id),
            "lang": lang,
            "country": country,
        },
    )
    cache_key = game_id
    cached = get_cached("game_cache", cache_key)
    if cached is not None:
        logger.info("game_cache hit: %s", game_id)
        return GameDetail(**cached)

    _anti_scrape_delay()
    try:
        raw = gp_app(game_id, lang=lang, country=country)
    except Exception as e:
        if isinstance(e, URLError):
            _agent_debug_log(
                run_id="post-fix",
                hypothesis_id="NET1",
                location="app/services/scraper.py:fetch_game_detail",
                message="network error when calling gp_app",
                data={
                    "game_id": game_id,
                    "error_type": type(e).__name__,
                    "reason_type": type(getattr(e, "reason", None)).__name__,
                    "reason": str(getattr(e, "reason", "")),
                    "error": str(e),
                },
            )
            raise RuntimeError(
                "当前环境网络不可达，无法访问 Google Play（可能需要配置代理或放通网络）。"
            ) from e
        _agent_debug_log(
            run_id="pre-fix",
            hypothesis_id="H2",
            location="app/services/scraper.py:fetch_game_detail",
            message="gp_app failed",
            data={
                "game_id": game_id,
                "error_type": type(e).__name__,
                "error": str(e),
            },
        )
        raise
    detail = _parse_detail(raw)

    set_cached("game_cache", cache_key, detail.model_dump(mode="json"))
    logger.info("game_cache set: %s", game_id)
    return detail


def fetch_reviews(
    game_id: str,
    count: int = _MAX_REVIEWS,
    lang: str = _DEFAULT_LANG,
    country: str = _DEFAULT_COUNTRY,
) -> list[ReviewItem]:
    """获取游戏评论，优先使用 24h 缓存。评论不足阈值时记录警告。"""
    cached = get_cached("reviews_cache", game_id)
    if cached is not None:
        logger.info("reviews_cache hit: %s", game_id)
        return [ReviewItem(**r) for r in cached]

    _anti_scrape_delay()
    try:
        raw_reviews, _continuation = gp_reviews(
            game_id,
            lang=lang,
            country=country,
            sort=Sort.NEWEST,
            count=min(count, 500),
        )
    except Exception as e:
        if isinstance(e, URLError):
            _agent_debug_log(
                run_id="post-fix",
                hypothesis_id="NET1",
                location="app/services/scraper.py:fetch_reviews",
                message="network error when calling gp_reviews",
                data={
                    "game_id": game_id,
                    "error_type": type(e).__name__,
                    "reason_type": type(getattr(e, "reason", None)).__name__,
                    "reason": str(getattr(e, "reason", "")),
                    "error": str(e),
                },
            )
            raise RuntimeError(
                "当前环境网络不可达，无法访问 Google Play（可能需要配置代理或放通网络）。"
            ) from e
        raise

    items = [_parse_review(r) for r in raw_reviews]

    if len(items) < _MIN_REVIEWS_THRESHOLD:
        logger.warning(
            "游戏 %s 仅获取到 %d 条评论，低于阈值 %d，LLM 分析质量可能下降",
            game_id, len(items), _MIN_REVIEWS_THRESHOLD,
        )

    set_cached(
        "reviews_cache",
        game_id,
        [r.model_dump(mode="json") for r in items],
    )
    logger.info("reviews_cache set: %s (%d reviews)", game_id, len(items))
    return items


def search_games(
    query: str,
    n_hits: int = 10,
    lang: str = _DEFAULT_LANG,
    country: str = _DEFAULT_COUNTRY,
) -> list[dict[str, Any]]:
    """按关键词搜索游戏列表，返回简要信息，优先使用 24h 缓存。"""
    cache_key = f"{query}|{n_hits}|{lang}|{country}"
    cached = get_cached("search_cache", cache_key)
    if cached is not None:
        logger.info("search_cache hit: %s", cache_key)
        return cached

    _anti_scrape_delay()
    try:
        results = gp_search(query, lang=lang, country=country, n_hits=n_hits)
    except Exception as e:
        if isinstance(e, URLError):
            _agent_debug_log(
                run_id="post-fix",
                hypothesis_id="NET1",
                location="app/services/scraper.py:search_games",
                message="network error when calling gp_search",
                data={
                    "query": query,
                    "n_hits": n_hits,
                    "error_type": type(e).__name__,
                    "reason_type": type(getattr(e, "reason", None)).__name__,
                    "reason": str(getattr(e, "reason", "")),
                    "error": str(e),
                },
            )
            raise RuntimeError(
                "当前环境网络不可达，无法访问 Google Play（可能需要配置代理或放通网络）。"
            ) from e
        raise

    entries = [
        {
            "game_id": r.get("appId", ""),
            "title": r.get("title"),
            "score": r.get("score"),
            "icon": r.get("icon"),
            "installs": r.get("installs"),
            "genre": r.get("genre"),
        }
        for r in results
    ]

    set_cached("search_cache", cache_key, entries)
    logger.info("search_cache set: %s (%d results)", cache_key, len(entries))
    return entries


def fetch_game_data(
    game_id: str,
    lang: str = _DEFAULT_LANG,
    country: str = _DEFAULT_COUNTRY,
) -> dict[str, Any]:
    """便捷方法：同时获取详情 + 评论，返回字典。"""
    detail = fetch_game_detail(game_id, lang=lang, country=country)
    reviews = fetch_reviews(game_id, lang=lang, country=country)
    return {
        "detail": detail.model_dump(mode="json"),
        "reviews": [r.model_dump(mode="json") for r in reviews],
    }
