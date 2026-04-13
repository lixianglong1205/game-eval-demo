from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


def get_openai_api_key() -> str | None:
    key = os.getenv("OPENAI_API_KEY")
    return key.strip() if key else None


def get_deepseek_api_key() -> str | None:
    key = os.getenv("DEEPSEEK_API_KEY")
    return key.strip() if key else None


def get_llm_config() -> dict:
    """返回 LLM 客户端配置，优先使用 DeepSeek，否则回退 OpenAI。"""
    deepseek_key = get_deepseek_api_key()
    if deepseek_key:
        return {
            "api_key": deepseek_key,
            "base_url": "https://api.deepseek.com",
            "model": "deepseek-chat",
        }
    openai_key = get_openai_api_key()
    if openai_key:
        return {
            "api_key": openai_key,
            "base_url": "https://api.openai.com/v1",
            "model": "gpt-4o-mini",
        }
    raise RuntimeError("未配置 DEEPSEEK_API_KEY 或 OPENAI_API_KEY")
