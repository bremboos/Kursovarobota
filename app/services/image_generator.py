"""
Процедурна генерація напівтонових тестових зображень (460x460, uint8),
обробка завантажених користувачем файлів (.png/.jpg), малювання оверлею
(червоний центроїд + блакитна пунктирна головна вісь інерції θ) та кодування PNG/Base64.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from app.database import BASE_DIR

CANVAS_SIZE = 460

STORAGE_DIR = BASE_DIR / "storage"
ORIGINALS_DIR = STORAGE_DIR / "originals"
RESULTS_DIR = STORAGE_DIR / "results"

PRESET_DEFINITIONS: list[tuple[str, str]] = [
    ("suv", "Позашляховик (градієнт + деталі)"),
    ("gear", "Асиметрична шестірня"),
]


def ensure_storage_dirs() -> None:
    ORIGINALS_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def create_suv_image(size: int = CANVAS_SIZE) -> np.ndarray:
    """
    Генерує деталізований асиметричний напівтоновий позашляховик (460x460, uint8) на чорному фоні:
      - багатокутний кузов, силові бампери та підніжка;
      - багажник на даху з експедиційним боксом і тонкими стійками;
      - три вікна різної форми;
      - запасне колесо на задніх дверях;
      - яскрава передня фара + тонкі вертикальні ламелі решітки радіатора;
      - діагональний градієнт освітлення по кузову;
      - два колеса зі спицями у колісних арках.
    """
    img = np.zeros((size, size), dtype=np.uint8)
    s = size / 460.0

    def pt(x: float, y: float) -> tuple[int, int]:
        return int(round(x * s)), int(round(y * s))

    def sc(val: float) -> int:
        return max(1, int(round(val * s)))

    # 1. Багажник на даху з тонкими стійками та боксом
    cv2.rectangle(img, pt(132, 134), pt(292, 140), 165, -1)
    box_pts = np.array(
        [pt(142, 134), pt(154, 118), pt(238, 118), pt(252, 134)],
        dtype=np.int32,
    )
    cv2.fillPoly(img, [box_pts], 195)
    for pillar_x in (146, 215, 278):
        cv2.line(img, pt(pillar_x, 140), pt(pillar_x, 149), 145, sc(2))

    # 2. Багатокутний кузов
    body_pts = np.array(
        [
            pt(96, 274),
            pt(96, 206),
            pt(114, 149),
            pt(294, 149),
            pt(332, 200),
            pt(384, 210),
            pt(388, 262),
            pt(374, 274),
        ],
        dtype=np.int32,
    )
    cv2.fillPoly(img, [body_pts], 178)

    # 3. Запасне колесо ззаду
    cv2.ellipse(img, pt(88, 228), (sc(13), sc(34)), 0, 0, 360, 125, -1)
    cv2.ellipse(img, pt(88, 228), (sc(7), sc(23)), 0, 0, 360, 215, -1)
    cv2.rectangle(img, pt(86, 223), pt(97, 233), 155, -1)

    # 4. Три вікна різної форми
    win_rear = np.array([pt(116, 196), pt(126, 158), pt(168, 158), pt(168, 196)], dtype=np.int32)
    win_mid = np.array([pt(178, 196), pt(178, 158), pt(236, 158), pt(236, 196)], dtype=np.int32)
    win_front = np.array([pt(246, 196), pt(246, 158), pt(288, 158), pt(318, 196)], dtype=np.int32)
    cv2.fillPoly(img, [win_rear], 45)
    cv2.fillPoly(img, [win_mid], 48)
    cv2.fillPoly(img, [win_front], 58)

    cv2.rectangle(img, pt(182, 208), pt(196, 213), 220, -1)
    cv2.rectangle(img, pt(250, 208), pt(264, 213), 220, -1)

    # 5. Яскрава фара + тонкі ламелі решітки радіатора
    cv2.rectangle(img, pt(366, 215), pt(386, 230), 255, -1)
    cv2.rectangle(img, pt(94, 212), pt(101, 234), 205, -1)
    for x_bar in range(369, 385, 3):
        cv2.line(img, pt(x_bar, 234), pt(x_bar, 257), 55, sc(1))

    # 6. Бампери та підніжка
    cv2.rectangle(img, pt(89, 262), pt(112, 278), 96, -1)
    cv2.rectangle(img, pt(366, 259), pt(392, 278), 102, -1)
    cv2.rectangle(img, pt(186, 271), pt(296, 278), 115, -1)

    # 7. Діагональний градієнт освітлення
    y_grid, x_grid = np.indices((size, size), dtype=np.float32)
    light_grad = 0.68 + 0.48 * (x_grid / size) - 0.18 * (y_grid / size)
    body_mask = img > 0
    lit_vals = img.astype(np.float32) * light_grad
    img[body_mask] = np.clip(lit_vals[body_mask], 18, 255).astype(np.uint8)
    cv2.rectangle(img, pt(368, 217), pt(385, 228), 255, -1)

    # 8. Колеса зі спицями у колісних арках
    for cx_raw in (148, 332):
        center = pt(cx_raw, 274)
        cv2.circle(img, center, sc(40), 0, -1)
        cv2.circle(img, center, sc(33), 78, -1)
        cv2.circle(img, center, sc(20), 195, -1)
        cv2.circle(img, center, sc(6), 248, -1)
        for deg in range(0, 360, 72):
            rad = np.deg2rad(deg + 15)
            spoke_end = pt(cx_raw + 19 * np.cos(rad), 274 + 19 * np.sin(rad))
            cv2.line(img, center, spoke_end, 85, sc(2))

    return img


def create_asymmetric_gear_image(size: int = CANVAS_SIZE) -> np.ndarray:
    """
    Генерує напівтонове зображення асиметричної шестірні-ключа (460x460, uint8)
    із зубцями, зміщеними внутрішніми вирізами та радіальним градієнтом яскравості.
    """
    img = np.zeros((size, size), dtype=np.uint8)
    s = size / 460.0

    def pt(x: float, y: float) -> tuple[int, int]:
        return int(round(x * s)), int(round(y * s))

    def sc(val: float) -> int:
        return max(1, int(round(val * s)))

    gx, gy = 205.0, 215.0
    gear_center = pt(gx, gy)

    arm_pts = np.array(
        [
            pt(245, 232),
            pt(368, 292),
            pt(382, 316),
            pt(362, 344),
            pt(334, 340),
            pt(222, 272),
        ],
        dtype=np.int32,
    )
    cv2.fillPoly(img, [arm_pts], 190)
    cv2.circle(img, pt(354, 317), sc(26), 205, -1)

    jaw_cut = np.array(
        [pt(352, 306), pt(388, 302), pt(392, 329), pt(352, 329)], dtype=np.int32
    )
    cv2.fillPoly(img, [jaw_cut], 0)

    groove_pts = np.array(
        [pt(258, 250), pt(328, 287), pt(321, 300), pt(251, 263)], dtype=np.int32
    )
    cv2.fillPoly(img, [groove_pts], 115)

    num_teeth = 14
    r_base, r_tip = 96.0, 116.0
    for i in range(num_teeth):
        if i in (4, 5):
            continue
        ang = (2.0 * np.pi * i) / num_teeth
        tooth = np.array(
            [
                pt(gx + r_base * np.cos(ang - 0.125), gy + r_base * np.sin(ang - 0.125)),
                pt(gx + r_tip * np.cos(ang - 0.075), gy + r_tip * np.sin(ang - 0.075)),
                pt(gx + r_tip * np.cos(ang + 0.075), gy + r_tip * np.sin(ang + 0.075)),
                pt(gx + r_base * np.cos(ang + 0.125), gy + r_base * np.sin(ang + 0.125)),
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(img, [tooth], 210)

    cv2.circle(img, gear_center, sc(99), 185, -1)
    cv2.circle(img, gear_center, sc(76), 150, -1)
    cv2.circle(img, gear_center, sc(44), 205, -1)

    cv2.ellipse(img, gear_center, (sc(60), sc(60)), 0, 195, 305, 0, sc(18))
    cv2.circle(img, pt(gx - 54, gy + 24), sc(17), 0, -1)
    cv2.circle(img, pt(gx + 18, gy - 58), sc(11), 0, -1)
    cv2.circle(img, pt(gx - 12, gy + 56), sc(15), 235, -1)

    cv2.circle(img, gear_center, sc(22), 0, -1)
    cv2.rectangle(img, pt(gx - 6, gy - 31), pt(gx + 6, gy - 18), 0, -1)

    y_grid, x_grid = np.indices((size, size), dtype=np.float32)
    dx = (x_grid - gx * s) / (160.0 * s)
    dy = (y_grid - gy * s) / (160.0 * s)
    radius_norm = np.sqrt(dx * dx + dy * dy)
    radial_grad = 1.18 - 0.36 * np.clip(radius_norm, 0.0, 1.4)
    specular = 0.14 * np.cos(np.arctan2(dy, dx) + 0.8)

    mask = img > 0
    shaded = img.astype(np.float32) * (radial_grad + specular)
    img[mask] = np.clip(shaded[mask], 22, 255).astype(np.uint8)

    for r_groove in (52, 86, 92):
        cv2.circle(img, gear_center, sc(r_groove), 95, sc(1))
    cv2.circle(img, pt(gx - 54, gy + 24), sc(17), 0, -1)
    cv2.circle(img, pt(gx + 18, gy - 58), sc(11), 0, -1)
    cv2.circle(img, gear_center, sc(22), 0, -1)
    cv2.rectangle(img, pt(gx - 6, gy - 31), pt(gx + 6, gy - 18), 0, -1)

    return img


def generate_preset_by_key(preset_key: str, size: int = CANVAS_SIZE) -> np.ndarray:
    if preset_key == "gear":
        return create_asymmetric_gear_image(size=size)
    return create_suv_image(size=size)


def decode_uploaded_image_bytes(
    raw_bytes: bytes,
    size: int = CANVAS_SIZE,
    bg_threshold: int = 25,
) -> np.ndarray:
    """
    Декодує завантажене фото (.png/.jpg/.bmp/.webp), конвертує у напівтоновий uint8,
    автоматично інвертує яскравість, якщо фон світлий, обнуляє шум нижче bg_threshold
    та центровано вписує у квадратне полотно size x size із захисним полем.
    """
    if not raw_bytes:
        raise ValueError("Передано порожній файл зображення.")

    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    decoded = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
    if decoded is None:
        raise ValueError("Не вдалося декодувати файл як зображення (.png/.jpg).")

    if decoded.ndim == 3:
        if decoded.shape[2] == 4:
            alpha = decoded[:, :, 3].astype(np.float32) / 255.0
            bgr = decoded[:, :, :3].astype(np.float32)
            gray_f = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) * alpha
            gray = np.clip(gray_f, 0, 255).astype(np.uint8)
        else:
            gray = cv2.cvtColor(decoded, cv2.COLOR_BGR2GRAY)
    elif decoded.ndim == 2:
        if decoded.dtype != np.uint8:
            gray = cv2.normalize(decoded, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        else:
            gray = decoded.copy()
    else:
        raise ValueError("Непідтримуваний формат каналів зображення.")

    border_pixels = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
    if float(np.median(border_pixels)) > 127.0:
        gray = 255 - gray

    gray[gray < bg_threshold] = 0

    h, w = gray.shape
    target_inner = int(round(size * 0.68))
    scale = min(target_inner / max(w, 1), target_inner / max(h, 1))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))

    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    resized = cv2.resize(gray, (new_w, new_h), interpolation=interp)
    resized[resized < bg_threshold] = 0

    canvas = np.zeros((size, size), dtype=np.uint8)
    y0 = (size - new_h) // 2
    x0 = (size - new_w) // 2
    canvas[y0 : y0 + new_h, x0 : x0 + new_w] = resized

    if int(np.sum(canvas)) == 0:
        raise ValueError("Після відсікання фону зображення порожнє (зменшіть поріг bg_threshold).")

    return canvas


def render_overlay_pil(gray_img: np.ndarray, moments: dict[str, float]) -> Image.Image:
    """
    Наносить на напівтонове зображення оверлей:
      - блакитну пунктирну лінію головної осі інерції θ (#00e5ff);
      - червону точку центроїда (x_c, y_c) з білим контуром (#ff3b30).
    """
    pil_rgb = Image.fromarray(gray_img, mode="L").convert("RGB")
    if moments.get("m00", 0.0) <= 1e-9:
        return pil_rgb

    draw = ImageDraw.Draw(pil_rgb)
    h, w = gray_img.shape
    xc = float(moments["xc"])
    yc = float(moments["yc"])
    rad = float(np.deg2rad(moments["theta"]))

    axis_len = min(w, h) * 0.34
    dx = float(np.cos(rad))
    dy = float(np.sin(rad))

    x_start = xc - axis_len * dx
    y_start = yc - axis_len * dy
    total_len = 2.0 * axis_len
    dash_len = 9.0
    gap_len = 6.0

    dist = 0.0
    while dist < total_len:
        seg_end = min(dist + dash_len, total_len)
        p1 = (x_start + dist * dx, y_start + dist * dy)
        p2 = (x_start + seg_end * dx, y_start + seg_end * dy)
        draw.line([p1, p2], fill=(0, 229, 255), width=2)
        dist += dash_len + gap_len

    r_outer = 5.5
    r_inner = 4.0
    draw.ellipse(
        (xc - r_outer, yc - r_outer, xc + r_outer, yc + r_outer),
        fill=(255, 255, 255),
    )
    draw.ellipse(
        (xc - r_inner, yc - r_inner, xc + r_inner, yc + r_inner),
        fill=(255, 59, 48),
    )
    return pil_rgb


def encode_gray_to_base64_png(gray_img: np.ndarray) -> str:
    pil_img = Image.fromarray(gray_img, mode="L")
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def encode_overlay_to_base64_png(gray_img: np.ndarray, moments: dict[str, float]) -> str:
    pil_rgb = render_overlay_pil(gray_img, moments)
    buf = io.BytesIO()
    pil_rgb.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def save_grayscale_png(gray_img: np.ndarray, abs_path: Path) -> None:
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(gray_img, mode="L").save(abs_path, format="PNG")


def save_overlay_png(gray_img: np.ndarray, moments: dict[str, float], abs_path: Path) -> None:
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    render_overlay_pil(gray_img, moments).save(abs_path, format="PNG")


def load_grayscale_from_disk(rel_or_abs_path: str | Path) -> np.ndarray:
    path = Path(rel_or_abs_path)
    if not path.is_absolute():
        path = BASE_DIR / path
    if not path.is_file():
        raise FileNotFoundError(f"Файл зображення не знайдено на диску: {path}")
    with Image.open(path) as im:
        return np.array(im.convert("L"), dtype=np.uint8)
