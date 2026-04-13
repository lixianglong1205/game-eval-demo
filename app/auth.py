from __future__ import annotations

import os
import secrets
import time
from dataclasses import dataclass
from typing import Any

import bcrypt
from fastapi import HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.db.database import get_connection

SESSION_COOKIE_NAME = "session_token"
SESSION_TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", str(7 * 24 * 60 * 60)))
_SESSION_SALT = "game-eval-demo-session"


@dataclass(frozen=True, slots=True)
class AuthUser:
    id: int
    username: str
    email: str


def _get_auth_secret_key() -> str:
    # Demo 项目允许默认值，生产环境务必通过环境变量覆盖
    key = os.getenv("AUTH_SECRET_KEY", "dev-secret-change-me").strip()
    if not key:
        raise RuntimeError("AUTH_SECRET_KEY 不能为空")
    return key


def _get_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key=_get_auth_secret_key(), salt=_SESSION_SALT)


def _prepare_password(password: str) -> bytes:
    """Strip, validate, and truncate to bcrypt's 72-byte limit."""
    password = password.strip()
    if not password:
        raise ValueError("密码不能为空")
    return password.encode("utf-8")[:72]


def hash_password(password: str) -> str:
    pw = _prepare_password(password)
    return bcrypt.hashpw(pw, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    try:
        pw = password.strip().encode("utf-8")[:72]
        return bcrypt.checkpw(pw, password_hash.encode("utf-8"))
    except Exception:
        return False


def _issue_session_token() -> str:
    return secrets.token_urlsafe(32)


def sign_session_token(token: str) -> str:
    return _get_serializer().dumps({"token": token})


def unsign_session_token(signed_token: str) -> str | None:
    try:
        payload = _get_serializer().loads(signed_token, max_age=SESSION_TTL_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    token = payload.get("token") if isinstance(payload, dict) else None
    return token if isinstance(token, str) and token else None


def create_session(*, user_id: int, ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
    token = _issue_session_token()
    now = time.time()
    expires_at = now + max(60, int(ttl_seconds))

    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires_at),
        )
        conn.commit()
    finally:
        conn.close()

    return token


def delete_session(*, token: str) -> None:
    conn = get_connection()
    try:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
    finally:
        conn.close()


def _row_to_user(row: Any) -> AuthUser:
    return AuthUser(id=int(row["id"]), username=str(row["username"]), email=str(row["email"]))


async def get_current_user(request: Request) -> AuthUser | None:
    """
    读取 cookie -> 验签 -> 查 sessions/users，返回当前用户。

    - 未登录/无效 token：返回 None（页面路由可自行重定向）
    - 已登录：返回 AuthUser
    """
    signed = request.cookies.get(SESSION_COOKIE_NAME)
    if not signed:
        return None

    token = unsign_session_token(signed)
    if not token:
        return None

    now = time.time()
    conn = get_connection()
    try:
        session_row = conn.execute(
            "SELECT token, user_id, expires_at FROM sessions WHERE token = ?",
            (token,),
        ).fetchone()
        if not session_row:
            return None
        if float(session_row["expires_at"]) <= now:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()
            return None

        user_row = conn.execute(
            "SELECT id, username, email FROM users WHERE id = ?",
            (int(session_row["user_id"]),),
        ).fetchone()
        return _row_to_user(user_row) if user_row else None
    finally:
        conn.close()


def require_current_user(user: AuthUser | None) -> AuthUser:
    if user is None:
        raise HTTPException(status_code=401, detail="未登录")
    return user


async def require_user_id(request: Request) -> int:
    user = await get_current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="未登录")
    return user.id

