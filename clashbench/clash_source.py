"""Reads the active Clash subscription / profile directly from Clash Verge Rev or compatible clients."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass
class ClashProfileInfo:
    """Metadata describing a discovered Clash profile YAML."""

    id: str
    name: str
    path: str
    source_type: str  # "active_subscription" | "subscription" | "runtime_merged" | "custom"
    is_active: bool = False
    proxy_count: int = 0
    updated: int = 0


@dataclass
class LoadedProfile:
    """Parsed Clash profile preserving raw YAML structure for faithful re-export."""

    info: ClashProfileInfo
    raw_config: dict[str, Any]
    proxies: list[dict[str, Any]]
    proxy_providers: dict[str, Any]


def _quick_count_proxies(yaml_path: Path) -> int:
    try:
        data = yaml.safe_load(yaml_path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(data, dict) and isinstance(data.get("proxies"), list):
            return sum(1 for p in data["proxies"] if isinstance(p, dict) and p.get("name"))
    except Exception:
        pass
    return 0


def discover_clash_profiles(
    clash_data_dir: str,
    custom_path: str = "",
    uploads_dir: Path | None = None,
) -> list[ClashProfileInfo]:
    """Discover Clash Verge Rev (and compatible) profiles, plus imported YAML files."""
    results: list[ClashProfileInfo] = []
    seen_paths: set[str] = set()

    if clash_data_dir:
        base = Path(clash_data_dir)
        profiles_yaml = base / "profiles.yaml"
        profiles_dir = base / "profiles"

        active_uid = ""
        if profiles_yaml.is_file():
            try:
                meta = yaml.safe_load(profiles_yaml.read_text(encoding="utf-8", errors="replace")) or {}
                active_uid = str(meta.get("current") or "")
                items = meta.get("items") or []
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    item_type = str(item.get("type") or "")
                    uid = str(item.get("uid") or "")
                    filename = str(item.get("file") or "")
                    # Only subscription / local full profiles (skip merge/script/rules/proxies/groups fragments)
                    if item_type not in ("remote", "local"):
                        continue
                    if not filename:
                        continue
                    fpath = profiles_dir / filename
                    if not fpath.is_file():
                        continue
                    is_active = bool(active_uid and uid == active_uid)
                    display_name = str(item.get("name") or uid)
                    resolved = str(fpath.resolve())
                    seen_paths.add(resolved.lower())
                    results.append(
                        ClashProfileInfo(
                            id=uid,
                            name=display_name,
                            path=resolved,
                            source_type="active_subscription" if is_active else "subscription",
                            is_active=is_active,
                            proxy_count=_quick_count_proxies(fpath),
                            updated=int(item.get("updated") or 0),
                        )
                    )
            except Exception:
                pass

        # Also expose Clash Verge's merged runtime config (includes Merge/Script overrides)
        for runtime_name, label in [
            ("clash-verge.yaml", "Clash Verge 运行时合并配置 (clash-verge.yaml)"),
            ("config.yaml", "Clash 默认配置 (config.yaml)"),
        ]:
            rt_path = base / runtime_name
            if rt_path.is_file():
                resolved = str(rt_path.resolve())
                if resolved.lower() not in seen_paths:
                    count = _quick_count_proxies(rt_path)
                    if count > 0:
                        seen_paths.add(resolved.lower())
                        results.append(
                            ClashProfileInfo(
                                id=f"runtime:{runtime_name}",
                                name=label,
                                path=resolved,
                                source_type="runtime_merged",
                                is_active=(not any(p.is_active for p in results)),
                                proxy_count=count,
                            )
                        )

    if custom_path:
        cp = Path(custom_path)
        if cp.is_file():
            resolved = str(cp.resolve())
            if resolved.lower() not in seen_paths:
                seen_paths.add(resolved.lower())
                results.append(
                    ClashProfileInfo(
                        id="custom",
                        name=f"自定义文件 ({cp.name})",
                        path=resolved,
                        source_type="custom",
                        is_active=(not any(p.is_active for p in results)),
                        proxy_count=_quick_count_proxies(cp),
                    )
                )

    if uploads_dir and uploads_dir.is_dir():
        for fp in sorted(uploads_dir.glob("*.y*ml"), key=lambda x: x.stat().st_mtime, reverse=True):
            if not fp.is_file():
                continue
            resolved = str(fp.resolve())
            if resolved.lower() in seen_paths:
                continue
            seen_paths.add(resolved.lower())
            results.append(
                ClashProfileInfo(
                    id=f"upload:{fp.name}",
                    name=f"已导入 ({fp.name})",
                    path=resolved,
                    source_type="imported",
                    is_active=(not any(p.is_active for p in results)),
                    proxy_count=_quick_count_proxies(fp),
                    updated=int(fp.stat().st_mtime),
                )
            )

    # Sort so the active profile is always first
    results.sort(key=lambda p: (not p.is_active, p.source_type == "runtime_merged", -p.updated))
    return results


def load_clash_profile(profile_path: str, profile_info: ClashProfileInfo | None = None) -> LoadedProfile:
    """Load and validate a Clash YAML subscription file."""
    path = Path(profile_path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到 Clash 订阅文件: {profile_path}")

    raw_text = path.read_text(encoding="utf-8", errors="replace")
    try:
        raw = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise ValueError(f"YAML 语法解析失败，请确认这是有效的 Clash 订阅文件: {exc}") from exc

    if not isinstance(raw, dict):
        raise ValueError(
            "文件内容不是标准的 Clash YAML 配置（可能是 Base64 编码的 V2Ray 订阅，请使用 Clash 格式订阅链接）"
        )

    raw_proxies = raw.get("proxies") or []
    proxies: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for p in raw_proxies:
        if not isinstance(p, dict):
            continue
        name = str(p.get("name") or "").strip()
        ptype = str(p.get("type") or "").strip()
        if not name or not ptype:
            continue
        # Ensure unique names so mihomo never rejects duplicate proxy names
        unique_name = name
        idx = 2
        while unique_name in seen_names:
            unique_name = f"{name} #{idx}"
            idx += 1
        seen_names.add(unique_name)
        item = dict(p)
        item["name"] = unique_name
        proxies.append(item)

    proxy_providers = raw.get("proxy-providers") if isinstance(raw.get("proxy-providers"), dict) else {}

    info = profile_info or ClashProfileInfo(
        id="custom",
        name=path.name,
        path=str(path.resolve()),
        source_type="custom",
        is_active=True,
        proxy_count=len(proxies),
    )
    info.proxy_count = len(proxies)
    return LoadedProfile(
        info=info,
        raw_config=raw,
        proxies=proxies,
        proxy_providers=proxy_providers,
    )
