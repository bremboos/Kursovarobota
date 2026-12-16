"""
Головна точка входу клієнт-серверного веб-застосунку FastAPI:
«Спотворення зображень при афінних перетвореннях».
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database import BASE_DIR, Base, SessionLocal, engine, get_db
from app.models import Experiment, ImageRecord, InterpolationMethod
from app.routers import analytics, experiments, images
from app.schemas import HealthResponseDTO, InterpolationMethodDTO
from app.services.image_generator import STORAGE_DIR, ensure_storage_dirs
from app.services.seed import seed_database

STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
ensure_storage_dirs()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_storage_dirs()
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_database(db)
    yield


app = FastAPI(
    title="Спотворення зображень при афінних перетвореннях — REST API",
    description=(
        "Клієнт-серверна інформаційна система дослідження геометричних і центральних моментів, "
        "інваріантів подібності Ху та афінних інваріантів Флуссера зі збереженням експериментів "
        "у реляційній базі даних (3НФ)."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def custom_http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": True,
            "status_code": exc.status_code,
            "detail": exc.detail,
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": True,
            "status_code": 422,
            "detail": "Помилка валідації вхідних параметрів запиту.",
            "errors": exc.errors(),
        },
    )


@app.get(
    "/api/health",
    response_model=HealthResponseDTO,
    tags=["Система (System)"],
    summary="Перевірка стану сервера та з'єднання з БД",
)
def health_check(db: Session = Depends(get_db)) -> HealthResponseDTO:
    db.execute(text("SELECT 1"))
    dialect = db.bind.dialect.name if db.bind is not None else "unknown"
    img_cnt = int(db.scalar(select(func.count(ImageRecord.id))) or 0)
    exp_cnt = int(db.scalar(select(func.count(Experiment.id))) or 0)
    return HealthResponseDTO(
        status="ok",
        database="connected",
        dialect=dialect,
        images_count=img_cnt,
        experiments_count=exp_cnt,
    )


@app.get(
    "/api/interpolations",
    response_model=list[InterpolationMethodDTO],
    tags=["Система (System)"],
    summary="Довідник доступних методів інтерполяції з БД",
)
def list_interpolations(db: Session = Depends(get_db)) -> list[InterpolationMethodDTO]:
    rows = db.scalars(select(InterpolationMethod).order_by(InterpolationMethod.id.asc())).all()
    return [InterpolationMethodDTO.model_validate(r) for r in rows]


app.include_router(images.router)
app.include_router(experiments.router)
app.include_router(analytics.router)

app.mount("/storage", StaticFiles(directory=str(STORAGE_DIR)), name="storage")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_spa_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)

