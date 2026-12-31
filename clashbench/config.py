"""Configuration management for ClashBench with auto-detection and YAML persistence."""

from __future__ import annotations

import os
import platform
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml


def get_app_dir() -> Path:
    """Return writable application directory (executable dir when frozen, repo root otherwise)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundle_dir() -> Path:
    """Return read-only bundled resources directory (PyInstaller _MEIPASS when frozen)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


APP_DIR = get_app_dir()
BUNDLE_DIR = get_bundle_dir()
PROJECT_ROOT = APP_DIR
DEFAULT_CONFIG_PATH = APP_DIR / "config.yaml"
DEFAULT_DATA_DIR = APP_DIR / "data"


def _bundled_mihomo_candidates(app_dir: Path | None = None) -> list[Path]:
    """Return portable bundled mihomo binary locations next to the executable/app directory."""
    base = app_dir or get_app_dir()
    if platform.system().lower() == "windows":
        names = ("mihomo.exe", "verge-mihomo.exe")
    else:
        names = ("mihomo", "verge-mihomo")
    paths: list[Path] = []
    for sub in (base, base / "bin"):
        for name in names:
            paths.append(sub / name)
    return paths


def detect_mihomo_binary(app_dir: Path | None = None) -> str:
    """Auto-detect bundled or installed mihomo / verge-mihomo executable across Windows, macOS, and Linux."""
    system = platform.system().lower()
    candidates: list[Path] = list(_bundled_mihomo_candidates(app_dir))

    if system == "windows":
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        appdata = Path(os.environ.get("APPDATA", ""))
        prog_files = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        candidates.extend(
            [
                prog_files / "Clash Verge" / "verge-mihomo.exe",
                prog_files / "Clash Verge" / "verge-mihomo-alpha.exe",
                local_app / "Programs" / "Clash Verge" / "verge-mihomo.exe",
                local_app / "Programs" / "mihomo-party" / "resources" / "sidecar" / "mihomo.exe",
                local_app / "Programs" / "clash-party" / "resources" / "sidecar" / "mihomo.exe",
                local_app / "Programs" / "Clash Nyanpasu" / "mihomo.exe",
                appdata / "mihomo" / "mihomo.exe",
            ]
        )
        for drive in ("C:", "D:", "E:", "F:"):
            candidates.append(Path(f"{drive}\\Clash Verge\\verge-mihomo.exe"))
            candidates.append(Path(f"{drive}\\Clash Verge\\verge-mihomo-alpha.exe"))
            candidates.append(Path(f"{drive}\\mihomo\\mihomo.exe"))
    elif system == "darwin":
        candidates.extend(
            [
                Path("/Applications/Clash Verge.app/Contents/MacOS/verge-mihomo"),
                Path("/Applications/Clash Verge.app/Contents/MacOS/verge-mihomo-alpha"),
                Path("/Applications/Mihomo Party.app/Contents/Resources/sidecar/mihomo"),
                Path("/opt/homebrew/bin/mihomo"),
                Path("/usr/local/bin/mihomo"),
            ]
        )
    else:
        candidates.extend(
            [
                Path("/usr/bin/verge-mihomo"),
                Path("/usr/local/bin/verge-mihomo"),
                Path("/usr/bin/mihomo"),
                Path("/usr/local/bin/mihomo"),
                Path.home() / ".local" / "bin" / "mihomo",
            ]
        )

    for p in candidates:
        if p.is_file():
            return str(p)

    for cmd in ("verge-mihomo", "mihomo", "clash-meta"):
        found = shutil.which(cmd)
        if found:
            return found

    return "mihomo"


def detect_clash_data_dir() -> str:
    """Auto-detect the active Clash client data directory across Windows, macOS, and Linux."""
    system = platform.system().lower()
    home = Path.home()
    candidates: list[Path] = []

    if system == "windows":
        appdata = Path(os.environ.get("APPDATA", ""))
        candidates.extend(
            [
                appdata / "io.github.clash-verge-rev.clash-verge-rev",
                appdata / "clash-verge",
                appdata / "mihomo-party",
                appdata / "clash-party",
                appdata / "clash-nyanpasu",
                appdata / "FlClash",
                home / ".config" / "clash",
                home / ".config" / "mihomo",
            ]
        )
    elif system == "darwin":
        app_sup = home / "Library" / "Application Support"
        candidates.extend(
            [
                app_sup / "io.github.clash-verge-rev.clash-verge-rev",
                app_sup / "clash-verge",
                app_sup / "mihomo-party",
                app_sup / "clash-party",
                home / ".config" / "clash",
                home / ".config" / "mihomo",
            ]
        )
    else:
        xdg_data = Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share"))
        xdg_cfg = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
        candidates.extend(
            [
                xdg_data / "io.github.clash-verge-rev.clash-verge-rev",
                xdg_cfg / "io.github.clash-verge-rev.clash-verge-rev",
                xdg_cfg / "clash-verge",
                xdg_cfg / "mihomo-party",
                xdg_cfg / "clash",
                xdg_cfg / "mihomo",
            ]
        )

    for p in candidates:
        if p.is_dir():
            return str(p)
    return ""


