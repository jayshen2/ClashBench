"""Mode A: Isolated single mihomo runner with N concurrent worker slots.

Spawns one background `verge-mihomo.exe` process in a temporary directory (zero conflict with
the user's running Clash Verge). Creates N `select` proxy groups (`__cb_slot_i`) paired with
N local `mixed` listeners (`127.0.0.1:<port_i>`). Each worker switches its own slot via the
isolated External Controller API and sends HTTP/SOCKS traffic directly through its own port.
"""

from __future__ import annotations

import asyncio
import atexit
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import yaml

_ACTIVE_PROCS: set[subprocess.Popen] = set()


def _cleanup_all_procs() -> None:
    for proc in list(_ACTIVE_PROCS):
        try:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        _ACTIVE_PROCS.discard(proc)


atexit.register(_cleanup_all_procs)


def _alloc_free_ports(count: int) -> list[int]:
    sockets: list[socket.socket] = []
    ports: list[int] = []
    try:
        for _ in range(count):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("127.0.0.1", 0))
            ports.append(s.getsockname()[1])
            sockets.append(s)
        return ports
    finally:
        for s in sockets:
            s.close()


@dataclass
class WorkerSlot:
    """An independent proxy slot bound to a dedicated local mixed port."""

    index: int
    group_name: str
    port: int

    @property
    def proxy_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"


