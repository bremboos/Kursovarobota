"""
Роутер управління зображеннями (/api/images):
  - отримання списку пресетів та завантажених зображень із базовими моментами;
  - завантаження користувацького фото (multipart/form-data) з розрахунком базових моментів;
  - каскадне видалення завантаженого зображення разом із пов'язаними експериментами.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database import BASE_DIR, get_db
from app.models import ImageBaselineMoments, ImageRecord
from app.schemas import ImageResponseDTO, MomentsDTO
from app.services.image_generator import (
    CANVAS_SIZE,
    ORIGINALS_DIR,
    decode_uploaded_image_bytes,
    ensure_storage_dirs,
    save_grayscale_png,
    save_overlay_png,
)
from app.services.moments_math import compute_all_moments

router = APIRouter(prefix="/api/images", tags=["Зображення (Images)"])


def _to_url(rel_path: str) -> str:
    clean = rel_path.replace("\\", "/").lstrip("/")
    return f"/{clean}"


def _overlay_rel_path(raw_rel_path: str) -> str:
    p = Path(raw_rel_path)
    overlay_name = f"{p.stem}_overlay{p.suffix}"
    return str(p.with_name(overlay_name))


def serialize_image(rec: ImageRecord) -> ImageResponseDTO:
    if rec.baseline_moments is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Відсутні базові моменти для зображення id={rec.id}",
        )
    overlay_rel = _overlay_rel_path(rec.file_path)
    return ImageResponseDTO(
        id=rec.id,
        name=rec.name,
        source_type=rec.source_type,  # type: ignore[arg-type]
        preset_key=rec.preset_key,
        width=rec.width,
        height=rec.height,
        file_url=_to_url(rec.file_path),
        overlay_url=_to_url(overlay_rel),
        created_at=rec.created_at,
        baseline_moments=MomentsDTO.model_validate(rec.baseline_moments),
    )


@router.get("", response_model=list[ImageResponseDTO], summary="Список усіх зображень")
def list_images(db: Session = Depends(get_db)) -> list[ImageResponseDTO]:
    stmt = (
        select(ImageRecord)
        .options(joinedload(ImageRecord.baseline_moments))
        .order_by(ImageRecord.source_type.asc(), ImageRecord.id.asc())
    )
    records = db.scalars(stmt).all()
    return [serialize_image(r) for r in records]


@router.post(
    "/upload",
    response_model=ImageResponseDTO,
    status_code=status.HTTP_201_CREATED,
    summary="Завантажити нове зображення та обчислити базові моменти",
)
async def upload_image(
    file: UploadFile = File(..., description="Файл зображення (.png, .jpg, .bmp, .webp)"),
    name: Optional[str] = Form(default=None, description="Назва зображення для каталогу"),
    bg_threshold: int = Form(default=25, ge=0, le=220, description="Поріг відсікання шуму фону"),
    db: Session = Depends(get_db),
) -> ImageResponseDTO:
    ensure_storage_dirs()
    raw_bytes = await file.read()
    try:
        gray_img = decode_uploaded_image_bytes(
            raw_bytes, size=CANVAS_SIZE, bg_threshold=bg_threshold
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    moments = compute_all_moments(gray_img)
    token = uuid.uuid4().hex[:12]
    raw_abs = ORIGINALS_DIR / f"upload_{token}.png"
    overlay_abs = ORIGINALS_DIR / f"upload_{token}_overlay.png"

    save_grayscale_png(gray_img, raw_abs)
    save_overlay_png(gray_img, moments, overlay_abs)

    display_name = (name or "").strip() or (file.filename or "Завантажене фото")
    rel_raw = str(raw_abs.relative_to(BASE_DIR))

    img_rec = ImageRecord(
        name=display_name[:255],
        source_type="uploaded",
        preset_key=None,
        width=int(gray_img.shape[1]),
        height=int(gray_img.shape[0]),
        file_path=rel_raw,
    )
    db.add(img_rec)
    db.flush()

    baseline = ImageBaselineMoments(
        image_id=img_rec.id,
        m00=moments["m00"],
        xc=moments["xc"],
        yc=moments["yc"],
        theta=moments["theta"],
        mu20=moments["mu20"],
        mu02=moments["mu02"],
        mu11=moments["mu11"],
        mu30=moments["mu30"],
        mu03=moments["mu03"],
        hu1=moments["hu1"],
        hu2=moments["hu2"],
        hu3=moments["hu3"],
        flusser_i1=moments["flusser_i1"],
        flusser_i2=moments["flusser_i2"],
    )
    db.add(baseline)
    db.commit()
    db.refresh(img_rec)

    stmt = (
        select(ImageRecord)
        .options(joinedload(ImageRecord.baseline_moments))
        .where(ImageRecord.id == img_rec.id)
    )
    loaded = db.scalar(stmt)
    assert loaded is not None
    return serialize_image(loaded)


@router.delete(
    "/{image_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Видалити завантажене зображення каскадно з його експериментами",
)
def delete_image(image_id: int, db: Session = Depends(get_db)) -> Response:
    stmt = (
        select(ImageRecord)
        .options(joinedload(ImageRecord.experiments))
        .where(ImageRecord.id == image_id)
    )
    img_rec = db.scalar(stmt)
    if img_rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Зображення з id={image_id} не знайдено.",
        )

    if img_rec.source_type == "preset":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Вбудовані пресетні зображення захищені від видалення.",
        )

    # Збираємо шляхи файлів для очищення диска після коміту транзакції
    files_to_remove: list[Path] = [
        BASE_DIR / img_rec.file_path,
        BASE_DIR / _overlay_rel_path(img_rec.file_path),
    ]
    for exp in img_rec.experiments:
        files_to_remove.append(BASE_DIR / exp.result_image_path)

    db.delete(img_rec)
    db.commit()

    for fp in files_to_remove:
        try:
            if fp.is_file():
                fp.unlink()
        except OSError:
            pass

    return Response(status_code=status.HTTP_204_NO_CONTENT)