@dataclass
class SpeedtestProviderConfig:
    """Pluggable download speedtest provider definition."""

    id: str
    name: str
    url: str
    method: str = "GET"
    headers: dict[str, str] = field(default_factory=dict)
    max_bytes: int = 25 * 1024 * 1024  # 25 MB cap
    timeout_sec: float = 12.0
    duration_sec: float = 8.0  # Max active download window per node
    warmup_sec: float = 0.4  # Discard slow-start warmup bytes when enough data arrives


@dataclass
class SpeedtestConfig:
    """Speed & latency testing settings (fully replaceable providers)."""

    enabled: bool = True
    active_provider: str = "cloudflare"
    fallback_provider: str = "hetzner_us"  # Auto-fallback (e.g. Cloudflare Workers cannot access speed.cloudflare.com)
    latency_url: str = "https://www.gstatic.com/generate_204"
    latency_timeout_sec: float = 6.0
    latency_attempts: int = 2
    download_concurrency: int = 1  # Keep 1-2 for accurate bandwidth measurement
    max_latency_for_speedtest_ms: int = 0  # Legacy extra speedtest cap (0 = controlled by skip_high_latency)
    providers: list[SpeedtestProviderConfig] = field(
        default_factory=lambda: [
            SpeedtestProviderConfig(
                id="cloudflare",
                name="Cloudflare 全球CDN (25MB)",
                url="https://speed.cloudflare.com/__down?bytes=26214400",
                max_bytes=26214400,
                timeout_sec=12.0,
                duration_sec=8.0,
            ),
            SpeedtestProviderConfig(
                id="cloudflare_10m",
                name="Cloudflare 快速 (10MB)",
                url="https://speed.cloudflare.com/__down?bytes=10485760",
                max_bytes=10485760,
                timeout_sec=10.0,
                duration_sec=6.0,
            ),
            SpeedtestProviderConfig(
                id="hetzner_us",
                name="Hetzner 美东 (兼容 CF Workers)",
                url="https://ash-speed.hetzner.com/100MB.bin",
                max_bytes=26214400,
                timeout_sec=12.0,
                duration_sec=8.0,
            ),
            SpeedtestProviderConfig(
                id="hetzner_sin",
                name="Hetzner 新加坡 (兼容 CF Workers)",
                url="https://sin-speed.hetzner.com/100MB.bin",
                max_bytes=26214400,
                timeout_sec=12.0,
                duration_sec=8.0,
            ),
            SpeedtestProviderConfig(
                id="ovh",
                name="OVH 欧洲 (10MB)",
                url="https://proof.ovh.net/files/10Mb.dat",
                max_bytes=10485760,
                timeout_sec=12.0,
                duration_sec=8.0,
            ),
            SpeedtestProviderConfig(
                id="custom",
                name="自定义测速地址",
                url="https://ash-speed.hetzner.com/100MB.bin",
                max_bytes=26214400,
                timeout_sec=12.0,
                duration_sec=8.0,
            ),
        ]
    )


@dataclass
class CustomPurityConfig:
    """Configurable HTTP JSON purity provider so any future website can be plugged in."""

    url_template: str = "https://api.cleanip.io/api/v2/{ip}?lang=zh-cn"
    method: str = "GET"
    use_proxy: bool = False  # True = query via tested node (like /me), False = query directly by {ip}
    headers: dict[str, str] = field(default_factory=dict)
    # Dot-notation JSON field paths (e.g. "score.value" or "fraudScore")
    field_map: dict[str, str] = field(
        default_factory=lambda: {
            "ip": "ip",
            "country": "location.country",
            "country_code": "location.country_code",
            "city": "location.city",
            "asn": "asn.number",
            "org": "asn.name",
            "purity_score": "score.value",
            "grade": "score.grade",
            "usage_type": "ip_type.usage",
            "is_residential": "",
            "fraud_score": "",
        }
    )


@dataclass
class PurityConfig:
    """IP purity detection settings (CleanIP primary + pluggable fallbacks)."""

    enabled: bool = True
    # Primary provider: "ippure" (zero-key default) | "cleanip" | "ipquery" | "proxycheck" | "ip_api" | "ip2location" | "ipapi_is" | "abuseipdb" | "vpnapi" | "custom"
    provider: str = "ippure"
    # Fallback when primary has no API key or daily quota is exceeded
    fallback_provider: str = "ipquery"
    cleanip_api_key: str = ""
    cleanip_lang: str = "zh-cn"
    cleanip_base_url: str = "https://api.cleanip.io"
    cleanip_use_batch: bool = True
    cleanip_max_queries_per_run: int = 0  # 0 = unlimited; set e.g. 20 to cap daily free quota
    proxycheck_api_key: str = ""  # Optional: 100/day free without key, 1000/day with free key
    ip2location_api_key: str = ""  # Optional: 1000/day free without key, 50k/mo with free key
    ipapi_is_key: str = ""
    abuseipdb_api_key: str = ""  # Free 1000/day key from abuseipdb.com
    vpnapi_key: str = ""  # Free 1000/day key from vpnapi.io
    exit_ip_urls: list[str] = field(
        default_factory=lambda: [
            "https://api.ipify.org?format=json",
            "https://1.1.1.1/cdn-cgi/trace",
            "https://ifconfig.me/ip",
        ]
    )
    cache_ttl_hours: int = 24
    timeout_sec: float = 10.0
    custom: CustomPurityConfig = field(default_factory=CustomPurityConfig)


