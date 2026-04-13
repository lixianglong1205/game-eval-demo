from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


def get_openai_api_key() -> str | None:
    key = os.getenv("OPENAI_API_KEY")
    return key.strip() if key else None
