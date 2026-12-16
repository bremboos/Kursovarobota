"""
Векторизоване математичне ядро на чистому NumPy (float64) для обчислення
геометричних, центральних і нормованих моментів зображення, кута головної осі інерції,
інваріантів подібності Ху та афінних інваріантів Флуссера.
"""

from __future__ import annotations

import cv2
import numpy as np

DISPLAY_METRIC_KEYS: tuple[str, ...] = (
    "m00",
    "xc",
    "yc",
    "theta",
    "mu20",
    "mu02",
    "mu11",
    "mu30",
    "mu03",
    "hu1",
    "hu2",
    "hu3",
    "flusser_i1",
    "flusser_i2",
)


def compute_all_moments(img: np.ndarray) -> dict[str, float]:
    """
    Аналітично обчислює моменти двовимірного напівтонового зображення у float64
    без використання cv2.moments().
    """
    if img.ndim != 2:
        raise ValueError("Очікується двовимірне напівтонове зображення (H, W).")

    I = img.astype(np.float64)
    h, w = I.shape
    y, x = np.indices((h, w), dtype=np.float64)

    # 1. Геометричні моменти
    m00 = float(np.sum(I))
    m10 = float(np.sum(x * I))
    m01 = float(np.sum(y * I))

    if m00 <= 1e-12:
        zero_keys = (
            "m00", "m10", "m01", "xc", "yc", "theta",
            "mu20", "mu02", "mu11", "mu30", "mu03", "mu21", "mu12",
            "nu20", "nu02", "nu11", "nu30", "nu03", "nu21", "nu12",
            "hu1", "hu2", "hu3", "flusser_i1", "flusser_i2",
        )
        return {k: 0.0 for k in zero_keys}

    # 2. Центроїд
    xc = m10 / m00
    yc = m01 / m00

    dx = x - xc
    dy = y - yc
    dx2 = dx * dx
    dy2 = dy * dy

    # 3. Центральні моменти 2-го та 3-го порядків
    mu20 = float(np.sum(dx2 * I))
    mu02 = float(np.sum(dy2 * I))
    mu11 = float(np.sum(dx * dy * I))

    mu30 = float(np.sum((dx2 * dx) * I))
    mu03 = float(np.sum((dy2 * dy) * I))
    mu21 = float(np.sum(dx2 * dy * I))
    mu12 = float(np.sum(dx * dy2 * I))

    # 4. Кут головної осі інерції (у градусах)
    theta_rad = 0.5 * np.arctan2(2.0 * mu11, mu20 - mu02)
    theta_deg = float(np.rad2deg(theta_rad))

    # 5. Нормовані центральні моменти: nu_pq = mu_pq / m00^(1 + (p + q)/2)
    norm2 = m00 ** 2.0
    norm3 = m00 ** 2.5

    nu20 = mu20 / norm2
    nu02 = mu02 / norm2
    nu11 = mu11 / norm2

    nu30 = mu30 / norm3
    nu03 = mu03 / norm3
    nu21 = mu21 / norm3
    nu12 = mu12 / norm3

    # 6. Інваріанти подібності Ху
    hu1 = nu20 + nu02
    hu2 = (nu20 - nu02) ** 2 + 4.0 * (nu11 ** 2)
    hu3 = (nu30 - 3.0 * nu12) ** 2 + (3.0 * nu21 - nu03) ** 2

    # 7. Афінні інваріанти Флуссера
    flusser_i1 = (mu20 * mu02 - mu11 ** 2) / (m00 ** 4.0)
    flusser_i2 = (
        (mu30 ** 2) * (mu03 ** 2)
        - 6.0 * mu30 * mu21 * mu12 * mu03
        + 4.0 * mu30 * (mu12 ** 3)
        + 4.0 * (mu21 ** 3) * mu03
        - 3.0 * (mu21 ** 2) * (mu12 ** 2)
    ) / (m00 ** 10.0)

    return {
        "m00": m00,
        "m10": m10,
        "m01": m01,
        "xc": xc,
        "yc": yc,
        "theta": theta_deg,
        "mu20": mu20,
        "mu02": mu02,
        "mu11": mu11,
        "mu30": mu30,
        "mu03": mu03,
        "mu21": mu21,
        "mu12": mu12,
        "nu20": nu20,
        "nu02": nu02,
        "nu11": nu11,
        "nu30": nu30,
        "nu03": nu03,
        "nu21": nu21,
        "nu12": nu12,
        "hu1": hu1,
        "hu2": hu2,
        "hu3": hu3,
        "flusser_i1": flusser_i1,
        "flusser_i2": flusser_i2,
    }


