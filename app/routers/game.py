from __future__ import annotations

from fastapi import APIRouter

from app.models import AnalyzeRequest

router = APIRouter(tags=["game"])


@router.post("/analyze")
async def analyze_game(payload: AnalyzeRequest) -> dict:
    # 占位：后续接入 scraper/evaluator/report
    return {"status": "todo", "game_id": payload.game_id}

