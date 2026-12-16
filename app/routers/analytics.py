"""
Роутер аналітики та серійних обчислювальних експериментів (/api/analytics):
  - GET /summary — агрегація GROUP BY за методами інтерполяції у БД;
  - POST /sweep — серійний прогін параметра перетворення для графіків Chart.js.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import AnalyticsSummaryDTO, SweepRequestDTO, SweepResponseDTO
from app.services.analytics import get_analytics_summary, run_parametric_sweep

router = APIRouter(prefix="/api/analytics", tags=["Аналітика (Analytics)"])


@router.get(
    "/summary",
    response_model=AnalyticsSummaryDTO,
    summary="Зведена SQL-аналітика похибок (GROUP BY за методами інтерполяції)",
)
def analytics_summary(db: Session = Depends(get_db)) -> AnalyticsSummaryDTO:
    return get_analytics_summary(db)


@router.post(
    "/sweep",
    response_model=SweepResponseDTO,
    summary="Серійний прогін афінного параметра (shear_x / angle_deg / scale_x) для графіків",
)
def analytics_sweep(
    payload: SweepRequestDTO,
    db: Session = Depends(get_db),
) -> SweepResponseDTO:
    try:
        return run_parametric_sweep(db, payload)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
