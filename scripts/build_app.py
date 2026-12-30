#!/usr/bin/env python3
"""Build standalone, portable macOS `FGO-MAA.app` from `source/`.

Usage (from `source/`):
    venv/bin/python scripts/build_app.py
    venv/bin/python scripts/build_app.py --zip   # also emit a shareable zip bundle
"""

from __future__ import annotations

import argparse
import os
import plistlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


def resolve_codesign_identity(
    requested: str | None = None,
    *,
    env_identity: str | None = None,
) -> tuple[str, str]:
    """Resolve the macOS codesign identity from CLI arg or env var, defaulting to ad-hoc '-'.

    Returns `(sign_arg, human_note)` where `sign_arg` is passed to `codesign --sign`.
    """
    explicit = (
        requested.strip()
        if requested is not None
        else (
            env_identity.strip()
            if env_identity is not None
            else os.environ.get("FGO_MAA_CODESIGN_IDENTITY", "").strip()
        )
    )
    if explicit and explicit != "-":
        return explicit, f"custom identity ({explicit})"
    return "-", "ad-hoc ('-')"


def _codesign_bundle(app_bundle: Path, identity: str) -> None:
    subprocess.run(
        ["codesign", "--force", "--deep", "--sign", identity, str(app_bundle)],
        check=True,
    )


def _source_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _default_output_app(source_root: Path) -> Path:
    if source_root.name == "source":
        return source_root.parent / "FGO-MAA.app"
    return source_root / "dist" / "FGO-MAA.app"


def _compile_vision_ocr(bin_path: Path) -> None:
    src_root = _source_root()
    sys.path.insert(0, str(src_root / "src"))
    from fgo_maa.vision.ocr import VISION_OCR_SOURCE

    bin_path.parent.mkdir(parents=True, exist_ok=True)
    objc_src = bin_path.with_suffix(".m")
    objc_src.write_text(VISION_OCR_SOURCE, encoding="utf-8")
    subprocess.run(
        [
            "clang",
            "-O2",
            "-fobjc-arc",
            "-framework",
            "Foundation",
            "-framework",
            "Vision",
            str(objc_src),
            "-o",
            str(bin_path),
        ],
        check=True,
    )
    bin_path.chmod(0o755)
    objc_src.unlink(missing_ok=True)


def _patch_info_plist(app_bundle: Path) -> None:
    plist_path = app_bundle / "Contents" / "Info.plist"
    with plist_path.open("rb") as fp:
        info = plistlib.load(fp)
    info["CFBundleName"] = "FGO-MAA"
    info["CFBundleDisplayName"] = "FGO-MAA"
    info["CFBundleIdentifier"] = "com.fgomaa.app"
    info["CFBundleShortVersionString"] = "0.1.0"
    info["CFBundleVersion"] = "0.1.0"
    info["NSHighResolutionCapable"] = True
    # No menu bar icon and no persistent Dock icon: opens browser and exits when tab closes.
    info["LSUIElement"] = True
    with plist_path.open("wb") as fp:
        plistlib.dump(info, fp)


def _write_unquarantine_script(path: Path) -> None:
    path.write_text(
        "#!/bin/zsh\n"
        'DIR="$(cd "$(dirname "$0")" && pwd)"\n'
        'APP="$DIR/FGO-MAA.app"\n'
        'if [ ! -d "$APP" ]; then\n'
        '  echo "未在当前目录找到 FGO-MAA.app"\n'
        "  exit 1\n"
        "fi\n"
        'xattr -dr com.apple.quarantine "$APP" 2>/dev/null || true\n'
        'echo "已解除 macOS 隔离标记，正在打开 FGO-MAA..."\n'
        'open "$APP"\n',
        encoding="utf-8",
    )
    path.chmod(0o755)


