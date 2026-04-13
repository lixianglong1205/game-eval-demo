from __future__ import annotations

import logging
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.auth import get_current_user
from app.db.database import init_db
from app.logging_setup import log_kv, set_request_id, setup_logging
from app.routers.auth import router as auth_router
from app.routers.game import router as game_router
from app.routers.history import router as history_router

APP_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"

setup_logging()
logger = logging.getLogger(__name__)
app = FastAPI(title="移动端休闲游戏评测系统 Demo")

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(game_router, prefix="/api")
app.include_router(auth_router)
app.include_router(history_router, prefix="/api")

init_db()


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
    request_id = request.headers.get("x-request-id") or str(uuid4())
    set_request_id(request_id)

    start = perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed_ms = int((perf_counter() - start) * 1000)
        logger.exception(
            log_kv(
                logger,
                "request_failed",
                method=request.method,
                path=request.url.path,
                elapsed_ms=elapsed_ms,
                client=request.client.host if request.client else None,
            )
        )
        raise
    finally:
        set_request_id(None)

    elapsed_ms = int((perf_counter() - start) * 1000)
    logger.info(
        log_kv(
            logger,
            "request_done",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            elapsed_ms=elapsed_ms,
            client=request.client.host if request.client else None,
        )
    )
    response.headers["x-request-id"] = request_id
    return response


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    user = await get_current_user(request)
    if user is None:
        return RedirectResponse(url="/auth/login", status_code=303)
    return templates.TemplateResponse(request=request, name="index.html", context={"user": user, "current_user": user})


@app.get("/report", response_class=HTMLResponse)
async def report_page(request: Request) -> HTMLResponse:
    user = await get_current_user(request)
    if user is None:
        return RedirectResponse(url="/auth/login", status_code=303)
    return templates.TemplateResponse(request=request, name="report.html", context={"user": user, "current_user": user})


@app.get("/compare", response_class=HTMLResponse)
async def compare_page(request: Request) -> HTMLResponse:
    user = await get_current_user(request)
    if user is None:
        return RedirectResponse(url="/auth/login", status_code=303)
    return templates.TemplateResponse(request=request, name="compare.html", context={"user": user, "current_user": user})
