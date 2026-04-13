from __future__ import annotations

import contextvars
import logging
import os
import sys
from logging.config import dictConfig
from typing import Any

_request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id",
    default=None,
)


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        record.request_id = _request_id_var.get() or "-"
        return True


def set_request_id(request_id: str | None) -> None:
    _request_id_var.set(request_id)


def setup_logging() -> None:
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    fmt = (
        "%(asctime)s %(levelname)s %(name)s "
        "request_id=%(request_id)s %(message)s"
    )

    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "filters": {"request_id": {"()": RequestIdFilter}},
            "formatters": {"default": {"format": fmt}},
            "handlers": {
                "stdout": {
                    "class": "logging.StreamHandler",
                    "level": level,
                    "formatter": "default",
                    "filters": ["request_id"],
                    "stream": sys.stdout,
                }
            },
            "root": {"level": level, "handlers": ["stdout"]},
            "loggers": {
                # 降噪：uvicorn/fastapi 默认会打印大量调试细节
                "uvicorn.error": {"level": level},
                "uvicorn.access": {"level": level},
            },
        }
    )


def log_kv(logger: logging.Logger, message: str, **fields: Any) -> str:
    if not fields:
        return message
    suffix = " ".join(f"{k}={v!s}" for k, v in fields.items())
    return f"{message} {suffix}"

