"""
Модульні тести математичного ядра (app/services/moments_math.py) та
генератора зображень (app/services/image_generator.py).
"""

from __future__ import annotations

import io

import cv2
import numpy as np
from PIL import Image

from app.services.image_generator import (
    CANVAS_SIZE,
    create_asymmetric_gear_image,
    create_suv_image,
    decode_uploaded_image_bytes,
    render_overlay_pil,
)
from app.services.moments_math import (
    apply_affine_transform,
    compute_all_moments,
    compute_relative_error_pct,
    verify_against_opencv,
)


def test_presets_dimensions_and_background() -> None:
    for img in (create_suv_image(), create_asymmetric_gear_image()):
        assert img.shape == (CANVAS_SIZE, CANVAS_SIZE)
        assert img.dtype == np.uint8
        # Кути полотна мають бути чисто чорними (0)
        assert int(img[0, 0]) == 0
        assert int(img[-1, -1]) == 0
        assert int(np.max(img)) > 200


def test_numpy_moments_match_opencv_reference() -> None:
    for img in (create_suv_image(), create_asymmetric_gear_image()):
        report = verify_against_opencv(img, rtol=1e-10)
        for key, item in report.items():
            assert item["passed"] is True, f"Розбіжність із cv2.moments для {key}: {item}"


def test_similarity_transformation_preserves_hu_and_flusser() -> None:
    img = create_suv_image()
    orig = compute_all_moments(img)
    warped, mat = apply_affine_transform(
        img, angle_deg=35.0, sx=0.8, sy=0.8, cv2_interpolation=cv2.INTER_CUBIC
    )
    trans = compute_all_moments(warped)

    # Якобіан рівномірного масштабування 0.8 * 0.8 = 0.64
    assert np.isclose(np.linalg.det(mat[:2, :2]), 0.64, atol=1e-6)

    for inv_key in ("hu1", "hu2", "hu3", "flusser_i1", "flusser_i2"):
        err_pct = compute_relative_error_pct(orig[inv_key], trans[inv_key])
        assert err_pct < 2.0, f"Інваріант {inv_key} дав похибку {err_pct:.3f}% при подібності"


def test_shear_breaks_hu_but_preserves_flusser() -> None:
    img = create_asymmetric_gear_image()
    orig = compute_all_moments(img)
    sheared, mat = apply_affine_transform(
        img, shear_x=0.30, cv2_interpolation=cv2.INTER_CUBIC
    )
    trans = compute_all_moments(sheared)

    # Чистий скіс зберігає площу: det = 1.0
    assert np.isclose(np.linalg.det(mat[:2, :2]), 1.0, atol=1e-6)

    # Інваріанти Ху повинні зруйнуватися (> 10% на асиметричній шестірні)
    assert compute_relative_error_pct(orig["hu1"], trans["hu1"]) > 5.0
    assert compute_relative_error_pct(orig["hu2"], trans["hu2"]) > 20.0

    # Афінні інваріанти Флуссера зберігаються (< 2%)
    assert compute_relative_error_pct(orig["flusser_i1"], trans["flusser_i1"]) < 2.0
    assert compute_relative_error_pct(orig["flusser_i2"], trans["flusser_i2"]) < 2.0


def test_uploaded_light_background_inversion_and_overlay() -> None:
    # Створюємо темний прямокутник на білому фоні з легким шумом
    light_canvas = np.full((240, 320), 250, dtype=np.uint8)
    cv2.rectangle(light_canvas, (70, 60), (240, 175), 35, -1)

    buf = io.BytesIO()
    Image.fromarray(light_canvas, mode="L").save(buf, format="PNG")

    processed = decode_uploaded_image_bytes(buf.getvalue(), size=CANVAS_SIZE, bg_threshold=25)
    assert processed.shape == (CANVAS_SIZE, CANVAS_SIZE)
    assert int(processed[0, 0]) == 0
    assert int(np.max(processed)) > 180

    moments = compute_all_moments(processed)
    overlay_pil = render_overlay_pil(processed, moments)
    assert overlay_pil.size == (CANVAS_SIZE, CANVAS_SIZE)
    assert overlay_pil.mode == "RGB"
