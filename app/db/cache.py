from __future__ import annotations

import json
import time
from typing import Any

from app.db.database import get_connection

CACHE_TTL_SECONDS = 24 * 60 * 60  # 24 hours

_KEY_COL_MAP = {
    "search_cache": "query_key",
    "eval_cache": "cache_key",
}


def _key_column(table: str) -> str:
    return _KEY_COL_MAP.get(table, "game_id")


def _is_fresh(fetched_at: float) -> bool:
    return (time.time() - fetched_at) < CACHE_TTL_SECONDS


def get_cached(table: str, key: str) -> Any | None:
    """从指定缓存表中读取未过期的数据，过期或不存在返回 None。"""
    key_col = _key_column(table)
    conn = get_connection()
    try:
        row = conn.execute(
            f"SELECT data, fetched_at FROM {table} WHERE {key_col} = ?",  # noqa: S608
            (key,),
        ).fetchone()
        if row is None:
            return None
        if not _is_fresh(row["fetched_at"]):
            conn.execute(f"DELETE FROM {table} WHERE {key_col} = ?", (key,))  # noqa: S608
            conn.commit()
            return None
        return json.loads(row["data"])
    finally:
        conn.close()


def set_cached(table: str, key: str, data: Any) -> None:
    """写入或更新缓存条目。"""
    key_col = _key_column(table)
    conn = get_connection()
    try:
        conn.execute(
            f"INSERT OR REPLACE INTO {table} ({key_col}, data, fetched_at) VALUES (?, ?, ?)",  # noqa: S608
            (key, json.dumps(data, ensure_ascii=False, default=str), time.time()),
        )
        conn.commit()
    finally:
        conn.close()
