from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
import os
from pathlib import Path
from threading import Lock
from time import perf_counter

import cv2
import numpy as np
import onnxruntime as ort


class ModelNotFoundError(RuntimeError):
    """Raised when one or more required model files are missing."""


@dataclass(frozen=True)
class ColorizeOptions:
    """User-controlled parameters for one colorization request."""

    strength: float = 0.92
    saturation: float = 1.05
    warmth: float = 0.0
    denoise: bool = True
    contrast: float = 0.25
    sharpen: float = 0.30

    def normalized(self) -> "ColorizeOptions":
        return ColorizeOptions(
            strength=float(np.clip(self.strength, 0.0, 1.0)),
            saturation=float(np.clip(self.saturation, 0.5, 2.0)),
            warmth=float(np.clip(self.warmth, -30.0, 30.0)),
            denoise=bool(self.denoise),
            contrast=float(np.clip(self.contrast, 0.0, 1.0)),
            sharpen=float(np.clip(self.sharpen, 0.0, 1.0)),
        )


@dataclass(frozen=True)
class ColorizeResult:
    """A colorized image plus measurable output information."""

    image: np.ndarray
    metrics: dict[str, object]
    options: ColorizeOptions


@dataclass(frozen=True)
class ColorizationBase:
    """Reusable model output used for fast live parameter previews."""

    source_l: np.ndarray
    denoised_l: np.ndarray
    ab: np.ndarray
    colorfulness_before: float
    inference_ms: float
    denoise_level: float


class PhotoColorizer:
    """Thread-safe wrapper around Zhang et al.'s SIGGRAPH'17 network."""

    REQUIRED_FILES = ("siggraph17-fp16.onnx",)

    def __init__(self, model_dir: str | Path, input_size: int = 256) -> None:
        self.model_dir = Path(model_dir)
        self.input_size = input_size
        self._load_lock = Lock()
        self._inference_lock = Lock()
        self._denoise_executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="photo-denoise",
        )
        self._session: ort.InferenceSession | None = None
        self._input_name: str | None = None

    @property
    def loaded(self) -> bool:
        return self._session is not None and self._input_name is not None

    @property
    def missing_files(self) -> list[str]:
        return [name for name in self.REQUIRED_FILES if not (self.model_dir / name).is_file()]

    def load(self) -> None:
        """Load the network once. Safe to call concurrently."""

        if self.loaded:
            return

        with self._load_lock:
            if self.loaded:
                return

            missing = self.missing_files
            if missing:
                names = ", ".join(missing)
                raise ModelNotFoundError(f"缺少模型文件：{names}")

            session_options = ort.SessionOptions()
            session_options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            session_options.intra_op_num_threads = max(1, min(8, os.cpu_count() or 2))
            session = ort.InferenceSession(
                str(self.model_dir / "siggraph17-fp16.onnx"),
                sess_options=session_options,
                providers=["CPUExecutionProvider"],
            )
            self._session = session
            self._input_name = session.get_inputs()[0].name
            warmup = np.full((self.input_size, self.input_size), 128, dtype=np.uint8)
            with self._inference_lock:
                self._predict_ab(warmup)

    def colorize(
        self,
        image_bgr: np.ndarray,
        options: ColorizeOptions | None = None,
    ) -> ColorizeResult:
        base = self.predict_base(image_bgr)
        return self.render(base, options, inference_ms=base.inference_ms)

    def predict_base(self, image_bgr: np.ndarray) -> ColorizationBase:
        """Run the neural network and cache data needed for fast re-rendering."""

        if image_bgr is None or image_bgr.size == 0:
            raise ValueError("输入图像为空")
        if image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
            raise ValueError("输入图像必须是三通道 BGR 图像")

        self.load()
        source_lab = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2LAB)
        source_l = source_lab[:, :, 0].copy()
        denoise_future = self._denoise_executor.submit(_denoise_luminance, source_l)

        started = perf_counter()
        with self._inference_lock:
            ab = self._predict_ab(source_l)
        inference_ms = (perf_counter() - started) * 1000
        denoised_l, denoise_level = denoise_future.result()

        return ColorizationBase(
            source_l=source_l,
            denoised_l=denoised_l,
            ab=ab,
            colorfulness_before=_colorfulness(image_bgr),
            inference_ms=inference_ms,
            denoise_level=denoise_level,
        )

    def render(
        self,
        base: ColorizationBase,
        options: ColorizeOptions | None = None,
        *,
        inference_ms: float = 0.0,
    ) -> ColorizeResult:
        """Apply adjustable photo controls without rerunning the network."""

        opts = (options or ColorizeOptions()).normalized()
        source_l = base.source_l
        height, width = source_l.shape[:2]
        started = perf_counter()
        work_l = base.denoised_l if opts.denoise else source_l

        contrast_l = work_l
        if opts.contrast > 0:
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(work_l)
            contrast_l = cv2.addWeighted(
                work_l,
                1.0 - opts.contrast,
                enhanced,
                opts.contrast,
                0,
            )

        warm_delta = opts.warmth * 0.25
        signal = base.ab.astype(np.float32, copy=True)
        signal[:, :, 0] += warm_delta * 0.55
        signal[:, :, 1] += warm_delta
        signal *= opts.saturation * opts.strength

        lab_output = np.dstack(
            (
                contrast_l.astype(np.float32) * (100.0 / 255.0),
                signal[:, :, 0],
                signal[:, :, 1],
            )
        )
        output = cv2.cvtColor(lab_output, cv2.COLOR_LAB2BGR)
        # OpenCV's float LAB conversion returns normalized channel values.
        output = np.clip(output * 255.0, 0, 255).astype(np.uint8)

        if opts.sharpen > 0:
            blurred = cv2.GaussianBlur(output, (0, 0), sigmaX=1.2)
            output = cv2.addWeighted(
                output,
                1.0 + opts.sharpen * 1.8,
                blurred,
                -opts.sharpen * 1.8,
                0,
            )

        elapsed_ms = (perf_counter() - started) * 1000
        output_l = cv2.cvtColor(output, cv2.COLOR_BGR2LAB)[:, :, 0]
        metrics: dict[str, object] = {
            "processing_ms": round(elapsed_ms),
            "postprocess_ms": round(elapsed_ms),
            "model_inference_ms": round(inference_ms),
            "input_width": width,
            "input_height": height,
            "output_width": width,
            "output_height": height,
            "megapixels": round(width * height / 1_000_000, 2),
            "model_input_size": self.input_size,
            "model_name": "Zhang et al. SIGGRAPH'17",
            "colorfulness_before": round(base.colorfulness_before, 1),
            "colorfulness_after": round(_colorfulness(output), 1),
            "saturation_percent": round(_mean_saturation(output), 1),
            "luminance_mae": round(float(np.mean(np.abs(output_l.astype(np.float32) - source_l))), 2),
            "denoise_level": round(base.denoise_level, 1) if opts.denoise else 0.0,
            "parameters": asdict(opts),
        }

        return ColorizeResult(image=output, metrics=metrics, options=opts)

    def _predict_ab(self, lightness: np.ndarray) -> np.ndarray:
        """Predict full-size Lab a/b channels with the model's 256 px input."""

        if self._session is None or self._input_name is None:
            raise RuntimeError("模型尚未加载")

        height, width = lightness.shape[:2]
        size = self.input_size
        lightness_float = lightness.astype(np.float32) * (100.0 / 255.0)
        resized = cv2.resize(
            lightness_float,
            (size, size),
            interpolation=cv2.INTER_AREA if max(height, width) > size else cv2.INTER_CUBIC,
        )
        model_input = resized[None, None, :, :]
        prediction = self._session.run(
            None,
            {self._input_name: model_input},
        )[0][0].transpose((1, 2, 0))

        return cv2.resize(
            prediction,
            (width, height),
            interpolation=cv2.INTER_CUBIC,
        )