def _make_share_zip(app_bundle: Path, zip_path: Path) -> None:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    helper = zip_path.parent / "首次使用-解除macOS隔离.command"
    _write_unquarantine_script(helper)
    try:
        subprocess.run(
            [
                "ditto",
                "-c",
                "-k",
                "--sequesterRsrc",
                "--keepParent",
                str(app_bundle),
                str(zip_path),
            ],
            check=True,
        )
        with zipfile.ZipFile(zip_path, "a", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(helper, arcname=helper.name)
    finally:
        helper.unlink(missing_ok=True)


def _default_cache_root(source_root: Path) -> Path:
    if source_root.name == "source":
        return source_root.parent / "dev_env" / "build_cache"
    return source_root / "build_cache"


def build_app(
    *,
    output_app: Path | None = None,
    keep_cache: bool = False,
    make_zip: bool = False,
    sign_identity: str | None = None,
) -> Path:
    src_root = _source_root()
    static_index = src_root / "src" / "fgo_maa" / "web" / "static" / "index.html"
    if not static_index.is_file():
        raise FileNotFoundError(
            f"Compiled WebUI static bundle missing at {static_index}. "
            "Run `cd web && npm install && npm run build` first."
        )

    master_db = src_root / "database" / "master"
    if not (master_db / "servants.json").is_file():
        raise FileNotFoundError(f"Offline Master DB missing at {master_db}")

    base_cache = _default_cache_root(src_root)
    cache_root = base_cache / "pyinstaller"
    dist_dir = cache_root / "dist"
    work_dir = cache_root / "work"
    spec_dir = cache_root / "spec"
    ocr_bin = cache_root / "bin" / "fgo-maa-vision-ocr"

    if cache_root.exists():
        shutil.rmtree(cache_root)
    cache_root.mkdir(parents=True, exist_ok=True)

    print("[1/4] Pre-compiling arm64 Apple Vision OCR helper...")
    _compile_vision_ocr(ocr_bin)

    print("[2/4] Packaging standalone FGO-MAA.app via PyInstaller...")
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        "FGO-MAA",
        "--osx-bundle-identifier",
        "com.fgomaa.app",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
        "--paths",
        str(src_root / "src"),
        "--collect-all",
        "maa",
        "--collect-submodules",
        "uvicorn",
        "--collect-submodules",
        "websockets",
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--add-binary",
        f"{ocr_bin}:bin",
        "--add-data",
        f"{src_root / 'assets'}:assets",
        "--add-data",
        f"{master_db}:database/master",
        "--add-data",
        f"{src_root / 'src' / 'fgo_maa' / 'web' / 'static'}:fgo_maa/web/static",
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "ruff",
        "--exclude-module",
        "PyInstaller",
        str(src_root / "src" / "fgo_maa" / "web" / "desktop.py"),
    ]
    subprocess.run(cmd, cwd=src_root, check=True)

    built_app = dist_dir / "FGO-MAA.app"
    if not built_app.is_dir():
        raise RuntimeError(f"PyInstaller finished without creating {built_app}")

    resolved_sign, sign_note = resolve_codesign_identity(sign_identity)
    print(f"[3/4] Patching Info.plist (LSUIElement=True) and signing [{sign_note}]...")
    _patch_info_plist(built_app)
    _codesign_bundle(built_app, resolved_sign)

    target_app = (output_app or _default_output_app(src_root)).resolve()
    # Safety guard: refuse deleting anything that is not a `.app` bundle or is a protected root.
    if target_app.suffix != ".app" or target_app.name == ".app":
        raise ValueError(f"Refusing non-.app output target: {target_app}")
    protected = {
        Path("/").resolve(),
        Path.home().resolve(),
        src_root.resolve(),
        src_root.resolve().parent,
        (src_root.resolve().parent / "user_data"),
        (src_root.resolve() / "user_data"),
    }
    if target_app in protected or target_app in src_root.resolve().parents:
        raise ValueError(f"Refusing protected output path: {target_app}")
    target_app.parent.mkdir(parents=True, exist_ok=True)
    if target_app.exists():
        if not target_app.is_dir():
            raise ValueError(f"Expected existing target to be a .app directory: {target_app}")
        shutil.rmtree(target_app)
    shutil.move(str(built_app), str(target_app))
    print(f"[4/4] Ready: {target_app}")

    if make_zip:
        zip_path = base_cache / "FGO-MAA-macOS-arm64.zip"
        if resolved_sign != "-":
            # Shareable zip uses ad-hoc signature so other Macs don't reject a local self-signed CA.
            share_stage = cache_root / "share_stage" / "FGO-MAA.app"
            share_stage.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(target_app, share_stage, symlinks=True)
            _codesign_bundle(share_stage, "-")
            _make_share_zip(share_stage, zip_path)
        else:
            _make_share_zip(target_app, zip_path)
        print(f"      Shareable zip: {zip_path}")

    if not keep_cache:
        shutil.rmtree(cache_root, ignore_errors=True)

    return target_app


def main() -> int:
    parser = argparse.ArgumentParser(description="Build standalone portable FGO-MAA.app")
    parser.add_argument("--output", type=Path, default=None, help="Output .app path")
    parser.add_argument("--keep-cache", action="store_true", help="Keep PyInstaller temp files")
    parser.add_argument("--zip", action="store_true", help="Also build shareable macOS zip")
    parser.add_argument(
        "--sign-identity",
        type=str,
        default=None,
        help=(
            "macOS codesign identity (or set env FGO_MAA_CODESIGN_IDENTITY; "
            "defaults to ad-hoc '-')"
        ),
    )
    args = parser.parse_args()
    build_app(
        output_app=args.output,
        keep_cache=args.keep_cache,
        make_zip=args.zip,
        sign_identity=args.sign_identity,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
