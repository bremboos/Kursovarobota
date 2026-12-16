"""
Інтеграційні тести REST API та реляційної бази даних у 3НФ (FastAPI TestClient + SQLite).
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import sessionmaker

from app.database import Base, build_engine, get_db
from app.main import app
from app.models import Experiment, ExperimentMetrics, ImageBaselineMoments
from app.services.seed import seed_database


@pytest.fixture()
def client_and_session(tmp_path: Path):
    db_file = tmp_path / "test_affine_3nf.db"
    test_engine = build_engine(f"sqlite:///{db_file}")
    TestingSessionLocal = sessionmaker(
        bind=test_engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    Base.metadata.create_all(bind=test_engine)

    with TestingSessionLocal() as db:
        seed_database(db)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client, TestingSessionLocal
    app.dependency_overrides.clear()
    test_engine.dispose()


def _make_sample_png_bytes() -> bytes:
    arr = np.full((220, 260), 245, dtype=np.uint8)
    arr[50:170, 60:190] = 30
    arr[70:110, 190:225] = 55  # Асиметричний виступ
    buf = io.BytesIO()
    Image.fromarray(arr, mode="L").save(buf, format="PNG")
    return buf.getvalue()


def test_health_and_spa_index(client_and_session) -> None:
    client, _ = client_and_session
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["dialect"] == "sqlite"
    assert body["images_count"] == 2
    assert body["experiments_count"] == 0

    html_res = client.get("/")
    assert html_res.status_code == 200
    assert "Лабораторія перетворень" in html_res.text


def test_list_images_and_interpolations(client_and_session) -> None:
    client, _ = client_and_session
    imgs = client.get("/api/images").json()
    assert len(imgs) == 2
    assert imgs[0]["source_type"] == "preset"
    assert imgs[0]["baseline_moments"]["m00"] > 0

    interps = client.get("/api/interpolations").json()
    codes = [row["code"] for row in interps]
    assert codes == ["NEAREST", "LINEAR", "CUBIC", "LANCZOS4"]


def test_preview_does_not_persist_to_db(client_and_session) -> None:
    client, _ = client_and_session
    imgs = client.get("/api/images").json()
    suv_id = imgs[0]["id"]

    res = client.post(
        "/api/experiments/preview",
        json={
            "image_id": suv_id,
            "interpolation_code": "CUBIC",
            "angle_deg": 35.0,
            "scale_x": 0.8,
            "scale_y": 0.8,
            "shear_x": 0.0,
            "shear_y": 0.0,
            "shift_x": 0.0,
            "shift_y": 0.0,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["transformed_overlay_base64"].startswith("data:image/png;base64,")
    assert len(data["matrix_3x3"]) == 3
    assert data["relative_errors_pct"]["hu1"] < 2.0
    assert data["relative_errors_pct"]["flusser_i1"] < 2.0

    # Перевіряємо, що в БД нічого не записалося
    assert client.get("/api/experiments").json()["total"] == 0


def test_experiment_crud_csv_and_analytics(client_and_session) -> None:
    client, _ = client_and_session
    suv_id = client.get("/api/images").json()[0]["id"]

    # 1. Створення експерименту (201 Created)
    create_res = client.post(
        "/api/experiments",
        json={
            "image_id": suv_id,
            "interpolation_code": "CUBIC",
            "title": "Тест скосу 0.30",
            "description": "Початковий опис",
            "angle_deg": 0.0,
            "scale_x": 1.0,
            "scale_y": 1.0,
            "shear_x": 0.30,
            "shear_y": 0.0,
            "shift_x": 0.0,
            "shift_y": 0.0,
        },
    )
    assert create_res.status_code == 201
    exp = create_res.json()
    exp_id = exp["id"]
    assert exp["metrics"]["err_flusser_i1"] < 2.0
    assert exp["metrics"]["err_hu2"] > 10.0

    # 2. Фільтрація списку експериментів
    list_cubic = client.get("/api/experiments?interpolation_code=CUBIC").json()
    assert list_cubic["total"] == 1
    list_nearest = client.get("/api/experiments?interpolation_code=NEAREST").json()
    assert list_nearest["total"] == 0

    # 3. Оновлення назви та опису (PATCH)
    patch_res = client.patch(
        f"/api/experiments/{exp_id}",
        json={"title": "Оновлена назва скосу", "description": "Нова примітка"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["title"] == "Оновлена назва скосу"
    assert patch_res.json()["description"] == "Нова примітка"

    # 4. Експорт у CSV
    csv_res = client.get("/api/experiments/export/csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "Оновлена назва скосу" in csv_res.content.decode("utf-8-sig")

    # 5. Аналітика GROUP BY та Sweep
    summary_res = client.get("/api/analytics/summary")
    assert summary_res.status_code == 200
    summary = summary_res.json()
    assert summary["total_experiments"] == 1
    cubic_row = next(r for r in summary["by_interpolation"] if r["interpolation_code"] == "CUBIC")
    assert cubic_row["experiments_count"] == 1
    assert cubic_row["avg_err_hu2"] > 10.0

    sweep_res = client.post(
        "/api/analytics/sweep",
        json={
            "image_id": suv_id,
            "parameter": "shear_x",
            "start": 0.0,
            "stop": 0.4,
            "steps": 5,
            "interpolation_codes": ["NEAREST", "CUBIC"],
        },
    )
    assert sweep_res.status_code == 200
    sweep = sweep_res.json()
    assert len(sweep["x_values"]) == 5
    assert len(sweep["series"]) == 2

    # 6. Видалення експерименту (204 No Content)
    del_res = client.delete(f"/api/experiments/{exp_id}")
    assert del_res.status_code == 204
    assert client.get("/api/experiments").json()["total"] == 0


def test_upload_image_and_3nf_cascade_delete(client_and_session) -> None:
    client, session_factory = client_and_session

    # Захист вбудованого пресета від видалення
    preset_id = client.get("/api/images").json()[0]["id"]
    assert client.delete(f"/api/images/{preset_id}").status_code == 400

    # Завантаження нового фото (201 Created)
    png_bytes = _make_sample_png_bytes()
    up_res = client.post(
        "/api/images/upload",
        files={"file": ("test_part.png", png_bytes, "image/png")},
        data={"name": "Тестова деталь", "bg_threshold": "25"},
    )
    assert up_res.status_code == 201
    uploaded_id = up_res.json()["id"]
    assert up_res.json()["source_type"] == "uploaded"

    # Додаємо експеримент до завантаженого фото
    exp_res = client.post(
        "/api/experiments",
        json={
            "image_id": uploaded_id,
            "interpolation_code": "LINEAR",
            "title": "Експеримент для каскадного видалення",
            "angle_deg": 20.0,
        },
    )
    assert exp_res.status_code == 201
    exp_id = exp_res.json()["id"]

    # Видаляємо зображення — ON DELETE CASCADE має очистити baseline_moments, experiments та experiment_metrics
    del_img_res = client.delete(f"/api/images/{uploaded_id}")
    assert del_img_res.status_code == 204

    with session_factory() as db:
        assert db.get(ImageBaselineMoments, uploaded_id) is None
        assert db.get(Experiment, exp_id) is None
        assert db.get(ExperimentMetrics, exp_id) is None