def _colorfulness(image_bgr: np.ndarray) -> float:
    height, width = image_bgr.shape[:2]
    scale = min(1.0, 512.0 / max(height, width))
    if scale < 1.0:
        image_bgr = cv2.resize(
            image_bgr,
            (max(1, round(width * scale)), max(1, round(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
    b, g, r = cv2.split(image_bgr.astype(np.float32))
    rg = r - g
    yb = 0.5 * (r + g) - b
    return float(
        np.sqrt(rg.std() ** 2 + yb.std() ** 2)
        + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2)
    )


def _denoise_luminance(lightness: np.ndarray) -> tuple[np.ndarray, float]:
    """Estimate grain level and denoise while preserving strong edges."""

    height, width = lightness.shape
    scale = min(1.0, 800.0 / max(height, width))
    sample = cv2.resize(
        lightness,
        (max(1, round(width * scale)), max(1, round(height * scale))),
        interpolation=cv2.INTER_AREA,
    )
    laplacian = cv2.Laplacian(sample, cv2.CV_32F)
    median = float(np.median(laplacian))
    mad = float(np.median(np.abs(laplacian - median)))
    strength = float(np.clip(mad * 1.5, 6.0, 12.0))
    denoise_scale = min(1.0, 1000.0 / max(height, width))
    denoise_input = lightness
    if denoise_scale < 1.0:
        denoise_input = cv2.resize(
            lightness,
            (
                max(1, round(width * denoise_scale)),
                max(1, round(height * denoise_scale)),
            ),
            interpolation=cv2.INTER_AREA,
        )
    denoised = cv2.fastNlMeansDenoising(
        denoise_input,
        None,
        h=strength,
        templateWindowSize=7,
        searchWindowSize=21,
    )
    if denoised.shape != lightness.shape:
        denoised = cv2.resize(
            denoised,
            (width, height),
            interpolation=cv2.INTER_CUBIC,
        )
    return denoised, strength


def _mean_saturation(image_bgr: np.ndarray) -> float:
    hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
    return float(hsv[:, :, 1].mean() / 255.0 * 100.0)
