"""
Pydantic v2 DTO-схеми запитів і відповідей REST API.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


InterpolationCode = Literal["NEAREST", "LINEAR", "CUBIC", "LANCZOS4"]


class MomentsDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    m00: float
    xc: float
    yc: float
    theta: float
    mu20: float
    mu02: float
    mu11: float
    mu30: float
    mu03: float
    hu1: float
    hu2: float
    hu3: float
    flusser_i1: float
    flusser_i2: float


class InterpolationMethodDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    title_uk: str
    cv2_flag: int


class ImageResponseDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    source_type: Literal["preset", "uploaded"]
    preset_key: Optional[str] = None
    width: int
    height: int
    file_url: str
    overlay_url: str
    created_at: datetime
    baseline_moments: MomentsDTO


class AffineParamsRequest(BaseModel):
    image_id: int = Field(..., gt=0, description="ID вихідного зображення з таблиці images")
    interpolation_code: InterpolationCode = Field(
        default="CUBIC", description="Код методу інтерполяції пікселів"
    )
    angle_deg: float = Field(default=0.0, ge=-180.0, le=180.0, description="Кут повороту θ у градусах")
    scale_x: float = Field(default=1.0, ge=0.2, le=2.5, description="Масштаб по осі X")
    scale_y: float = Field(default=1.0, ge=0.2, le=2.5, description="Масштаб по осі Y")
    shear_x: float = Field(default=0.0, ge=-1.0, le=1.0, description="Горизонтальний скіс shear_x")
    shear_y: float = Field(default=0.0, ge=-1.0, le=1.0, description="Вертикальний скіс shear_y")
    shift_x: float = Field(default=0.0, ge=-160.0, le=160.0, description="Зсув по X у пікселях")
    shift_y: float = Field(default=0.0, ge=-160.0, le=160.0, description="Зсув по Y у пікселях")


class ExperimentCreateRequest(AffineParamsRequest):
    title: str = Field(
        default="Афінний експеримент",
        min_length=1,
        max_length=255,
        description="Назва експерименту для журналу БД",
    )
    description: Optional[str] = Field(
        default=None, max_length=1000, description="Додатковий опис або примітка"
    )


class ExperimentUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=1000)


class PreviewResponseDTO(BaseModel):
    image_id: int
    interpolation_code: str
    matrix_3x3: list[list[float]]
    jacobian_det: float
    original_moments: MomentsDTO
    transformed_moments: MomentsDTO
    relative_errors_pct: dict[str, float]
    transformed_overlay_base64: str
    transformed_raw_base64: str


class ExperimentMetricsDTO(MomentsDTO):
    err_m00: float
    err_hu1: float
    err_hu2: float
    err_hu3: float
    err_flusser_i1: float
    err_flusser_i2: float


class ExperimentResponseDTO(BaseModel):
    id: int
    image_id: int
    image_name: str
    interpolation_code: str
    interpolation_title_uk: str
    title: str
    description: Optional[str] = None
    angle_deg: float
    scale_x: float
    scale_y: float
    shear_x: float
    shear_y: float
    shift_x: float
    shift_y: float
    matrix_3x3: list[list[float]]
    jacobian_det: float
    result_image_url: str
    created_at: datetime
    baseline_moments: MomentsDTO
    metrics: ExperimentMetricsDTO
    relative_errors_pct: dict[str, float]


class PaginatedExperimentsDTO(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[ExperimentResponseDTO]


class InterpolationAnalyticsRowDTO(BaseModel):
    interpolation_code: str
    interpolation_title_uk: str
    experiments_count: int
    avg_err_m00: float
    max_err_m00: float
    avg_err_hu1: float
    max_err_hu1: float
    avg_err_hu2: float
    max_err_hu2: float
    avg_err_flusser_i1: float
    max_err_flusser_i1: float
    avg_err_flusser_i2: float
    max_err_flusser_i2: float


class AnalyticsSummaryDTO(BaseModel):
    total_experiments: int
    total_images: int
    by_interpolation: list[InterpolationAnalyticsRowDTO]


class SweepRequestDTO(BaseModel):
    image_id: int = Field(..., gt=0)
    parameter: Literal["shear_x", "angle_deg", "scale_x"] = Field(default="shear_x")
    start: float = Field(default=0.0)
    stop: float = Field(default=0.5)
    steps: int = Field(default=11, ge=2, le=41)
    interpolation_codes: list[InterpolationCode] = Field(
        default_factory=lambda: ["NEAREST", "LINEAR", "CUBIC", "LANCZOS4"]
    )


class SweepSeriesDTO(BaseModel):
    interpolation_code: str
    interpolation_title_uk: str
    err_m00: list[float]
    err_hu1: list[float]
    err_hu2: list[float]
    err_hu3: list[float]
    err_flusser_i1: list[float]
    err_flusser_i2: list[float]


class SweepResponseDTO(BaseModel):
    image_id: int
    image_name: str
    parameter: str
    x_values: list[float]
    series: list[SweepSeriesDTO]


class HealthResponseDTO(BaseModel):
    status: str
    database: str
    dialect: str
    images_count: int
    experiments_count: int
