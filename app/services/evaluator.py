from __future__ import annotations

import json
import logging
from typing import Any

from openai import OpenAI

from app.config import get_llm_config
from app.db.cache import get_cached, set_cached
from app.models import FunScore, GameDetail, PlayerPersona, ReviewItem

logger = logging.getLogger(__name__)

# ── Prompt 模板 ──────────────────────────────────────────────

_FUN_SCORE_SYSTEM = """\
你是一位资深的移动端游戏分析师。根据提供的 Google Play 应用详情和用户评论，
对这款游戏进行"好不好玩"的综合评估。

评估维度与权重：
- store_rating (商店评分，权重20%): 基于商店评分 0-5 换算为 0-100
- download_heat (下载热度，权重15%): 根据安装量级判断热度
- review_sentiment (评论情感，权重30%): 综合分析评论正负面情绪
- update_activity (运营活跃度，权重10%): 根据最近更新时间判断
- gameplay_depth (玩法深度，权重25%): 根据描述和评论推断玩法丰富度

你必须严格返回以下 JSON 格式（不要加 markdown 代码块标记）：
{
  "fun_score": <1-100整数，综合评分>,
  "score_breakdown": {
    "store_rating": <0-100整数>,
    "download_heat": <0-100整数>,
    "review_sentiment": <0-100整数>,
    "update_activity": <0-100整数>,
    "gameplay_depth": <0-100整数>
  },
  "highlights": ["亮点1", "亮点2", ...],
  "pain_points": ["槽点1", "槽点2", ...],
  "verdict": "一句话结论"
}\
"""

_PLAYER_PROFILE_SYSTEM = """\
你是一位移动游戏用户研究专家。根据提供的用户评论集合，
分析这款游戏的目标玩家画像。

你必须严格返回以下 JSON 格式（不要加 markdown 代码块标记）：
{
  "primary_audience": "主要目标用户群的一句话描述",
  "player_personas": [
    {
      "label": "画像标签，例如'通勤碎片玩家'",
      "description": "画像描述",
      "age_range": "年龄范围，例如'18-25'",
      "play_motivation": "游玩动机",
      "estimated_ratio": <0-1浮点数，估计占比>
    }
  ],
  "not_suitable_for": ["不适合人群1", "不适合人群2"]
}\
"""

_MAX_REVIEW_CHARS = 8000
_MAX_REVIEW_COUNT = 80


def _get_client() -> tuple[OpenAI, str]:
    cfg = get_llm_config()
    client = OpenAI(api_key=cfg["api_key"], base_url=cfg["base_url"])
    return client, cfg["model"]


def _build_game_context(detail: GameDetail, reviews: list[ReviewItem]) -> str:
    """将游戏详情和评论拼接为 LLM 输入文本。"""
    parts = [
        f"游戏名称: {detail.title}",
        f"包名: {detail.game_id}",
        f"分类: {detail.genre}",
        f"内容分级: {detail.content_rating}",
        f"商店评分: {detail.score}/5 ({detail.ratings} 个评分)",
        f"安装量: {detail.installs}",
        f"最近更新: {detail.updated}",
        f"开发者: {detail.developer}",
        "",
        f"简介: {detail.summary or '无'}",
        "",
        "--- 用户评论摘要 ---",
    ]

    sampled = reviews[:_MAX_REVIEW_COUNT]
    total_chars = 0
    for r in sampled:
        line = f"[{r.score}星] {r.content}"
        if total_chars + len(line) > _MAX_REVIEW_CHARS:
            break
        parts.append(line)
        total_chars += len(line)

    parts.append(f"\n(共 {len(reviews)} 条评论，已展示 {min(len(sampled), len(parts) - 11)} 条)")
    return "\n".join(parts)


def _build_reviews_text(reviews: list[ReviewItem]) -> str:
    """将评论拼接为 LLM 输入文本。"""
    sampled = reviews[:_MAX_REVIEW_COUNT]
    parts: list[str] = []
    total_chars = 0
    for r in sampled:
        line = f"[{r.score}星] {r.content}"
        if total_chars + len(line) > _MAX_REVIEW_CHARS:
            break
        parts.append(line)
        total_chars += len(line)
    parts.append(f"\n(共 {len(reviews)} 条评论)")
    return "\n".join(parts)


def _strip_markdown_fences(text: str) -> str:
    """移除 LLM 响应中可能包裹的 markdown 代码块标记。"""
    stripped = text.strip()
    if stripped.startswith("```"):
        first_newline = stripped.find("\n")
        if first_newline != -1:
            stripped = stripped[first_newline + 1:]
    if stripped.endswith("```"):
        stripped = stripped[: -3]
    return stripped.strip()


def _call_llm(system_prompt: str, user_content: str) -> dict[str, Any]:
    """调用 LLM 并解析 JSON 响应。"""
    client, model = _get_client()
    logger.info("调用 LLM (%s)，输入长度: %d 字符", model, len(user_content))

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            temperature=0.3,
            max_tokens=2000,
        )
    except Exception:
        logger.exception("LLM API 调用失败")
        raise

    raw_text = response.choices[0].message.content or ""
    logger.debug("LLM 原始响应: %s", raw_text[:500])

    cleaned = _strip_markdown_fences(raw_text)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        logger.error("LLM 返回的 JSON 解析失败，原始文本: %s", raw_text[:1000])
        raise ValueError(f"LLM 返回了无法解析的 JSON: {raw_text[:200]}") from None


# ── 公开 API ──────────────────────────────────────────────


def evaluate_fun_score(
    detail: GameDetail,
    reviews: list[ReviewItem],
) -> FunScore:
    """Step 1: 评估游戏'好不好玩'，返回结构化的 FunScore。"""
    cache_key = f"fun:{detail.game_id}"
    cached = get_cached("eval_cache", cache_key)
    if cached is not None:
        logger.info("eval_cache hit (fun): %s", detail.game_id)
        return FunScore(**cached)

    context = _build_game_context(detail, reviews)
    result = _call_llm(_FUN_SCORE_SYSTEM, context)
    fun = FunScore(**result)

    set_cached("eval_cache", cache_key, fun.model_dump(mode="json"))
    logger.info("eval_cache set (fun): %s -> score=%d", detail.game_id, fun.fun_score)
    return fun


def evaluate_player_profile(
    game_id: str,
    reviews: list[ReviewItem],
) -> dict[str, Any]:
    """Step 2: 分析'对谁好玩'，返回玩家画像数据。

    返回 dict 包含:
      - primary_audience: str
      - player_personas: list[PlayerPersona]
      - not_suitable_for: list[str]
    """
    cache_key = f"profile:{game_id}"
    cached = get_cached("eval_cache", cache_key)
    if cached is not None:
        logger.info("eval_cache hit (profile): %s", game_id)
        return cached

    reviews_text = _build_reviews_text(reviews)
    result = _call_llm(_PLAYER_PROFILE_SYSTEM, reviews_text)

    personas_raw = result.get("player_personas", [])
    personas = [PlayerPersona(**p) for p in personas_raw]

    output = {
        "primary_audience": result.get("primary_audience", ""),
        "player_personas": [p.model_dump(mode="json") for p in personas],
        "not_suitable_for": result.get("not_suitable_for", []),
    }

    set_cached("eval_cache", cache_key, output)
    logger.info("eval_cache set (profile): %s", game_id)
    return output
