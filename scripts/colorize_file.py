from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import cv2


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.colorizer import ColorizeOptions, PhotoColorizer  # noqa: E402


def parse_args():
    parser = argparse.ArgumentParser(description="Batch-friendly old-photo colorization CLI")
    parser.add_argument("input", type=Path, help="input photo")
    parser.add_argument("output", type=Path, help="output image")
    parser.add_argument("--strength", type=float, default=0.92)
    parser.add_argument("--saturation", type=float, default=1.05)
    parser.add_argument("--warmth", type=float, default=0)
    parser.add_argument("--contrast", type=float, default=0.25)
    parser.add_argument("--sharpen", type=float, default=0.30)
    parser.add_argument("--no-denoise", action="store_true")
    return parser.parse_args()


def main():
    args = parse_args()
    image = cv2.imread(str(args.input))
    if image is None:
        raise SystemExit(f"Cannot read image: {args.input}")

    result = PhotoColorizer(ROOT / "models").colorize(
        image,
        ColorizeOptions(
            strength=args.strength,
            saturation=args.saturation,
            warmth=args.warmth,
            denoise=not args.no_denoise,
            contrast=args.contrast,
            sharpen=args.sharpen,
        ),
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(args.output), result.image):
        raise SystemExit(f"Cannot write image: {args.output}")

    print(json.dumps(result.metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
