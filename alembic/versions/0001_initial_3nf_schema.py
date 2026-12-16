"""Initial 3NF schema for images, baseline moments, interpolation methods, experiments, and metrics.

Revision ID: 0001_initial_3nf
Revises: None
Create Date: 2026-12-11
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_3nf"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "images",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("preset_key", sa.String(length=64), nullable=True),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("file_path", sa.String(length=512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("source_type IN ('preset', 'uploaded')", name="ck_images_source_type"),
        sa.CheckConstraint("width > 0 AND height > 0", name="ck_images_positive_dimensions"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("preset_key"),
    )
    op.create_index("ix_images_source_type", "images", ["source_type"], unique=False)
    op.create_index("ix_images_created_at", "images", ["created_at"], unique=False)

    op.create_table(
        "interpolation_methods",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("title_uk", sa.String(length=128), nullable=False),
        sa.Column("cv2_flag", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "code IN ('NEAREST', 'LINEAR', 'CUBIC', 'LANCZOS4')",
            name="ck_interp_valid_code",
        ),
        sa.CheckConstraint("cv2_flag >= 0", name="ck_interp_cv2_flag_nonneg"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("ix_interpolation_methods_code", "interpolation_methods", ["code"], unique=True)

    op.create_table(
        "image_baseline_moments",
        sa.Column("image_id", sa.Integer(), nullable=False),
        sa.Column("m00", sa.Float(), nullable=False),
        sa.Column("xc", sa.Float(), nullable=False),
        sa.Column("yc", sa.Float(), nullable=False),
        sa.Column("theta", sa.Float(), nullable=False),
        sa.Column("mu20", sa.Float(), nullable=False),
        sa.Column("mu02", sa.Float(), nullable=False),
        sa.Column("mu11", sa.Float(), nullable=False),
        sa.Column("mu30", sa.Float(), nullable=False),
        sa.Column("mu03", sa.Float(), nullable=False),
        sa.Column("hu1", sa.Float(), nullable=False),
        sa.Column("hu2", sa.Float(), nullable=False),
        sa.Column("hu3", sa.Float(), nullable=False),
        sa.Column("flusser_i1", sa.Float(), nullable=False),
        sa.Column("flusser_i2", sa.Float(), nullable=False),
        sa.CheckConstraint("m00 >= 0.0", name="ck_baseline_m00_nonneg"),
        sa.ForeignKeyConstraint(["image_id"], ["images.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("image_id"),
    )

    op.create_table(
        "experiments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("image_id", sa.Integer(), nullable=False),
        sa.Column("interpolation_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("angle_deg", sa.Float(), nullable=False),
        sa.Column("scale_x", sa.Float(), nullable=False),
        sa.Column("scale_y", sa.Float(), nullable=False),
        sa.Column("shear_x", sa.Float(), nullable=False),
        sa.Column("shear_y", sa.Float(), nullable=False),
        sa.Column("shift_x", sa.Float(), nullable=False),
        sa.Column("shift_y", sa.Float(), nullable=False),
        sa.Column("matrix_json", sa.Text(), nullable=False),
        sa.Column("result_image_path", sa.String(length=512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("angle_deg >= -360.0 AND angle_deg <= 360.0", name="ck_exp_angle_range"),
        sa.CheckConstraint("scale_x > 0.0 AND scale_x <= 5.0", name="ck_exp_scale_x_range"),
        sa.CheckConstraint("scale_y > 0.0 AND scale_y <= 5.0", name="ck_exp_scale_y_range"),
        sa.CheckConstraint("shear_x >= -2.0 AND shear_x <= 2.0", name="ck_exp_shear_x_range"),
        sa.CheckConstraint("shear_y >= -2.0 AND shear_y <= 2.0", name="ck_exp_shear_y_range"),
        sa.CheckConstraint("shift_x >= -500.0 AND shift_x <= 500.0", name="ck_exp_shift_x_range"),
        sa.CheckConstraint("shift_y >= -500.0 AND shift_y <= 500.0", name="ck_exp_shift_y_range"),
        sa.ForeignKeyConstraint(["image_id"], ["images.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["interpolation_id"], ["interpolation_methods.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_experiments_image_id", "experiments", ["image_id"], unique=False)
    op.create_index(
        "ix_experiments_interpolation_id", "experiments", ["interpolation_id"], unique=False
    )
    op.create_index("ix_experiments_created_at", "experiments", ["created_at"], unique=False)

    op.create_table(
        "experiment_metrics",
        sa.Column("experiment_id", sa.Integer(), nullable=False),
        sa.Column("m00", sa.Float(), nullable=False),
        sa.Column("xc", sa.Float(), nullable=False),
        sa.Column("yc", sa.Float(), nullable=False),
        sa.Column("theta", sa.Float(), nullable=False),
        sa.Column("mu20", sa.Float(), nullable=False),
        sa.Column("mu02", sa.Float(), nullable=False),
        sa.Column("mu11", sa.Float(), nullable=False),
        sa.Column("mu30", sa.Float(), nullable=False),
        sa.Column("mu03", sa.Float(), nullable=False),
        sa.Column("hu1", sa.Float(), nullable=False),
        sa.Column("hu2", sa.Float(), nullable=False),
        sa.Column("hu3", sa.Float(), nullable=False),
        sa.Column("flusser_i1", sa.Float(), nullable=False),
        sa.Column("flusser_i2", sa.Float(), nullable=False),
        sa.Column("err_m00", sa.Float(), nullable=False),
        sa.Column("err_hu1", sa.Float(), nullable=False),
        sa.Column("err_hu2", sa.Float(), nullable=False),
        sa.Column("err_hu3", sa.Float(), nullable=False),
        sa.Column("err_flusser_i1", sa.Float(), nullable=False),
        sa.Column("err_flusser_i2", sa.Float(), nullable=False),
        sa.CheckConstraint("m00 >= 0.0", name="ck_metrics_m00_nonneg"),
        sa.CheckConstraint(
            "err_m00 >= 0.0 AND err_hu1 >= 0.0 AND err_hu2 >= 0.0 AND err_hu3 >= 0.0 "
            "AND err_flusser_i1 >= 0.0 AND err_flusser_i2 >= 0.0",
            name="ck_metrics_errors_nonneg",
        ),
        sa.ForeignKeyConstraint(["experiment_id"], ["experiments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("experiment_id"),
    )


def downgrade() -> None:
    op.drop_table("experiment_metrics")
    op.drop_index("ix_experiments_created_at", table_name="experiments")
    op.drop_index("ix_experiments_interpolation_id", table_name="experiments")
    op.drop_index("ix_experiments_image_id", table_name="experiments")
    op.drop_table("experiments")
    op.drop_table("image_baseline_moments")
    op.drop_index("ix_interpolation_methods_code", table_name="interpolation_methods")
    op.drop_table("interpolation_methods")
    op.drop_index("ix_images_created_at", table_name="images")
    op.drop_index("ix_images_source_type", table_name="images")
    op.drop_table("images")
