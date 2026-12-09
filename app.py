from __future__ import annotations

from collections import OrderedDict
from io import BytesIO
import os
from pathlib import Path
from threading import Lock
import time
from time import perf_counter
from uuid import uuid4

import cv2
from flask import Flask, jsonify, render_template, request, send_from_directory
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from src.colorizer import ColorizationBase, ColorizeOptions, ModelNotFoundError, PhotoColorizer


BASE_DIR = Path(__file__).resolve().parent
MODEL_DIR = BASE_DIR / "models"
OUTPUT_DIR = BASE_DIR / "var" / "outputs"
SAMPLE_DIR = BASE_DIR / "samples"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_IMAGE_SIDE = 4096
Image.MAX_IMAGE_PIXELS = 30_000_000

app = Flask(__name__)
app.config.update(
    MAX_CONTENT_LENGTH=MAX_UPLOAD_BYTES,
    JSON_AS_ASCII=False,
)

colorizer = PhotoColorizer(MODEL_DIR)
BASE_CACHE_LIMIT = 6
base_cache: OrderedDict[str, tuple[ColorizationBase, Lock, str]] = OrderedDict()
base_cache_lock = Lock()


def _decode_image(raw: bytes) -> np.ndarray:
    if not raw:
        raise ValueError("没有收到图片数据")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("图片不能超过 20 MB")

    try:
        with Image.open(BytesIO(raw)) as source:
            image = ImageOps.exif_transpose(source)
            image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)
            if image.mode in {"RGBA", "LA"}:
                background = Image.new("RGB", image.size, "white")
                alpha = image.getchannel("A")
                background.paste(image.convert("RGB"), mask=alpha)
                image = background
            else:
                image = image.convert("RGB")
            rgb = np.asarray(image, dtype=np.uint8)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("无法识别该图片，请使用 JPG、PNG、WebP 或 BMP 格式") from exc

    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def _number(form, key: str, default: float) -> float:
    try:
        return float(form.get(key, default))
    except (TypeError, ValueError):
        return default


def _parse_options(form) -> ColorizeOptions:
    denoise = form.get("denoise", "true")
    if isinstance(denoise, str):
        denoise = denoise.lower() not in {"false", "0", "off"}
    else:
        denoise = bool(denoise)
    return ColorizeOptions(
        strength=_number(form, "strength", 92) / 100.0,
        saturation=_number(form, "saturation", 105) / 100.0,
        warmth=_number(form, "warmth", 0),
        denoise=denoise,
        contrast=_number(form, "contrast", 25) / 100.0,
        sharpen=_number(form, "sharpen", 30) / 100.0,
    ).normalized()


