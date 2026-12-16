"""
Сервіс аналітики по збережених у БД експериментах (SQL-агрегація GROUP BY за методами
інтерполяції) та серійних параметричних прогонів (sweep) для побудови графіків Chart.js.
"""

from __future__ import annotations

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Experiment, ExperimentMetrics, ImageRecord, InterpolationMethod
from app.schemas import (
    AnalyticsSummaryDTO,
    InterpolationAnalyticsRowDTO,
    SweepRequestDTO,
    SweepResponseDTO,
    SweepSeriesDTO,
)
from app.services.image_generator import load_grayscale_from_disk
from app.services.moments_math import (
    apply_affine_transform,
    compute_all_moments,
    compute_relative_error_pct,
)


def get_analytics_summary(db: Session) -> AnalyticsSummaryDTO:
    """
    Виконує аналітичний SQL-запит із GROUP BY по методах інтерполяції (LEFT JOIN, щоб
    відображати всі методи з довідника навіть за відсутності експериментів для окремого коду).
    """
    total_experiments = int(db.scalar(select(func.count(Experiment.id))) or 0)
    total_images = int(db.scalar(select(func.count(ImageRecord.id))) or 0)

    stmt = (
        select(
            InterpolationMethod.code,
            InterpolationMethod.title_uk,
            func.count(Experiment.id).label("cnt"),
            func.coalesce(func.avg(ExperimentMetrics.err_m00), 0.0).label("avg_m00"),
            func.coalesce(func.max(ExperimentMetrics.err_m00), 0.0).label("max_m00"),
            func.coalesce(func.avg(ExperimentMetrics.err_hu1), 0.0).label("avg_hu1"),
            func.coalesce(func.max(ExperimentMetrics.err_hu1), 0.0).label("max_hu1"),
            func.coalesce(func.avg(ExperimentMetrics.err_hu2), 0.0).label("avg_hu2"),
            func.coalesce(func.max(ExperimentMetrics.err_hu2), 0.0).label("max_hu2"),
            func.coalesce(func.avg(ExperimentMetrics.err_flusser_i1), 0.0).label("avg_i1"),
            func.coalesce(func.max(ExperimentMetrics.err_flusser_i1), 0.0).label("max_i1"),
            func.coalesce(func.avg(ExperimentMetrics.err_flusser_i2), 0.0).label("avg_i2"),
            func.coalesce(func.max(ExperimentMetrics.err_flusser_i2), 0.0).label("max_i2"),
        )
        .select_from(InterpolationMethod)
        .outerjoin(Experiment, Experiment.interpolation_id == InterpolationMethod.id)
        .outerjoin(ExperimentMetrics, ExperimentMetrics.experiment_id == Experiment.id)
        .group_by(InterpolationMethod.id, InterpolationMethod.code, InterpolationMethod.title_uk)
        .order_by(InterpolationMethod.id.asc())
    )

    rows = db.execute(stmt).all()
    by_interp = [
        InterpolationAnalyticsRowDTO(
            interpolation_code=row.code,
            interpolation_title_uk=row.title_uk,
            experiments_count=int(row.cnt or 0),
            avg_err_m00=round(float(row.avg_m00), 4),
            max_err_m00=round(float(row.max_m00), 4),
            avg_err_hu1=round(float(row.avg_hu1), 4),
            max_err_hu1=round(float(row.max_hu1), 4),
            avg_err_hu2=round(float(row.avg_hu2), 4),
            max_err_hu2=round(float(row.max_hu2), 4),
            avg_err_flusser_i1=round(float(row.avg_i1), 4),
            max_err_flusser_i1=round(float(row.max_i1), 4),
            avg_err_flusser_i2=round(float(row.avg_i2), 4),
            max_err_flusser_i2=round(float(row.max_i2), 4),
        )
        for row in rows
    ]

    return AnalyticsSummaryDTO(
        total_experiments=total_experiments,
        total_images=total_images,
        by_interpolation=by_interp,
    )


def run_parametric_sweep(db: Session, payload: SweepRequestDTO) -> SweepResponseDTO:
    """
    Виконує серійний числовий експеримент (прогін параметра shear_x, angle_deg або scale_x
    на рівномірній сітці значень для обраних методів інтерполяції) для побудови графіків.
    """
    img_record = db.get(ImageRecord, payload.image_id)
    if img_record is None:
        raise LookupError(f"Зображення з id={payload.image_id} не знайдено.")

    orig_gray = load_grayscale_from_disk(img_record.file_path)
    base_moments = compute_all_moments(orig_gray)

    interp_rows = (
        db.scalars(
            select(InterpolationMethod)
            .where(InterpolationMethod.code.in_(payload.interpolation_codes))
            .order_by(InterpolationMethod.id.asc())
        )
        .all()
    )
    if not interp_rows:
        raise ValueError("Не знайдено жодного методу інтерполяції за переданими кодами.")

    x_grid = [round(float(v), 4) for v in np.linspace(payload.start, payload.stop, payload.steps)]
    series_list: list[SweepSeriesDTO] = []

    for interp in interp_rows:
        err_m00_arr: list[float] = []
        err_hu1_arr: list[float] = []
        err_hu2_arr: list[float] = []
        err_hu3_arr: list[float] = []
        err_i1_arr: list[float] = []
        err_i2_arr: list[float] = []

        for val in x_grid:
            kwargs = {
                "angle_deg": 0.0,
                "sx": 1.0,
                "sy": 1.0,
                "shear_x": 0.0,
                "shear_y": 0.0,
                "tx": 0.0,
                "ty": 0.0,
            }
            if payload.parameter == "shear_x":
                kwargs["shear_x"] = val
            elif payload.parameter == "angle_deg":
                kwargs["angle_deg"] = val
            elif payload.parameter == "scale_x":
                kwargs["sx"] = max(0.15, val)

            warped, _ = apply_affine_transform(
                orig_gray,
                cv2_interpolation=interp.cv2_flag,
                **kwargs,
            )
            m_trans = compute_all_moments(warped)

            err_m00_arr.append(round(compute_relative_error_pct(base_moments["m00"], m_trans["m00"]), 4))
            err_hu1_arr.append(round(compute_relative_error_pct(base_moments["hu1"], m_trans["hu1"]), 4))
            err_hu2_arr.append(round(compute_relative_error_pct(base_moments["hu2"], m_trans["hu2"]), 4))
            err_hu3_arr.append(round(compute_relative_error_pct(base_moments["hu3"], m_trans["hu3"]), 4))
            err_i1_arr.append(
                round(compute_relative_error_pct(base_moments["flusser_i1"], m_trans["flusser_i1"]), 4)
            )
            err_i2_arr.append(
                round(compute_relative_error_pct(base_moments["flusser_i2"], m_trans["flusser_i2"]), 4)
            )

        series_list.append(
            SweepSeriesDTO(
                interpolation_code=interp.code,
                interpolation_title_uk=interp.title_uk,
                err_m00=err_m00_arr,
                err_hu1=err_hu1_arr,
                err_hu2=err_hu2_arr,
                err_hu3=err_hu3_arr,
                err_flusser_i1=err_i1_arr,
                err_flusser_i2=err_i2_arr,
            )
        )

    return SweepResponseDTO(
        image_id=img_record.id,
        image_name=img_record.name,
        parameter=payload.parameter,
        x_values=x_grid,
        series=series_list,
    )
