"""构建 GitHub Pages 静态网页演示产物（仅使用 Python 标准库）。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import zipfile


ROOT = Path(__file__).resolve().parent.parent
EXCLUDED_RHYTHM_MODULES = {"glove.py", "glove_input.py"}


def build_web(output_dir: Path | None = None) -> Path:
    out = (ROOT / "dist" / "web") if output_dir is None else Path(output_dir).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)

    web_dir = ROOT / "web"
    shutil.copy2(web_dir / "index.html", out / "index.html")
    shutil.copy2(web_dir / "style.css", out / "style.css")
    shutil.copytree(web_dir / "js", out / "js")
    shutil.copytree(web_dir / "tracks", out / "tracks")

    # 静态素材：仅复制页面需要的字体、贴图与音效
    assets_out = out / "assets"
    assets_out.mkdir(parents=True, exist_ok=True)
    font_src = ROOT / "assets" / "NotoMusic-Regular.ttf"
    if font_src.is_file():
        shutil.copy2(font_src, assets_out / font_src.name)

    hotpot_out = assets_out / "hotpot"
    hotpot_out.mkdir(parents=True, exist_ok=True)
    images: list[str] = []
    for path in sorted((ROOT / "assets" / "hotpot").glob("*.png")):
        shutil.copy2(path, hotpot_out / path.name)
        images.append(f"assets/hotpot/{path.name}")

    sounds_out = assets_out / "sounds"
    sounds_out.mkdir(parents=True, exist_ok=True)
    sounds: list[str] = []
    for path in sorted((ROOT / "assets" / "sounds").glob("*.mp3")):
        shutil.copy2(path, sounds_out / path.name)
        sounds.append(f"assets/sounds/{path.name}")

    config_src = ROOT / "config.toml"
    if config_src.is_file():
        shutil.copy2(config_src, out / "config.toml")

    # 将 Python 代码打包为 app_bundle.zip（供 Pyodide 解压到 /app）
    bundle_path = out / "app_bundle.zip"
    with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for py_file in sorted((ROOT / "rhythm_game").glob("*.py")):
            if py_file.name in EXCLUDED_RHYTHM_MODULES:
                continue
            zf.write(py_file, arcname=f"rhythm_game/{py_file.name}")
        for py_file in sorted((web_dir / "runtime").glob("*.py")):
            zf.write(py_file, arcname=f"web_runtime/{py_file.name}")

    manifest = {
        "images": images,
        "sounds": sounds,
        "fonts": ["assets/NotoMusic-Regular.ttf"] if font_src.is_file() else [],
    }
    (out / "asset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="生成用于 GitHub Pages 的静态网页版《节奏火锅》")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "web", help="构建输出目录")
    args = parser.parse_args()
    out = build_web(args.output)
    print(f"已生成网页版静态文件：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
