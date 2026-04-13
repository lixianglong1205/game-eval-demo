from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client() -> Generator[TestClient, None, None]:
    """共享的 FastAPI 测试客户端，整个测试会话复用。"""
    with TestClient(app) as c:
        yield c
