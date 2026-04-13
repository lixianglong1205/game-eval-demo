from __future__ import annotations

import os
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import bcrypt
from fastapi import APIRouter, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.db.database import get_connection

router = APIRouter(prefix="/auth", tags=["auth"])

APP_DIR = Path(__file__).resolve().parents[1]
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))
_COOKIE_NAME = "session_token"
_SESSION_TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", str(7 * 24 * 60 * 60)))
_SECRET_KEY = os.getenv("AUTH_SECRET_KEY", "dev-secret-change-me")
_SERIALIZER = URLSafeTimedSerializer(_SECRET_KEY, salt="game-eval-demo-session")


@dataclass(frozen=True)
class _User:
    id: int
    username: str
    email: str


@contextmanager
def _db():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _now_ts() -> float:
    return float(time.time())


def _hash_password(password: str) -> str:
    pw = password.encode("utf-8")[:72]
    return bcrypt.hashpw(pw, bcrypt.gensalt()).decode("utf-8")


def _verify_password(password: str, password_hash: str) -> bool:
    try:
        pw = password.encode("utf-8")[:72]
        return bcrypt.checkpw(pw, password_hash.encode("utf-8"))
    except Exception:
        return False


def _set_session_cookie(response: RedirectResponse, token: str) -> None:
    signed = _SERIALIZER.dumps({"token": token})
    response.set_cookie(
        key=_COOKIE_NAME,
        value=signed,
        httponly=True,
        samesite="lax",
        max_age=_SESSION_TTL_SECONDS,
        path="/",
    )


def _clear_session_cookie(response: RedirectResponse) -> None:
    response.delete_cookie(key=_COOKIE_NAME, path="/")


def _unsign_session_cookie(value: str) -> str | None:
    try:
        payload = _SERIALIZER.loads(value, max_age=_SESSION_TTL_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    token = payload.get("token") if isinstance(payload, dict) else None
    return token if isinstance(token, str) and token else None


def _create_session(*, user_id: int) -> str:
    token = uuid4().hex
    expires_at = _now_ts() + _SESSION_TTL_SECONDS
    with _db() as conn:
        conn.execute(
            "INSERT INTO sessions(token, user_id, expires_at) VALUES(?, ?, ?)",
            (token, user_id, expires_at),
        )
    return token


def _delete_session(*, token: str) -> None:
    with _db() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def _find_user_by_identifier(identifier: str) -> tuple[_User, str] | None:
    ident = identifier.strip()
    if not ident:
        return None
    with _db() as conn:
        row = conn.execute(
            "SELECT id, username, email, password FROM users WHERE username = ? OR email = ?",
            (ident, ident),
        ).fetchone()
    if not row:
        return None
    user = _User(id=int(row["id"]), username=str(row["username"]), email=str(row["email"]))
    return user, str(row["password"])


def _create_user(*, username: str, email: str, password: str) -> _User:
    u = username.strip()
    e = email.strip().lower()
    if not u:
        raise ValueError("用户名不能为空")
    if not e or "@" not in e:
        raise ValueError("邮箱格式不正确")
    if len(password) < 6:
        raise ValueError("密码至少 6 位")

    password_hash = _hash_password(password)
    try:
        with _db() as conn:
            cur = conn.execute(
                "INSERT INTO users(username, email, password) VALUES(?, ?, ?)",
                (u, e, password_hash),
            )
            user_id = int(cur.lastrowid)
    except sqlite3.IntegrityError as ex:
        msg = str(ex).lower()
        if "users.username" in msg:
            raise ValueError("用户名已存在") from ex
        if "users.email" in msg:
            raise ValueError("邮箱已存在") from ex
        raise ValueError("注册失败：用户名或邮箱已存在") from ex

    return _User(id=user_id, username=u, email=e)


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="login.html", context={})


@router.get("/register", response_class=HTMLResponse)
async def register_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="register.html", context={})


@router.post("/register", response_class=HTMLResponse)
async def register_action(
    request: Request,
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...),
) -> HTMLResponse:
    if password != confirm_password:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={"error": "两次输入的密码不一致", "username": username, "email": email},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    try:
        _create_user(username=username, email=email, password=password)
    except ValueError as e:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={"error": str(e), "username": username, "email": email},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return RedirectResponse(url="/auth/login", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/login", response_class=HTMLResponse)
async def login_action(
    request: Request,
    identifier: str = Form(...),
    password: str = Form(...),
) -> HTMLResponse:
    found = _find_user_by_identifier(identifier)
    if not found:
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "用户名/邮箱或密码错误", "identifier": identifier},
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    user, password_hash = found
    if not _verify_password(password, password_hash):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "用户名/邮箱或密码错误", "identifier": identifier},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    token = _create_session(user_id=user.id)
    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    _set_session_cookie(response, token)
    return response


@router.post("/logout")
async def logout_action(request: Request) -> RedirectResponse:
    cookie_val = request.cookies.get(_COOKIE_NAME)
    if cookie_val:
        token = _unsign_session_cookie(cookie_val)
        if token:
            _delete_session(token=token)

    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    _clear_session_cookie(response)
    return response


@router.get("/me")
async def me(request: Request) -> dict:
    """用于前端快速判断登录态的轻量接口（可选）。"""
    cookie_val = request.cookies.get(_COOKIE_NAME)
    token = _unsign_session_cookie(cookie_val) if cookie_val else None
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
    with _db() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.username, u.email
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ? AND s.expires_at > ?
            """,
            (token, _now_ts()),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
    return {"id": int(row["id"]), "username": str(row["username"]), "email": str(row["email"])}

