from __future__ import annotations

import json
import sqlite3
import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.db.database import get_connection
from app.auth import require_user_id

router = APIRouter(tags=["history"])


def _now_ts() -> float:
    return time.time()


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _json_loads_or_none(value: str | None) -> Any | None:
    if value is None:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


class FolderOut(BaseModel):
    id: int
    user_id: int
    name: str
    pinned: bool
    sort_order: int
    created_at: float


class FolderCreateIn(BaseModel):
    name: str = Field(default="未命名文件夹", min_length=1, max_length=100)


class FolderUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    pinned: bool | None = None
    sort_order: int | None = None


QueryType = Literal["single", "compare", "search"]


class HistoryItemOut(BaseModel):
    id: int
    user_id: int
    folder_id: int | None
    name: str
    query_type: QueryType
    query_params: dict[str, Any]
    result_data: Any | None = None
    pinned: bool
    sort_order: int
    created_at: float
    updated_at: float


class HistoryCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    query_type: QueryType
    query_params: dict[str, Any]
    result_data: Any | None = None
    folder_id: int | None = None
    pinned: bool = False
    sort_order: int = 0


class HistoryUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    folder_id: int | None = None
    pinned: bool | None = None
    sort_order: int | None = None
    query_params: dict[str, Any] | None = None
    result_data: Any | None = None


def _folder_row_to_out(row: Any) -> FolderOut:
    return FolderOut(
        id=int(row["id"]),
        user_id=int(row["user_id"]),
        name=str(row["name"]),
        pinned=bool(row["pinned"]),
        sort_order=int(row["sort_order"]),
        created_at=float(row["created_at"]),
    )


def _history_row_to_out(row: Any) -> HistoryItemOut:
    query_params_raw = row["query_params"]
    result_data_raw = row["result_data"]

    query_params = _json_loads_or_none(query_params_raw)
    if not isinstance(query_params, dict):
        query_params = {"raw": query_params_raw}

    return HistoryItemOut(
        id=int(row["id"]),
        user_id=int(row["user_id"]),
        folder_id=int(row["folder_id"]) if row["folder_id"] is not None else None,
        name=str(row["name"]),
        query_type=row["query_type"],
        query_params=query_params,
        result_data=_json_loads_or_none(result_data_raw),
        pinned=bool(row["pinned"]),
        sort_order=int(row["sort_order"]),
        created_at=float(row["created_at"]),
        updated_at=float(row["updated_at"]),
    )


