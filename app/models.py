"""
ORM-моделі бази даних у 3-й нормальній формі (3НФ) на SQLAlchemy 2.0.

Схема складається з нормалізованих сутностей:
  1. images — каталог вхідних зображень (пресети та завантажені користувачем)
  2. image_baseline_moments — базові моменти еталонного зображення (1:1 з images)
  3. interpolation_methods — довідник алгоритмів інтерполяції пікселів
  4. experiments — журнал параметрів проведених афінних експериментів
  5. experiment_metrics — розраховані моменти та відносні похибки Δ% (1:1 з experiments)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ImageRecord(Base):
    __tablename__ = "images"
    __table_args__ = (
        CheckConstraint("source_type IN ('preset', 'uploaded')", name="ck_images_source_type"),
        CheckConstraint("width > 0 AND height > 0", name="ck_images_positive_dimensions"),
        Index("ix_images_source_type", "source_type"),
        Index("ix_images_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    preset_key: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, unique=True)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    baseline_moments: Mapped[Optional["ImageBaselineMoments"]] = relationship(
        "ImageBaselineMoments",
        back_populates="image",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    experiments: Mapped[list["Experiment"]] = relationship(
        "Experiment",
        back_populates="image",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ImageBaselineMoments(Base):
    __tablename__ = "image_baseline_moments"
    __table_args__ = (
        CheckConstraint("m00 >= 0.0", name="ck_baseline_m00_nonneg"),
    )

    image_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("images.id", ondelete="CASCADE"),
        primary_key=True,
    )
    m00: Mapped[float] = mapped_column(Float, nullable=False)
    xc: Mapped[float] = mapped_column(Float, nullable=False)
    yc: Mapped[float] = mapped_column(Float, nullable=False)
    theta: Mapped[float] = mapped_column(Float, nullable=False)
    mu20: Mapped[float] = mapped_column(Float, nullable=False)
    mu02: Mapped[float] = mapped_column(Float, nullable=False)
    mu11: Mapped[float] = mapped_column(Float, nullable=False)
    mu30: Mapped[float] = mapped_column(Float, nullable=False)
    mu03: Mapped[float] = mapped_column(Float, nullable=False)
    hu1: Mapped[float] = mapped_column(Float, nullable=False)
    hu2: Mapped[float] = mapped_column(Float, nullable=False)
    hu3: Mapped[float] = mapped_column(Float, nullable=False)
    flusser_i1: Mapped[float] = mapped_column(Float, nullable=False)
    flusser_i2: Mapped[float] = mapped_column(Float, nullable=False)

    image: Mapped["ImageRecord"] = relationship(
        "ImageRecord", back_populates="baseline_moments"
    )


class InterpolationMethod(Base):
    __tablename__ = "interpolation_methods"
    __table_args__ = (
        CheckConstraint(
            "code IN ('NEAREST', 'LINEAR', 'CUBIC', 'LANCZOS4')",
            name="ck_interp_valid_code",
        ),
        CheckConstraint("cv2_flag >= 0", name="ck_interp_cv2_flag_nonneg"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    title_uk: Mapped[str] = mapped_column(String(128), nullable=False)
    cv2_flag: Mapped[int] = mapped_column(Integer, nullable=False)

    experiments: Mapped[list["Experiment"]] = relationship(
        "Experiment", back_populates="interpolation"
    )


class Experiment(Base):
    __tablename__ = "experiments"
    __table_args__ = (
        CheckConstraint("angle_deg >= -360.0 AND angle_deg <= 360.0", name="ck_exp_angle_range"),
        CheckConstraint("scale_x > 0.0 AND scale_x <= 5.0", name="ck_exp_scale_x_range"),
        CheckConstraint("scale_y > 0.0 AND scale_y <= 5.0", name="ck_exp_scale_y_range"),
        CheckConstraint("shear_x >= -2.0 AND shear_x <= 2.0", name="ck_exp_shear_x_range"),
        CheckConstraint("shear_y >= -2.0 AND shear_y <= 2.0", name="ck_exp_shear_y_range"),
        CheckConstraint("shift_x >= -500.0 AND shift_x <= 500.0", name="ck_exp_shift_x_range"),
        CheckConstraint("shift_y >= -500.0 AND shift_y <= 500.0", name="ck_exp_shift_y_range"),
        Index("ix_experiments_image_id", "image_id"),
        Index("ix_experiments_interpolation_id", "interpolation_id"),
        Index("ix_experiments_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    image_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("images.id", ondelete="CASCADE"),
        nullable=False,
    )
    interpolation_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("interpolation_methods.id", ondelete="RESTRICT"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)

    angle_deg: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    scale_x: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    scale_y: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    shear_x: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    shear_y: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    shift_x: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    shift_y: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    matrix_json: Mapped[str] = mapped_column(Text, nullable=False)
    result_image_path: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    image: Mapped["ImageRecord"] = relationship("ImageRecord", back_populates="experiments")
    interpolation: Mapped["InterpolationMethod"] = relationship(
        "InterpolationMethod", back_populates="experiments"
    )
    metrics: Mapped[Optional["ExperimentMetrics"]] = relationship(
        "ExperimentMetrics",
        back_populates="experiment",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ExperimentMetrics(Base):
    __tablename__ = "experiment_metrics"
    __table_args__ = (
        CheckConstraint("m00 >= 0.0", name="ck_metrics_m00_nonneg"),
        CheckConstraint(
            "err_m00 >= 0.0 AND err_hu1 >= 0.0 AND err_hu2 >= 0.0 AND err_hu3 >= 0.0 "
            "AND err_flusser_i1 >= 0.0 AND err_flusser_i2 >= 0.0",
            name="ck_metrics_errors_nonneg",
        ),
    )

    experiment_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("experiments.id", ondelete="CASCADE"),
        primary_key=True,
    )
    m00: Mapped[float] = mapped_column(Float, nullable=False)
    xc: Mapped[float] = mapped_column(Float, nullable=False)
    yc: Mapped[float] = mapped_column(Float, nullable=False)
    theta: Mapped[float] = mapped_column(Float, nullable=False)
    mu20: Mapped[float] = mapped_column(Float, nullable=False)
    mu02: Mapped[float] = mapped_column(Float, nullable=False)
    mu11: Mapped[float] = mapped_column(Float, nullable=False)
    mu30: Mapped[float] = mapped_column(Float, nullable=False)
    mu03: Mapped[float] = mapped_column(Float, nullable=False)
    hu1: Mapped[float] = mapped_column(Float, nullable=False)
    hu2: Mapped[float] = mapped_column(Float, nullable=False)
    hu3: Mapped[float] = mapped_column(Float, nullable=False)
    flusser_i1: Mapped[float] = mapped_column(Float, nullable=False)
    flusser_i2: Mapped[float] = mapped_column(Float, nullable=False)

    err_m00: Mapped[float] = mapped_column(Float, nullable=False)
    err_hu1: Mapped[float] = mapped_column(Float, nullable=False)
    err_hu2: Mapped[float] = mapped_column(Float, nullable=False)
    err_hu3: Mapped[float] = mapped_column(Float, nullable=False)
    err_flusser_i1: Mapped[float] = mapped_column(Float, nullable=False)
    err_flusser_i2: Mapped[float] = mapped_column(Float, nullable=False)

    experiment: Mapped["Experiment"] = relationship("Experiment", back_populates="metrics")
