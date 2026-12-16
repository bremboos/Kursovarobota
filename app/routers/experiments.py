"""
Роутер афінних експериментів (/api/experiments):
  - швидкий прев'ю-розрахунок у пам'яті без запису в БД (POST /preview);
  - збереження експерименту в БД та файлову систему (POST /);
  - вибірка з фільтрацією та пагінацією (GET /);
  - експорт журналу експериментів у CSV для звіту (GET /export/csv);
  - оновлення назви/опису (PATCH /{id}) та видалення (DELETE /{id}).
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from typing import Optional

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.database import BASE_DIR, get_db
from app.models import (
    Experiment,
    ExperimentMetrics,
    ImageBaselineMoments,
    ImageRecord,
    InterpolationMethod,
)
from app.schemas import (
    AffineParamsRequest,
    ExperimentCreateRequest,
    ExperimentMetricsDTO,
    ExperimentResponseDTO,
    ExperimentUpdateRequest,
    MomentsDTO,
    PaginatedExperimentsDTO,
    PreviewResponseDTO,
)
from app.services.image_generator import (
    RESULTS_DIR,
    encode_gray_to_base64_png,
    encode_overlay_to_base64_png,
    ensure_storage_dirs,
    load_grayscale_from_disk,
    save_overlay_png,
)
from app.services.moments_math import (
    DISPLAY_METRIC_KEYS,
    apply_affine_transform,
    compute_all_moments,
    compute_all_relative_errors,
)

router = APIRouter(prefix="/api/experiments", tags=["Експерименти (Experiments)"])


def _baseline_to_dict(bm: ImageBaselineMoments) -> dict[str, float]:
    return {k: float(getattr(bm, k)) for k in DISPLAY_METRIC_KEYS}


def _metrics_to_dict(em: ExperimentMetrics) -> dict[str, float]:
    return {k: float(getattr(em, k)) for k in DISPLAY_METRIC_KEYS}


def _get_image_and_interp(
    db: Session, image_id: int, interpolation_code: str
) -> tuple[ImageRecord, InterpolationMethod]:
    stmt_img = (
        select(ImageRecord)
        .options(joinedload(ImageRecord.baseline_moments))
        .where(ImageRecord.id == image_id)
    )
    img_rec = db.scalar(stmt_img)
    if img_rec is None or img_rec.baseline_moments is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Зображення з id={image_id} не знайдено.",
        )

    interp = db.scalar(
        select(InterpolationMethod).where(InterpolationMethod.code == interpolation_code)
    )
    if interp is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Невідомий метод інтерполяції: {interpolation_code}",
        )
    return img_rec, interp


def serialize_experiment(exp: Experiment) -> ExperimentResponseDTO:
    assert exp.image is not None and exp.image.baseline_moments is not None
    assert exp.interpolation is not None
    assert exp.metrics is not None

    matrix_3x3: list[list[float]] = json.loads(exp.matrix_json)
    mat_np = np.array(matrix_3x3, dtype=np.float64)
    det_val = float(np.linalg.det(mat_np[:2, :2]))

    base_dict = _baseline_to_dict(exp.image.baseline_moments)
    trans_dict = _metrics_to_dict(exp.metrics)
    all_errors = compute_all_relative_errors(base_dict, trans_dict)

    rel_url = "/" + exp.result_image_path.replace("\\", "/").lstrip("/")

    return ExperimentResponseDTO(
        id=exp.id,
        image_id=exp.image_id,
        image_name=exp.image.name,
        interpolation_code=exp.interpolation.code,
        interpolation_title_uk=exp.interpolation.title_uk,
        title=exp.title,
        description=exp.description,
        angle_deg=exp.angle_deg,
        scale_x=exp.scale_x,
        scale_y=exp.scale_y,
        shear_x=exp.shear_x,
        shear_y=exp.shear_y,
        shift_x=exp.shift_x,
        shift_y=exp.shift_y,
        matrix_3x3=matrix_3x3,
        jacobian_det=round(det_val, 6),
        result_image_url=rel_url,
        created_at=exp.created_at,
        baseline_moments=MomentsDTO.model_validate(exp.image.baseline_moments),
        metrics=ExperimentMetricsDTO.model_validate(exp.metrics),
        relative_errors_pct=all_errors,
    )


@router.post(
    "/preview",
    response_model=PreviewResponseDTO,
    summary="Миттєвий прев'ю-розрахунок афінного перетворення без запису в БД",
)
def preview_experiment(
    payload: AffineParamsRequest,
    db: Session = Depends(get_db),
) -> PreviewResponseDTO:
    img_rec, interp = _get_image_and_interp(db, payload.image_id, payload.interpolation_code)
    orig_gray = load_grayscale_from_disk(img_rec.file_path)

    warped, mat_3x3 = apply_affine_transform(
        orig_gray,
        angle_deg=payload.angle_deg,
        sx=payload.scale_x,
        sy=payload.scale_y,
        shear_x=payload.shear_x,
        shear_y=payload.shear_y,
        tx=payload.shift_x,
        ty=payload.shift_y,
        cv2_interpolation=interp.cv2_flag,
    )

    base_dict = _baseline_to_dict(img_rec.baseline_moments)  # type: ignore[arg-type]
    trans_moments = compute_all_moments(warped)
    rel_errors = compute_all_relative_errors(base_dict, trans_moments)
    det_val = float(np.linalg.det(mat_3x3[:2, :2]))

    return PreviewResponseDTO(
        image_id=img_rec.id,
        interpolation_code=interp.code,
        matrix_3x3=[[float(v) for v in row] for row in mat_3x3.tolist()],
        jacobian_det=round(det_val, 6),
        original_moments=MomentsDTO(**base_dict),
        transformed_moments=MomentsDTO(**{k: trans_moments[k] for k in DISPLAY_METRIC_KEYS}),
        relative_errors_pct=rel_errors,
        transformed_overlay_base64=encode_overlay_to_base64_png(warped, trans_moments),
        transformed_raw_base64=encode_gray_to_base64_png(warped),
    )


@router.post(
    "",
    response_model=ExperimentResponseDTO,
    status_code=status.HTTP_201_CREATED,
    summary="Виконати афінне перетворення та зберегти експеримент у БД",
)
def create_experiment(
    payload: ExperimentCreateRequest,
    db: Session = Depends(get_db),
) -> ExperimentResponseDTO:
    ensure_storage_dirs()
    img_rec, interp = _get_image_and_interp(db, payload.image_id, payload.interpolation_code)
    orig_gray = load_grayscale_from_disk(img_rec.file_path)

    warped, mat_3x3 = apply_affine_transform(
        orig_gray,
        angle_deg=payload.angle_deg,
        sx=payload.scale_x,
        sy=payload.scale_y,
        shear_x=payload.shear_x,
        shear_y=payload.shear_y,
        tx=payload.shift_x,
        ty=payload.shift_y,
        cv2_interpolation=interp.cv2_flag,
    )

    base_dict = _baseline_to_dict(img_rec.baseline_moments)  # type: ignore[arg-type]
    trans_moments = compute_all_moments(warped)
    rel_errors = compute_all_relative_errors(base_dict, trans_moments)

    token = uuid.uuid4().hex[:12]
    result_abs = RESULTS_DIR / f"exp_{token}.png"
    save_overlay_png(warped, trans_moments, result_abs)
    rel_result_path = str(result_abs.relative_to(BASE_DIR))

    matrix_list = [[float(v) for v in row] for row in mat_3x3.tolist()]
    exp = Experiment(
        image_id=img_rec.id,
        interpolation_id=interp.id,
        title=payload.title.strip(),
        description=payload.description.strip() if payload.description else None,
        angle_deg=payload.angle_deg,
        scale_x=payload.scale_x,
        scale_y=payload.scale_y,
        shear_x=payload.shear_x,
        shear_y=payload.shear_y,
        shift_x=payload.shift_x,
        shift_y=payload.shift_y,
        matrix_json=json.dumps(matrix_list),
        result_image_path=rel_result_path,
    )
    db.add(exp)
    db.flush()

    metrics = ExperimentMetrics(
        experiment_id=exp.id,
        m00=trans_moments["m00"],
        xc=trans_moments["xc"],
        yc=trans_moments["yc"],
        theta=trans_moments["theta"],
        mu20=trans_moments["mu20"],
        mu02=trans_moments["mu02"],
        mu11=trans_moments["mu11"],
        mu30=trans_moments["mu30"],
        mu03=trans_moments["mu03"],
        hu1=trans_moments["hu1"],
        hu2=trans_moments["hu2"],
        hu3=trans_moments["hu3"],
        flusser_i1=trans_moments["flusser_i1"],
        flusser_i2=trans_moments["flusser_i2"],
        err_m00=rel_errors["m00"],
        err_hu1=rel_errors["hu1"],
        err_hu2=rel_errors["hu2"],
        err_hu3=rel_errors["hu3"],
        err_flusser_i1=rel_errors["flusser_i1"],
        err_flusser_i2=rel_errors["flusser_i2"],
    )
    db.add(metrics)
    db.commit()

    stmt = (
        select(Experiment)
        .options(
            joinedload(Experiment.image).joinedload(ImageRecord.baseline_moments),
            joinedload(Experiment.interpolation),
            joinedload(Experiment.metrics),
        )
        .where(Experiment.id == exp.id)
    )
    saved = db.scalar(stmt)
    assert saved is not None
    return serialize_experiment(saved)


@router.get(
    "",
    response_model=PaginatedExperimentsDTO,
    summary="Список збережених експериментів із фільтрацією та пагінацією",
)
def list_experiments(
    image_id: Optional[int] = Query(default=None, gt=0),
    interpolation_code: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedExperimentsDTO:
    filters = []
    if image_id is not None:
        filters.append(Experiment.image_id == image_id)
    if interpolation_code:
        filters.append(InterpolationMethod.code == interpolation_code.upper())

    count_stmt = (
        select(func.count(Experiment.id))
        .select_from(Experiment)
        .join(InterpolationMethod, Experiment.interpolation_id == InterpolationMethod.id)
    )
    if filters:
        count_stmt = count_stmt.where(*filters)
    total = int(db.scalar(count_stmt) or 0)

    stmt = (
        select(Experiment)
        .join(InterpolationMethod, Experiment.interpolation_id == InterpolationMethod.id)
        .options(
            joinedload(Experiment.image).joinedload(ImageRecord.baseline_moments),
            joinedload(Experiment.interpolation),
            joinedload(Experiment.metrics),
        )
    )
    if filters:
        stmt = stmt.where(*filters)
    stmt = stmt.order_by(Experiment.created_at.desc(), Experiment.id.desc()).limit(limit).offset(offset)

    items = [serialize_experiment(exp) for exp in db.scalars(stmt).all()]
    return PaginatedExperimentsDTO(total=total, limit=limit, offset=offset, items=items)


@router.get(
    "/export/csv",
    summary="Експорт журналу експериментів у CSV-файл (UTF-8-SIG)",
)
def export_experiments_csv(
    image_id: Optional[int] = Query(default=None, gt=0),
    interpolation_code: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    stmt = (
        select(Experiment)
        .join(InterpolationMethod, Experiment.interpolation_id == InterpolationMethod.id)
        .options(
            joinedload(Experiment.image),
            joinedload(Experiment.interpolation),
            joinedload(Experiment.metrics),
        )
        .order_by(Experiment.id.asc())
    )
    if image_id is not None:
        stmt = stmt.where(Experiment.image_id == image_id)
    if interpolation_code:
        stmt = stmt.where(InterpolationMethod.code == interpolation_code.upper())

    experiments = db.scalars(stmt).all()

    buf = io.StringIO()
    buf.write("\ufeff")  # UTF-8 BOM для коректного відкриття кирилиці в Excel / Numbers
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(
        [
            "ID",
            "Назва експерименту",
            "Зображення",
            "Інтерполяція",
            "Поворот θ (°)",
            "Масштаб sx",
            "Масштаб sy",
            "Скіс shear_x",
            "Скіс shear_y",
            "Зсув tx",
            "Зсув ty",
            "m00",
            "xc",
            "yc",
            "θ осі (°)",
            "Hu1",
            "Hu2",
            "Hu3",
            "Flusser I1",
            "Flusser I2",
            "Δ% m00",
            "Δ% Hu1",
            "Δ% Hu2",
            "Δ% Hu3",
            "Δ% Flusser I1",
            "Δ% Flusser I2",
            "Дата створення (UTC)",
        ]
    )

    for exp in experiments:
        m = exp.metrics
        if m is None:
            continue
        writer.writerow(
            [
                exp.id,
                exp.title,
                exp.image.name if exp.image else exp.image_id,
                exp.interpolation.code if exp.interpolation else exp.interpolation_id,
                f"{exp.angle_deg:.2f}",
                f"{exp.scale_x:.3f}",
                f"{exp.scale_y:.3f}",
                f"{exp.shear_x:.3f}",
                f"{exp.shear_y:.3f}",
                f"{exp.shift_x:.1f}",
                f"{exp.shift_y:.1f}",
                f"{m.m00:.2f}",
                f"{m.xc:.3f}",
                f"{m.yc:.3f}",
                f"{m.theta:.3f}",
                f"{m.hu1:.6e}",
                f"{m.hu2:.6e}",
                f"{m.hu3:.6e}",
                f"{m.flusser_i1:.6e}",
                f"{m.flusser_i2:.6e}",
                f"{m.err_m00:.4f}%",
                f"{m.err_hu1:.4f}%",
                f"{m.err_hu2:.4f}%",
                f"{m.err_hu3:.4f}%",
                f"{m.err_flusser_i1:.4f}%",
                f"{m.err_flusser_i2:.4f}%",
                exp.created_at.isoformat(),
            ]
        )

    csv_bytes = buf.getvalue().encode("utf-8")
    return StreamingResponse(
        io.BytesIO(csv_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="experiments_report.csv"'},
    )


@router.get(
    "/{experiment_id}",
    response_model=ExperimentResponseDTO,
    summary="Детальна інформація про збережений експеримент",
)
def get_experiment(experiment_id: int, db: Session = Depends(get_db)) -> ExperimentResponseDTO:
    stmt = (
        select(Experiment)
        .options(
            joinedload(Experiment.image).joinedload(ImageRecord.baseline_moments),
            joinedload(Experiment.interpolation),
            joinedload(Experiment.metrics),
        )
        .where(Experiment.id == experiment_id)
    )
    exp = db.scalar(stmt)
    if exp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Експеримент з id={experiment_id} не знайдено.",
        )
    return serialize_experiment(exp)


@router.patch(
    "/{experiment_id}",
    response_model=ExperimentResponseDTO,
    summary="Оновити назву або опис збереженого експерименту",
)
def update_experiment(
    experiment_id: int,
    payload: ExperimentUpdateRequest,
    db: Session = Depends(get_db),
) -> ExperimentResponseDTO:
    stmt = (
        select(Experiment)
        .options(
            joinedload(Experiment.image).joinedload(ImageRecord.baseline_moments),
            joinedload(Experiment.interpolation),
            joinedload(Experiment.metrics),
        )
        .where(Experiment.id == experiment_id)
    )
    exp = db.scalar(stmt)
    if exp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Експеримент з id={experiment_id} не знайдено.",
        )

    if payload.title is not None:
        cleaned = payload.title.strip()
        if not cleaned:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Назва експерименту не може бути порожньою.",
            )
        exp.title = cleaned

    if payload.description is not None:
        exp.description = payload.description.strip() or None

    db.commit()
    db.refresh(exp)
    return serialize_experiment(exp)


@router.delete(
    "/{experiment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Видалити збережений експеримент із БД",
)
def delete_experiment(experiment_id: int, db: Session = Depends(get_db)) -> Response:
    exp = db.get(Experiment, experiment_id)
    if exp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Експеримент з id={experiment_id} не знайдено.",
        )

    result_file = BASE_DIR / exp.result_image_path
    db.delete(exp)
    db.commit()

    try:
        if result_file.is_file():
            result_file.unlink()
    except OSError:
        pass

    return Response(status_code=status.HTTP_204_NO_CONTENT)