@router.get("/history")
async def get_history(user_id: int = Depends(require_user_id)) -> dict[str, Any]:
    conn = get_connection()
    try:
        folder_rows = conn.execute(
            """
            SELECT id, user_id, name, pinned, sort_order, created_at
            FROM folders
            WHERE user_id = ?
            ORDER BY pinned DESC, sort_order DESC, created_at DESC
            """,
            (user_id,),
        ).fetchall()

        history_rows = conn.execute(
            """
            SELECT
                id, user_id, folder_id, name, query_type, query_params, result_data,
                pinned, sort_order, created_at, updated_at
            FROM query_history
            WHERE user_id = ?
            ORDER BY pinned DESC, sort_order DESC, updated_at DESC, created_at DESC
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    folders = [_folder_row_to_out(r).model_dump(mode="json") for r in folder_rows]
    items = [_history_row_to_out(r).model_dump(mode="json") for r in history_rows]

    pinned_items = [it for it in items if it["pinned"]]
    unpinned_items = [it for it in items if not it["pinned"]]

    items_by_folder: dict[int, list[dict[str, Any]]] = {}
    ungrouped: list[dict[str, Any]] = []
    for it in unpinned_items:
        fid = it["folder_id"]
        if fid is None:
            ungrouped.append(it)
        else:
            items_by_folder.setdefault(int(fid), []).append(it)

    folders_with_items: list[dict[str, Any]] = []
    for f in folders:
        fid = int(f["id"])
        folders_with_items.append({**f, "items": items_by_folder.get(fid, [])})

    return {
        "pinned": pinned_items,
        "folders": folders_with_items,
        "ungrouped": ungrouped,
    }


@router.get("/history/{history_id}")
async def get_history_item(history_id: int, user_id: int = Depends(require_user_id)) -> HistoryItemOut:
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT
                id, user_id, folder_id, name, query_type, query_params, result_data,
                pinned, sort_order, created_at, updated_at
            FROM query_history
            WHERE id = ? AND user_id = ?
            """,
            (history_id, user_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="历史记录不存在")
        return _history_row_to_out(row)
    finally:
        conn.close()


@router.post("/history", status_code=201)
async def create_history(
    payload: HistoryCreateIn,
    user_id: int = Depends(require_user_id),
) -> HistoryItemOut:
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO query_history (
                user_id, folder_id, name, query_type, query_params, result_data,
                pinned, sort_order, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, strftime('%s','now'))
            """,
            (
                user_id,
                payload.folder_id,
                payload.name,
                payload.query_type,
                _json_dumps(payload.query_params),
                _json_dumps(payload.result_data) if payload.result_data is not None else None,
                1 if payload.pinned else 0,
                payload.sort_order,
            ),
        )
        history_id = int(cur.lastrowid)

        row = conn.execute(
            """
            SELECT
                id, user_id, folder_id, name, query_type, query_params, result_data,
                pinned, sort_order, created_at, updated_at
            FROM query_history
            WHERE id = ? AND user_id = ?
            """,
            (history_id, user_id),
        ).fetchone()
        conn.commit()
        if not row:
            raise HTTPException(status_code=500, detail="创建历史记录失败")
        return _history_row_to_out(row)
    except sqlite3.IntegrityError as e:  # type: ignore[name-defined]
        conn.rollback()
        raise HTTPException(status_code=400, detail=f"参数不合法: {e}") from e
    finally:
        conn.close()


@router.patch("/history/{history_id}")
async def update_history(
    history_id: int,
    payload: HistoryUpdateIn,
    user_id: int = Depends(require_user_id),
) -> HistoryItemOut:
    fields: list[str] = []
    params: list[Any] = []

    if payload.name is not None:
        fields.append("name = ?")
        params.append(payload.name)
    if "folder_id" in payload.model_fields_set:
        fields.append("folder_id = ?")
        params.append(payload.folder_id)
    if payload.pinned is not None:
        fields.append("pinned = ?")
        params.append(1 if payload.pinned else 0)
    if payload.sort_order is not None:
        fields.append("sort_order = ?")
        params.append(payload.sort_order)
    if payload.query_params is not None:
        fields.append("query_params = ?")
        params.append(_json_dumps(payload.query_params))
    if "result_data" in payload.model_fields_set:
        fields.append("result_data = ?")
        params.append(_json_dumps(payload.result_data) if payload.result_data is not None else None)

    if not fields:
        raise HTTPException(status_code=400, detail="没有可更新的字段")

    conn = get_connection()
    try:
        exists = conn.execute(
            "SELECT 1 FROM query_history WHERE id = ? AND user_id = ?",
            (history_id, user_id),
        ).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="历史记录不存在")

        sql = f"""
        UPDATE query_history
        SET {", ".join(fields)}, updated_at = strftime('%s','now')
        WHERE id = ? AND user_id = ?
        """
        conn.execute(sql, (*params, history_id, user_id))

        row = conn.execute(
            """
            SELECT
                id, user_id, folder_id, name, query_type, query_params, result_data,
                pinned, sort_order, created_at, updated_at
            FROM query_history
            WHERE id = ? AND user_id = ?
            """,
            (history_id, user_id),
        ).fetchone()
        conn.commit()
        if not row:
            raise HTTPException(status_code=404, detail="历史记录不存在")
        return _history_row_to_out(row)
    finally:
        conn.close()


@router.delete("/history/{history_id}", status_code=204)
async def delete_history(history_id: int, user_id: int = Depends(require_user_id)) -> None:
    conn = get_connection()
    try:
        cur = conn.execute(
            "DELETE FROM query_history WHERE id = ? AND user_id = ?",
            (history_id, user_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="历史记录不存在")
    finally:
        conn.close()


@router.post("/folders", status_code=201)
async def create_folder(payload: FolderCreateIn, user_id: int = Depends(require_user_id)) -> FolderOut:
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO folders (user_id, name)
            VALUES (?, ?)
            """,
            (user_id, payload.name),
        )
        folder_id = int(cur.lastrowid)
        row = conn.execute(
            """
            SELECT id, user_id, name, pinned, sort_order, created_at
            FROM folders
            WHERE id = ? AND user_id = ?
            """,
            (folder_id, user_id),
        ).fetchone()
        conn.commit()
        if not row:
            raise HTTPException(status_code=500, detail="创建文件夹失败")
        return _folder_row_to_out(row)
    finally:
        conn.close()


@router.patch("/folders/{folder_id}")
async def update_folder(
    folder_id: int,
    payload: FolderUpdateIn,
    user_id: int = Depends(require_user_id),
) -> FolderOut:
    fields: list[str] = []
    params: list[Any] = []

    if payload.name is not None:
        fields.append("name = ?")
        params.append(payload.name)
    if payload.pinned is not None:
        fields.append("pinned = ?")
        params.append(1 if payload.pinned else 0)
    if payload.sort_order is not None:
        fields.append("sort_order = ?")
        params.append(payload.sort_order)

    if not fields:
        raise HTTPException(status_code=400, detail="没有可更新的字段")

    conn = get_connection()
    try:
        cur = conn.execute(
            f"""
            UPDATE folders
            SET {", ".join(fields)}
            WHERE id = ? AND user_id = ?
            """,
            (*params, folder_id, user_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="文件夹不存在")

        row = conn.execute(
            """
            SELECT id, user_id, name, pinned, sort_order, created_at
            FROM folders
            WHERE id = ? AND user_id = ?
            """,
            (folder_id, user_id),
        ).fetchone()
        conn.commit()
        if not row:
            raise HTTPException(status_code=404, detail="文件夹不存在")
        return _folder_row_to_out(row)
    finally:
        conn.close()


@router.delete("/folders/{folder_id}", status_code=204)
async def delete_folder(folder_id: int, user_id: int = Depends(require_user_id)) -> None:
    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE query_history
            SET folder_id = NULL, updated_at = strftime('%s','now')
            WHERE user_id = ? AND folder_id = ?
            """,
            (user_id, folder_id),
        )
        cur = conn.execute(
            "DELETE FROM folders WHERE id = ? AND user_id = ?",
            (folder_id, user_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="文件夹不存在")
    finally:
        conn.close()

