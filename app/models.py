from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class GameDetail(BaseModel):
    game_id: str = Field(..., description="Google Play package id，例如 com.supercell.clashofclans")
    title: str | None = None
    summary: str | None = None
    description: str | None = None

    developer: str | None = None
    developer_email: str | None = None
    developer_website: str | None = None

    genre: str | None = None
    category: str | None = None
    content_rating: str | None = None

    icon: str | None = None
    url: str | None = None

    score: float | None = Field(default=None, ge=0, le=5)
    ratings: int | None = Field(default=None, ge=0)
    reviews: int | None = Field(default=None, ge=0)
    installs: str | None = None

    updated: datetime | None = None
    raw: dict[str, Any] | None = Field(
        default=None,
        description="保留爬虫原始字段，便于后续扩展，不参与核心逻辑依赖",
    )


class ReviewItem(BaseModel):
    review_id: str | None = None
    user_name: str | None = None
    score: int | None = Field(default=None, ge=1, le=5)
    content: str
    at: datetime | None = None
    thumbs_up_count: int | None = Field(default=None, ge=0)
    reply_content: str | None = None
    replied_at: datetime | None = None


class FunScore(BaseModel):
    fun_score: int = Field(..., ge=1, le=100)
    score_breakdown: dict[
        Literal[
            "store_rating",
            "download_heat",
            "review_sentiment",
            "update_activity",
            "gameplay_depth",
        ],
        int,
    ] = Field(default_factory=dict)
    highlights: list[str] = Field(default_factory=list)
    pain_points: list[str] = Field(default_factory=list)
    verdict: str


class PlayerPersona(BaseModel):
    label: str
    description: str
    age_range: str | None = None
    play_motivation: str | None = None
    estimated_ratio: float | None = Field(default=None, ge=0, le=1)


class GameReport(BaseModel):
    game: GameDetail
    reviews: list[ReviewItem] = Field(default_factory=list)

    fun: FunScore

    primary_audience: str | None = None
    player_personas: list[PlayerPersona] = Field(default_factory=list)
    not_suitable_for: list[str] = Field(default_factory=list)

    generated_at: datetime = Field(default_factory=datetime.utcnow)
    model: str | None = Field(default=None, description="用于生成报告的 LLM 模型标识")


class CompareReport(BaseModel):
    games: list[GameReport] = Field(default_factory=list)
    summary: str | None = None
    generated_at: datetime = Field(default_factory=datetime.utcnow)


class AnalyzeRequest(BaseModel):
    game_id: str = Field(min_length=1, description="Google Play 包名/应用 id")