@dataclass
class UnlockConfig:
    """Optional streaming & AI service unlock probes."""

    enabled: bool = False
    services: list[str] = field(default_factory=lambda: ["chatgpt", "claude", "gemini", "netflix", "tiktok"])
    timeout_sec: float = 8.0


@dataclass
class ExportConfig:
    """Export filtering and smart renaming defaults."""

    rename_template: str = "{flag} {name} | {speed} | {ip_type} | 风险{risk}"
    keep_original_groups: bool = True
    add_filtered_group: bool = True
    filtered_group_name: str = "🏆 优选节点"
    min_speed_mbps: float = 0.0  # MB/s
    max_latency_ms: int = 0  # 0 = no limit
    max_risk_score: int = 100  # 0-100 risk score (lower is cleaner; CleanIP 100-score)
    min_purity_score: int = 0  # 0-100 purity score (higher is cleaner)
    residential_only: bool = False
    exclude_broadcast: bool = False
    alive_only: bool = True
    countries: list[str] = field(default_factory=list)


@dataclass
class AppConfig:
    """Top-level ClashBench configuration."""

    host: str = "127.0.0.1"
    port: int = 8765
    mihomo_binary: str = field(default_factory=detect_mihomo_binary)
    clash_data_dir: str = field(default_factory=detect_clash_data_dir)
    custom_profile_path: str = ""
    probe_concurrency: int = 10  # Parallel workers for latency / exit IP / unlock
    skip_high_latency: bool = True  # Skip speedtest & IP purity for high-latency nodes by default
    max_latency_threshold_ms: int = 1000  # Threshold (ms) when skip_high_latency is enabled
    speedtest: SpeedtestConfig = field(default_factory=SpeedtestConfig)
    purity: PurityConfig = field(default_factory=PurityConfig)
    unlock: UnlockConfig = field(default_factory=UnlockConfig)
    export: ExportConfig = field(default_factory=ExportConfig)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _merge_dataclass(cls, raw: dict[str, Any] | None):
    if not isinstance(raw, dict):
        return cls()
    defaults = asdict(cls())
    merged = {**defaults, **raw}
    if cls is SpeedtestConfig and "providers" in merged:
        merged["providers"] = [
            SpeedtestProviderConfig(**p) if isinstance(p, dict) else p
            for p in merged["providers"]
        ]
    elif cls is PurityConfig and "custom" in merged:
        merged["custom"] = (
            CustomPurityConfig(**merged["custom"])
            if isinstance(merged["custom"], dict)
            else merged["custom"]
        )
    valid_keys = {f.name for f in cls.__dataclass_fields__.values()}
    filtered = {k: v for k, v in merged.items() if k in valid_keys}
    return cls(**filtered)


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> AppConfig:
    """Load config from YAML, filling missing fields with auto-detected defaults."""
    if not path.is_file():
        cfg = AppConfig()
        save_config(cfg, path)
        return cfg
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raw = {}
    raw_mihomo = str(raw.get("mihomo_binary") or "").strip()
    if raw_mihomo and (Path(raw_mihomo).is_file() or shutil.which(raw_mihomo)):
        resolved_mihomo = raw_mihomo
    else:
        resolved_mihomo = detect_mihomo_binary()

    cfg = AppConfig(
        host=str(raw.get("host", "127.0.0.1")),
        port=int(raw.get("port", 8765)),
        mihomo_binary=resolved_mihomo,
        clash_data_dir=str(raw.get("clash_data_dir") or detect_clash_data_dir()),
        custom_profile_path=str(raw.get("custom_profile_path", "")),
        probe_concurrency=max(1, min(32, int(raw.get("probe_concurrency", 10)))),
        skip_high_latency=bool(raw.get("skip_high_latency", True)),
        max_latency_threshold_ms=max(100, int(raw.get("max_latency_threshold_ms", 1000))),
        speedtest=_merge_dataclass(SpeedtestConfig, raw.get("speedtest")),
        purity=_merge_dataclass(PurityConfig, raw.get("purity")),
        unlock=_merge_dataclass(UnlockConfig, raw.get("unlock")),
        export=_merge_dataclass(ExportConfig, raw.get("export")),
    )
    return cfg


def save_config(cfg: AppConfig, path: Path = DEFAULT_CONFIG_PATH) -> None:
    """Persist configuration cleanly to YAML."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(cfg.to_dict(), allow_unicode=True, sort_keys=False)
    path.write_text(text, encoding="utf-8")
