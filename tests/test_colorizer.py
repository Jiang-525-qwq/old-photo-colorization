from pathlib import Path

import cv2
import numpy as np
import pytest

from src.colorizer import ColorizeOptions, PhotoColorizer


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def colorizer():
    instance = PhotoColorizer(ROOT / "models")
    instance.load()
    return instance


@pytest.fixture(scope="session")
def grayscale_portrait():
    image = cv2.imread(str(ROOT / "samples" / "portrait.jpg"))
    return cv2.resize(image, (360, 440), interpolation=cv2.INTER_AREA)


def test_model_files_are_available(colorizer):
    assert colorizer.loaded
    assert colorizer.missing_files == []


def test_colorize_preserves_dimensions_and_adds_color(colorizer, grayscale_portrait):
    result = colorizer.colorize(grayscale_portrait, ColorizeOptions())

    assert result.image.shape == grayscale_portrait.shape
    assert result.image.dtype == np.uint8
    assert result.metrics["colorfulness_after"] > result.metrics["colorfulness_before"]
    assert result.metrics["model_name"] == "Zhang et al. SIGGRAPH'17"


def test_strength_zero_produces_neutral_output(colorizer, grayscale_portrait):
    result = colorizer.colorize(
        grayscale_portrait,
        ColorizeOptions(strength=0, contrast=0, sharpen=0, denoise=False),
    )

    assert result.metrics["saturation_percent"] < 2.0
    assert result.metrics["luminance_mae"] < 1.0


def test_denoise_reduces_high_frequency_noise(colorizer, grayscale_portrait):
    base = colorizer.predict_base(grayscale_portrait)
    without_denoise = colorizer.render(
        base,
        ColorizeOptions(denoise=False, sharpen=0, contrast=0),
    ).image
    with_denoise = colorizer.render(
        base,
        ColorizeOptions(denoise=True, sharpen=0, contrast=0),
    ).image

    def laplacian_variance(image):
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())

    assert base.denoise_level >= 6
    assert laplacian_variance(with_denoise) < laplacian_variance(without_denoise) * 0.9


def test_options_are_clamped():
    options = ColorizeOptions(
        strength=2,
        saturation=5,
        warmth=-999,
        contrast=2,
        sharpen=-1,
    ).normalized()

    assert options.strength == 1.0
    assert options.saturation == 2.0
    assert options.warmth == -30.0
    assert options.contrast == 1.0
    assert options.sharpen == 0.0