class MihomoRunner:
    """Manages an isolated mihomo process and an async pool of worker slots."""

    def __init__(
        self,
        mihomo_binary: str,
        proxies: list[dict[str, Any]],
        num_slots: int = 10,
        clash_data_dir: str = "",
        proxy_providers: dict[str, Any] | None = None,
    ) -> None:
        self.mihomo_binary = mihomo_binary
        self.proxies = proxies
        self.proxy_providers = proxy_providers or {}
        self.num_slots = max(1, min(num_slots, max(1, len(proxies))))
        self.clash_data_dir = clash_data_dir

        self._temp_dir: tempfile.TemporaryDirectory | None = None
        self._proc: subprocess.Popen | None = None
        self._log_file = None
        self._log_path: Path | None = None
        self._ctrl_port: int = 0
        self._secret: str = secrets.token_hex(12)
        self._ctrl_client: httpx.AsyncClient | None = None
        self._slots: list[WorkerSlot] = []
        self._slot_queue: asyncio.Queue[WorkerSlot] = asyncio.Queue()
        self.version: str = ""

    @property
    def ctrl_base_url(self) -> str:
        return f"http://127.0.0.1:{self._ctrl_port}"

    async def start(self) -> None:
        """Boot the isolated mihomo instance and wait until its REST API is ready."""
        if not self.proxies:
            raise ValueError("订阅中没有可测试的节点 (proxies 为空)")

        bin_path = Path(self.mihomo_binary)
        if not bin_path.is_file() and shutil.which(self.mihomo_binary) is None:
            raise FileNotFoundError(f"找不到 mihomo 内核程序: {self.mihomo_binary}")

        ports = _alloc_free_ports(self.num_slots + 1)
        self._ctrl_port = ports[0]
        slot_ports = ports[1:]

        proxy_names = [str(p["name"]) for p in self.proxies]
        proxy_groups: list[dict[str, Any]] = []
        listeners: list[dict[str, Any]] = []
        self._slots = []

        for i, port in enumerate(slot_ports):
            group_name = f"__cb_slot_{i}"
            proxy_groups.append(
                {
                    "name": group_name,
                    "type": "select",
                    "proxies": proxy_names,
                }
            )
            listeners.append(
                {
                    "name": f"__cb_in_{i}",
                    "type": "mixed",
                    "listen": "127.0.0.1",
                    "port": port,
                    "proxy": group_name,
                }
            )
            slot = WorkerSlot(index=i, group_name=group_name, port=port)
            self._slots.append(slot)

        cfg: dict[str, Any] = {
            "mode": "rule",
            "log-level": "warning",
            "allow-lan": False,
            "ipv6": False,
            "geodata-mode": False,
            "geo-auto-update": False,
            "unified-delay": True,
            "tcp-concurrent": True,
            "external-controller": f"127.0.0.1:{self._ctrl_port}",
            "secret": self._secret,
            "proxies": self.proxies,
            "proxy-groups": proxy_groups,
            "listeners": listeners,
            "rules": ["MATCH,DIRECT"],
        }
        if self.proxy_providers:
            cfg["proxy-providers"] = self.proxy_providers

        self._temp_dir = tempfile.TemporaryDirectory(prefix="clashbench_mihomo_")
        td = Path(self._temp_dir.name)

        # Copy existing GeoIP databases from Clash Verge dir to skip slow startup downloads
        if self.clash_data_dir:
            src_dir = Path(self.clash_data_dir)
            for fname in ("Country.mmdb", "ASN.mmdb", "geoip.dat", "geosite.dat"):
                src = src_dir / fname
                if src.is_file():
                    try:
                        shutil.copy2(src, td / fname)
                    except Exception:
                        pass

        cfg_path = td / "config.yaml"
        cfg_path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self._log_path = td / "mihomo.log"
        self._log_file = open(self._log_path, "w", encoding="utf-8")

        creationflags = 0
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            creationflags = subprocess.CREATE_NO_WINDOW

        self._proc = subprocess.Popen(
            [str(self.mihomo_binary), "-d", str(td), "-f", str(cfg_path)],
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
        )
        _ACTIVE_PROCS.add(self._proc)

        # IMPORTANT: trust_env=False so Windows system proxy never intercepts 127.0.0.1!
        self._ctrl_client = httpx.AsyncClient(
            base_url=self.ctrl_base_url,
            headers={"Authorization": f"Bearer {self._secret}"},
            trust_env=False,
            timeout=5.0,
        )

        deadline = time.monotonic() + 12.0
        ready = False
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                break
            try:
                resp = await self._ctrl_client.get("/version", timeout=1.0)
                if resp.status_code == 200:
                    data = resp.json()
                    self.version = str(data.get("version", ""))
                    ready = True
                    break
            except Exception:
                await asyncio.sleep(0.1)

        if not ready:
            log_tail = self.read_log_tail()
            await self.stop()
            raise RuntimeError(f"独立 mihomo 内核启动失败:\n{log_tail}")

        self._slot_queue = asyncio.Queue()
        for slot in self._slots:
            self._slot_queue.put_nowait(slot)

    async def acquire_slot(self, proxy_name: str) -> WorkerSlot:
        """Acquire a free worker slot and switch it to the target proxy node."""
        slot = await self._slot_queue.get()
        try:
            await self.switch_slot(slot, proxy_name)
            return slot
        except Exception:
            self._slot_queue.put_nowait(slot)
            raise

    def release_slot(self, slot: WorkerSlot) -> None:
        """Return a worker slot back to the pool."""
        self._slot_queue.put_nowait(slot)

    async def switch_slot(self, slot: WorkerSlot, proxy_name: str) -> None:
        """Switch a worker slot's select group to `proxy_name`."""
        if not self._ctrl_client:
            raise RuntimeError("MihomoRunner 未启动")
        resp = await self._ctrl_client.put(
            f"/proxies/{slot.group_name}",
            json={"name": proxy_name},
            timeout=3.0,
        )
        if resp.status_code not in (200, 204):
            raise RuntimeError(
                f"切换节点失败 ({proxy_name}): HTTP {resp.status_code} {resp.text[:200]}"
            )

    def read_log_tail(self, max_chars: int = 2000) -> str:
        if self._log_path and self._log_path.is_file():
            try:
                txt = self._log_path.read_text(encoding="utf-8", errors="replace")
                return txt[-max_chars:]
            except Exception:
                return ""
        return ""

    async def stop(self) -> None:
        """Cleanly terminate the isolated mihomo process and remove temp files."""
        if self._ctrl_client is not None:
            try:
                await self._ctrl_client.aclose()
            except Exception:
                pass
            self._ctrl_client = None

        if self._proc is not None:
            proc = self._proc
            self._proc = None
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        await asyncio.to_thread(proc.wait, 3.0)
                    except Exception:
                        proc.kill()
                        await asyncio.to_thread(proc.wait, 2.0)
            except Exception:
                pass
            _ACTIVE_PROCS.discard(proc)

        if self._log_file is not None:
            try:
                self._log_file.close()
            except Exception:
                pass
            self._log_file = None

        if self._temp_dir is not None:
            try:
                self._temp_dir.cleanup()
            except Exception:
                pass
            self._temp_dir = None

    async def __aenter__(self) -> "MihomoRunner":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.stop()