def compute_relative_error_pct(orig_val: float, trans_val: float) -> float:
    """
    Обчислює відносну похибку Δ% = |trans - orig| / |orig| * 100%.
    Поріг 1e-300 зберігає точність для афінного інваріанта Флуссера I2 (~10^-21).
    """
    denom = abs(orig_val)
    diff = abs(trans_val - orig_val)
    if denom < 1e-300:
        return 0.0 if diff < 1e-300 else 100.0
    return float((diff / denom) * 100.0)


def compute_all_relative_errors(
    baseline: dict[str, float],
    transformed: dict[str, float],
) -> dict[str, float]:
    """Повертає словник відносних похибок Δ% для всіх 14 основних характеристик."""
    return {
        key: compute_relative_error_pct(float(baseline[key]), float(transformed[key]))
        for key in DISPLAY_METRIC_KEYS
    }


def build_affine_matrix(
    width: int,
    height: int,
    angle_deg: float = 0.0,
    sx: float = 1.0,
    sy: float = 1.0,
    shear_x: float = 0.0,
    shear_y: float = 0.0,
    tx: float = 0.0,
    ty: float = 0.0,
) -> np.ndarray:
    """
    Будує матрицю афінного перетворення 3x3 в однорідних координатах відносно центру кадру:
    M = T(cx + tx, cy + ty) @ Sh(shear_x, shear_y) @ R(angle_deg) @ S(sx, sy) @ T(-cx, -cy).
    """
    cx = width / 2.0
    cy = height / 2.0
    rad = np.deg2rad(angle_deg)
    cos_a = float(np.cos(rad))
    sin_a = float(np.sin(rad))

    T_to_origin = np.array(
        [[1.0, 0.0, -cx], [0.0, 1.0, -cy], [0.0, 0.0, 1.0]], dtype=np.float64
    )
    S = np.array([[sx, 0.0, 0.0], [0.0, sy, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    R = np.array(
        [[cos_a, -sin_a, 0.0], [sin_a, cos_a, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64
    )
    Sh = np.array(
        [[1.0, shear_x, 0.0], [shear_y, 1.0, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64
    )
    T_back_shift = np.array(
        [[1.0, 0.0, cx + tx], [0.0, 1.0, cy + ty], [0.0, 0.0, 1.0]], dtype=np.float64
    )

    return T_back_shift @ Sh @ R @ S @ T_to_origin


def apply_affine_transform(
    img: np.ndarray,
    angle_deg: float = 0.0,
    sx: float = 1.0,
    sy: float = 1.0,
    shear_x: float = 0.0,
    shear_y: float = 0.0,
    tx: float = 0.0,
    ty: float = 0.0,
    cv2_interpolation: int = cv2.INTER_CUBIC,
) -> tuple[np.ndarray, np.ndarray]:
    """Виконує афінне перетворення зображення та повертає (спотворене_фото, матриця_3x3)."""
    h, w = img.shape[:2]
    M_3x3 = build_affine_matrix(
        width=w,
        height=h,
        angle_deg=angle_deg,
        sx=sx,
        sy=sy,
        shear_x=shear_x,
        shear_y=shear_y,
        tx=tx,
        ty=ty,
    )
    warped = cv2.warpAffine(
        img,
        M_3x3[:2, :],
        (w, h),
        flags=cv2_interpolation,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    return warped, M_3x3


def verify_against_opencv(img: np.ndarray, rtol: float = 1e-10) -> dict[str, dict[str, float | bool]]:
    """Звіряє власні розрахунки моментів із еталонним cv2.moments() для автотестів."""
    own = compute_all_moments(img)
    ref = cv2.moments(img, binaryImage=False)

    keys_to_check = ("m00", "m10", "m01", "mu20", "mu02", "mu11", "mu30", "mu03", "mu21", "mu12")
    results: dict[str, dict[str, float | bool]] = {}
    for key in keys_to_check:
        own_val = float(own[key])
        ref_val = float(ref[key])
        abs_err = abs(own_val - ref_val)
        rel_err = abs_err / max(abs(ref_val), 1e-15)
        passed = bool(np.isclose(own_val, ref_val, rtol=rtol, atol=1e-5))
        results[key] = {
            "own": own_val,
            "opencv": ref_val,
            "abs_error": abs_err,
            "rel_error": rel_err,
            "passed": passed,
        }
    return results
