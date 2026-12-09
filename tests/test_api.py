from io import BytesIO
from pathlib import Path

import cv2
import numpy as np

from app import app


ROOT = Path(__file__).resolve().parents[1]


def test_home_page_is_available():
    client = app.test_client()
    response = client.get("/")

    assert response.status_code == 200
    assert "拾色" in response.get_data(as_text=True)


def test_health_reports_model_available():
    client = app.test_client()
    response = client.get("/api/health")
    payload = response.get_json()

    assert response.status_code == 200
    assert payload["ok"] is True
    assert payload["missing_files"] == []


def test_colorize_requires_image():
    client = app.test_client()
    response = client.post("/api/colorize", data={})

    assert response.status_code == 400
    assert response.get_json()["ok"] is False


def test_invalid_image_is_rejected():
    client = app.test_client()
    response = client.post(
        "/api/colorize",
        data={"image": (BytesIO(b"not-an-image"), "broken.jpg")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert "无法识别" in response.get_json()["error"]


def test_colorize_api_returns_downloadable_result():
    source = cv2.imread(str(ROOT / "samples" / "migrant-mother.jpg"))
    source = cv2.resize(source, (320, 416), interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", source)
    assert ok

    client = app.test_client()
    response = client.post(
        "/api/colorize",
        data={
            "image": (BytesIO(encoded.tobytes()), "demo.jpg"),
            "strength": "90",
            "saturation": "100",
            "denoise": "true",
        },
        content_type="multipart/form-data",
    )
    payload = response.get_json()

    assert response.status_code == 200
    assert payload["ok"] is True
    assert payload["metrics"]["output_width"] == 320
    assert payload["metrics"]["colorfulness_after"] > 0
    assert payload["image_url"].startswith("/outputs/")

    output = client.get(payload["image_url"])
    assert output.status_code == 200
    assert len(output.data) > 1_000
    output.close()

    adjusted = client.post(
        "/api/adjust",
        json={
            "result_id": payload["result_id"],
            "strength": 35,
            "saturation": 60,
            "warmth": -5,
            "contrast": 10,
            "sharpen": 5,
            "denoise": False,
        },
    )
    adjusted_payload = adjusted.get_json()
    assert adjusted.status_code == 200
    assert adjusted_payload["ok"] is True
    assert adjusted_payload["live_preview"] is True
    assert adjusted_payload["result_id"] == payload["result_id"]
    assert adjusted_payload["metrics"]["parameters"]["strength"] == 0.35
    assert adjusted_payload["metrics"]["model_inference_ms"] == 0
    assert (
        adjusted_payload["metrics"]["saturation_percent"]
        < payload["metrics"]["saturation_percent"]
    )

    output_path = ROOT / "var" / "outputs" / Path(payload["image_url"]).name
    output_path.unlink(missing_ok=True)


def test_adjust_rejects_expired_result():
    client = app.test_client()
    response = client.post(
        "/api/adjust",
        json={"result_id": "not-a-real-result", "strength": 90},
    )

    assert response.status_code == 404
    assert response.get_json()["ok"] is False
