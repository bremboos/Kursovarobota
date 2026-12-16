"""
Ідемпотентна ініціалізація довідників БД (методи інтерполяції) та процедурних
пресетних зображень при старті сервера.
"""

from __future__ import annotations

import cv2
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import BASE_DIR
from app.models import ImageBaselineMoments, ImageRecord, InterpolationMethod
from app.services.image_generator import (
    CANVAS_SIZE,
    ORIGINALS_DIR,
    PRESET_DEFINITIONS,
    ensure_storage_dirs,
    generate_preset_by_key,
    save_grayscale_png,
    save_overlay_png,
)
from app.services.moments_math import compute_all_moments

DEFAULT_INTERPOLATIONS: list[tuple[str, str, int]] = [
    ("NEAREST", "Найближчий сусід (INTER_NEAREST)", int(cv2.INTER_NEAREST)),
    ("LINEAR", "Білінійна (INTER_LINEAR)", int(cv2.INTER_LINEAR)),
    ("CUBIC", "Бікубічна (INTER_CUBIC)", int(cv2.INTER_CUBIC)),
    ("LANCZOS4", "Ланцоша 8×8 (INTER_LANCZOS4)", int(cv2.INTER_LANCZOS4)),
]


def seed_database(db: Session) -> None:
    """Заповнює таблицю interpolation_methods та базові пресети images, якщо їх ще немає."""
    ensure_storage_dirs()

    # 1. Довідник методів інтерполяції
    existing_codes = set(db.scalars(select(InterpolationMethod.code)).all())
    for code, title_uk, cv2_flag in DEFAULT_INTERPOLATIONS:
        if code not in existing_codes:
            db.add(InterpolationMethod(code=code, title_uk=title_uk, cv2_flag=cv2_flag))
    db.flush()

    # 2. Процедурні пресетні зображення + їхні базові моменти у 3НФ
    for preset_key, preset_title in PRESET_DEFINITIONS:
        existing_img = db.scalar(
            select(ImageRecord).where(ImageRecord.preset_key == preset_key)
        )
        raw_filename = f"preset_{preset_key}.png"
        overlay_filename = f"preset_{preset_key}_overlay.png"
        abs_raw_path = ORIGINALS_DIR / raw_filename
        abs_overlay_path = ORIGINALS_DIR / overlay_filename
        rel_raw_path = str(abs_raw_path.relative_to(BASE_DIR))

        gray_img = generate_preset_by_key(preset_key, size=CANVAS_SIZE)
        moments = compute_all_moments(gray_img)

        if not abs_raw_path.is_file():
            save_grayscale_png(gray_img, abs_raw_path)
        if not abs_overlay_path.is_file():
            save_overlay_png(gray_img, moments, abs_overlay_path)

        if existing_img is None:
            img_rec = ImageRecord(
                name=preset_title,
                source_type="preset",
                preset_key=preset_key,
                width=int(gray_img.shape[1]),
                height=int(gray_img.shape[0]),
                file_path=rel_raw_path,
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