def _cleanup_outputs(max_age_seconds: int = 7200, keep: int = 80) -> None:
    now = time.time()
    files = sorted(
        [*OUTPUT_DIR.glob("*.jpg"), *OUTPUT_DIR.glob("*.png"), *OUTPUT_DIR.glob("*.webp")],
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    for index, path in enumerate(files):
        try:
            expired = now - path.stat().st_mtime > max_age_seconds
            if expired or index >= keep:
                path.unlink(missing_ok=True)
        except OSError:
            continue


def _store_base(result_id: str, base: ColorizationBase, download_name: str) -> None:
    with base_cache_lock:
        base_cache[result_id] = (base, Lock(), download_name)
        base_cache.move_to_end(result_id)
        while len(base_cache) > BASE_CACHE_LIMIT:
            base_cache.popitem(last=False)


def _get_base(result_id: str):
    with base_cache_lock:
        item = base_cache.get(result_id)
        if item is None:
            return None
        base_cache.move_to_end(result_id)
        return item


def _write_result(result, result_id: str) -> str:
    encoded, buffer = cv2.imencode(
        ".jpg",
        result.image,
        [cv2.IMWRITE_JPEG_QUALITY, 94],
    )
    if not encoded:
        raise ValueError("结果编码失败")
    (OUTPUT_DIR / f"{result_id}.jpg").write_bytes(buffer.tobytes())
    return f"/outputs/{result_id}.jpg"


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify(
        {
            "ok": not colorizer.missing_files,
            "model_loaded": colorizer.loaded,
            "missing_files": colorizer.missing_files,
            "version": "1.1.0",
        }
    )


@app.get("/api/samples")
def sample_list():
    items = [
        {
            "id": "portrait",
            "name": "人物肖像",
            "description": "面部与衣物细节",
            "url": "/samples/portrait.jpg",
        },
        {
            "id": "migrant-mother",
            "name": "时代纪实",
            "description": "人物与自然环境",
            "url": "/samples/migrant-mother.jpg",
        },
        {
            "id": "peking-street",
            "name": "城市街景",
            "description": "建筑与人物群像",
            "url": "/samples/peking-street.jpg",
        },
    ]
    return jsonify(
        {
            "items": [
                item
                for item in items
                if (SAMPLE_DIR / Path(item["url"]).name).is_file()
            ]
        }
    )


@app.get("/samples/<path:filename>")
def serve_sample(filename: str):
    return send_from_directory(SAMPLE_DIR, filename, max_age=86400)


@app.post("/api/colorize")
def colorize_image():
    request_started = perf_counter()
    _cleanup_outputs()
    upload = request.files.get("image")
    if upload is None:
        return jsonify({"ok": False, "error": "请先选择一张老照片"}), 400

    try:
        image = _decode_image(upload.read())
        options = _parse_options(request.form)
        base = colorizer.predict_base(image)
        result = colorizer.render(base, options, inference_ms=base.inference_ms)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except ModelNotFoundError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 503
    except Exception as exc:
        app.logger.exception("Colorization failed")
        return jsonify({"ok": False, "error": f"处理失败：{exc}"}), 500

    result_id = uuid4().hex
    original_name = Path(upload.filename or "old-photo").stem
    safe_stem = "".join(ch for ch in original_name if ch.isalnum() or ch in "-_ ").strip()
    safe_stem = safe_stem[:40] or "old-photo"
    download_name = f"{safe_stem}-colorized.jpg"
    image_url = _write_result(result, result_id)
    _store_base(result_id, base, download_name)
    metrics = dict(result.metrics)
    metrics["processing_ms"] = round((perf_counter() - request_started) * 1000)

    return jsonify(
        {
            "ok": True,
            "result_id": result_id,
            "image_url": image_url,
            "download_name": download_name,
            "metrics": metrics,
            "live_adjustable": True,
        }
    )


@app.post("/api/adjust")
def adjust_result():
    request_started = perf_counter()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "参数格式无效"}), 400

    result_id = str(payload.get("result_id", ""))
    cached = _get_base(result_id)
    if cached is None:
        return jsonify({"ok": False, "error": "预览已过期，请重新上色"}), 404

    base, render_lock, download_name = cached
    try:
        options = _parse_options(payload)
        with render_lock:
            result = colorizer.render(base, options, inference_ms=0)
            image_url = _write_result(result, result_id)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:
        app.logger.exception("Live preview failed")
        return jsonify({"ok": False, "error": f"预览更新失败：{exc}"}), 500

    metrics = dict(result.metrics)
    metrics["processing_ms"] = round((perf_counter() - request_started) * 1000)

    return jsonify(
        {
            "ok": True,
            "result_id": result_id,
            "image_url": image_url,
            "download_name": download_name,
            "metrics": metrics,
            "live_preview": True,
        }
    )


@app.get("/outputs/<path:filename>")
def serve_output(filename: str):
    response = send_from_directory(OUTPUT_DIR, filename, max_age=1800)
    response.headers["Cache-Control"] = "private, max-age=1800"
    return response


@app.errorhandler(413)
def request_too_large(_):
    return jsonify({"ok": False, "error": "图片不能超过 20 MB"}), 413


if __name__ == "__main__":
    colorizer.load()
    app.run(
        host=os.getenv("APP_HOST", "127.0.0.1"),
        port=int(os.getenv("APP_PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "0") == "1",
    )
