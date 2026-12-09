from __future__ import annotations

from pathlib import Path
import re
import shutil


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "_site"
ORT_DIST = ROOT / "node_modules" / "onnxruntime-web" / "dist"


def copy_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def main() -> None:
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    OUTPUT.mkdir(parents=True)

    # Reuse the Flask template while converting its generated URLs to static paths.
    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    html = re.sub(
        r"\{\{\s*url_for\('static',\s*filename='([^']+)'\)\s*\}\}",
        lambda match: f"static/{match.group(1)}",
        html,
    )
    html = html.replace('src="/samples/', 'src="samples/')
    html = html.replace('data-src="/samples/', 'data-src="samples/')
    html = html.replace(
        '<script src="static/js/app.js"></script>',
        '<script type="module" src="static/js/app.js"></script>',
    )
    (OUTPUT / "index.html").write_text(html, encoding="utf-8")
    (OUTPUT / ".nojekyll").write_text("", encoding="utf-8")

    copy_file(ROOT / "static" / "css" / "style.css", OUTPUT / "static" / "css" / "style.css")
    copy_file(ROOT / "static" / "favicon.svg", OUTPUT / "static" / "favicon.svg")
    copy_file(ROOT / "web" / "app.js", OUTPUT / "static" / "js" / "app.js")
    copy_file(ROOT / "web" / "worker.js", OUTPUT / "static" / "js" / "worker.js")

    for image in (ROOT / "samples").glob("*.jpg"):
        copy_file(image, OUTPUT / "samples" / image.name)

    copy_file(
        ROOT / "models" / "siggraph17-fp16.onnx",
        OUTPUT / "models" / "siggraph17-fp16.onnx",
    )

    for runtime_file in ORT_DIST.glob("ort-wasm-*"):
        copy_file(runtime_file, OUTPUT / "onnxruntime" / runtime_file.name)
    copy_file(ORT_DIST / "ort.wasm.min.mjs", OUTPUT / "onnxruntime" / "ort.wasm.min.mjs")

    print(f"GitHub Pages build created at {OUTPUT}")


if __name__ == "__main__":
    main()
