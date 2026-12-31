"""Cross-platform build script for portable ClashBench releases (PyInstaller + Mihomo)."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

from clashbench import __version__

PROJECT_ROOT = Path(__file__).resolve().parent
DIST_DIR = PROJECT_ROOT / "dist"
BUILD_DIR = PROJECT_ROOT / "build"

MIHOMO_LATEST_API = "https://api.github.com/repos/MetaCubeX/mihomo/releases/latest"

HIDDEN_IMPORTS = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "anyio._backends._asyncio",
    "socksio",
    "httpcore",
    "h11",
    "yaml",
]

EXCLUDES = [
    "pytest",
    "_pytest",
    "tkinter",
    "matplotlib",
    "numpy",
    "PIL",
]


def _platform_tag() -> tuple[str, str]:
    sys_name = platform.system().lower()
    os_tag = {"windows": "windows", "darwin": "macos", "linux": "linux"}.get(sys_name, sys_name)
    machine = platform.machine().lower()
    if machine in ("amd64", "x86_64"):
        arch_tag = "x64"
    elif machine in ("arm64", "aarch64"):
        arch_tag = "arm64"
    else:
        arch_tag = machine
    return os_tag, arch_tag


def _github_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"ClashBench-Builder/{__version__}",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token.strip()}"
    return headers


def _pick_mihomo_asset(assets: list[dict], tag: str, os_tag: str, arch_tag: str) -> dict:
    mihomo_os = "darwin" if os_tag == "macos" else os_tag
    mihomo_arch = "amd64" if arch_tag == "x64" else arch_tag
    ext = ".zip" if os_tag == "windows" else ".gz"

    preferred = [
        f"mihomo-{mihomo_os}-{mihomo_arch}-compatible-{tag}{ext}",
        f"mihomo-{mihomo_os}-{mihomo_arch}-{tag}{ext}",
    ]
    by_name = {a["name"]: a for a in assets if isinstance(a, dict) and "name" in a}
    for name in preferred:
        if name in by_name:
            return by_name[name]

    prefix = f"mihomo-{mihomo_os}-{mihomo_arch}-"
    for name, asset in by_name.items():
        if name.startswith(prefix) and name.endswith(ext) and "go1" not in name:
            return asset

    raise RuntimeError(f"Could not find matching Mihomo release asset for {mihomo_os}/{mihomo_arch} ({tag})")


def download_mihomo(dest_dir: Path, os_tag: str, arch_tag: str) -> Path:
    """Download and extract the latest official Mihomo binary into dest_dir."""
    req = urllib.request.Request(MIHOMO_LATEST_API, headers=_github_headers())
    with urllib.request.urlopen(req, timeout=30) as resp:
        release = json.loads(resp.read().decode("utf-8"))

    tag = str(release["tag_name"])
    asset = _pick_mihomo_asset(release.get("assets", []), tag, os_tag, arch_tag)
    asset_name = str(asset["name"])
    download_url = str(asset["browser_download_url"])

    print(f"[build] Downloading Mihomo {tag}: {asset_name}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    archive_path = dest_dir / asset_name
    dl_req = urllib.request.Request(download_url, headers={"User-Agent": f"ClashBench-Builder/{__version__}"})
    with urllib.request.urlopen(dl_req, timeout=120) as resp, archive_path.open("wb") as out:
        shutil.copyfileobj(resp, out)

    bin_name = "mihomo.exe" if os_tag == "windows" else "mihomo"
    target_bin = dest_dir / bin_name

    try:
        if asset_name.endswith(".zip"):
            with zipfile.ZipFile(archive_path, "r") as zf:
                exe_members = [m for m in zf.namelist() if m.lower().endswith(".exe")]
                if not exe_members:
                    raise RuntimeError(f"No .exe found in {asset_name}")
                with zf.open(exe_members[0]) as src, target_bin.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        elif asset_name.endswith(".gz"):
            with gzip.open(archive_path, "rb") as src, target_bin.open("wb") as dst:
                shutil.copyfileobj(src, dst)
        else:
            raise RuntimeError(f"Unsupported Mihomo archive format: {asset_name}")
    finally:
        archive_path.unlink(missing_ok=True)

    if os_tag != "windows":
        target_bin.chmod(target_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    print(f"[build] Prepared Mihomo binary: {target_bin}")
    return target_bin


def build_executable() -> Path:
    """Build single-file ClashBench executable via PyInstaller."""
    os_tag, _ = _platform_tag()
    add_data_sep = ";" if os_tag == "windows" else ":"
    static_src = PROJECT_ROOT / "clashbench" / "web" / "static"
    add_data = f"{static_src}{add_data_sep}clashbench/web/static"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "ClashBench",
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(BUILD_DIR / "pyinstaller"),
        "--specpath",
        str(BUILD_DIR),
        "--add-data",
        add_data,
    ]
    for mod in HIDDEN_IMPORTS:
        cmd.extend(["--hidden-import", mod])
    for mod in EXCLUDES:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(PROJECT_ROOT / "run.py"))

    print("[build] Running PyInstaller:", " ".join(cmd))
    subprocess.run(cmd, cwd=PROJECT_ROOT, check=True)

    exe_name = "ClashBench.exe" if os_tag == "windows" else "ClashBench"
    exe_path = DIST_DIR / exe_name
    if not exe_path.is_file():
        raise FileNotFoundError(f"Expected executable not found: {exe_path}")
    return exe_path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def create_portable_archive(
    exe_path: Path,
    version: str,
    os_tag: str,
    arch_tag: str,
    mihomo_bin: Path | None,
) -> Path:
    """Assemble portable release directory and pack as .zip (Windows) or .tar.gz (macOS/Linux)."""
    clean_ver = version.lstrip("v")
    bundle_name = f"ClashBench-v{clean_ver}-{os_tag}-{arch_tag}"
    stage_dir = DIST_DIR / bundle_name
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(exe_path, stage_dir / exe_path.name)
    if mihomo_bin and mihomo_bin.is_file():
        mihomo_target_name = "mihomo.exe" if os_tag == "windows" else "mihomo"
        dst = stage_dir / mihomo_target_name
        shutil.copy2(mihomo_bin, dst)
        if os_tag != "windows":
            dst.chmod(dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    for doc_name in ("config.example.yaml", "README.md", "LICENSE"):
        src = PROJECT_ROOT / doc_name
        if src.is_file():
            shutil.copy2(src, stage_dir / doc_name)

    if os_tag == "windows":
        archive_path = DIST_DIR / f"{bundle_name}.zip"
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(stage_dir.rglob("*")):
                if item.is_file():
                    zf.write(item, arcname=f"{bundle_name}/{item.relative_to(stage_dir).as_posix()}")
    else:
        archive_path = DIST_DIR / f"{bundle_name}.tar.gz"
        with tarfile.open(archive_path, "w:gz") as tf:
            tf.add(stage_dir, arcname=bundle_name)

    digest = sha256_file(archive_path)
    print(f"[build] Created archive: {archive_path} ({archive_path.stat().st_size / (1024 * 1024):.1f} MB)")
    print(f"[build] SHA256: {digest}")
    return archive_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build portable ClashBench executable & release archive")
    parser.add_argument("--version", default=__version__, help="Release version (default: clashbench.__version__)")
    parser.add_argument("--download-mihomo", action="store_true", help="Download latest official Mihomo kernel")
    parser.add_argument("--mihomo-path", default="", help="Bundle an existing local Mihomo binary")
    parser.add_argument("--no-mihomo", action="store_true", help="Build without bundling Mihomo")
    parser.add_argument("--archive", action="store_true", help="Create portable .zip / .tar.gz archive")
    args = parser.parse_args()

    os_tag, arch_tag = _platform_tag()
    exe_path = build_executable()

    mihomo_bin: Path | None = None
    if not args.no_mihomo:
        if args.mihomo_path:
            candidate = Path(args.mihomo_path)
            if not candidate.is_file():
                raise FileNotFoundError(f"Mihomo binary not found: {candidate}")
            mihomo_bin = candidate
        elif args.download_mihomo:
            mihomo_bin = download_mihomo(BUILD_DIR / "mihomo", os_tag, arch_tag)

    if args.archive:
        create_portable_archive(exe_path, args.version, os_tag, arch_tag, mihomo_bin)


if __name__ == "__main__":
    main()
