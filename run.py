"""Entry point for ClashBench local Web Dashboard & CLI."""

from __future__ import annotations

import argparse
import socket
import sys
import threading
import time
import webbrowser

import httpx
import uvicorn

from clashbench import __version__
from clashbench.config import DEFAULT_CONFIG_PATH, load_config
from clashbench.web.app import create_app


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _is_port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


def _is_clashbench_running(host: str, port: int) -> bool:
    try:
        r = httpx.get(f"http://{host}:{port}/api/health", trust_env=False, timeout=0.8)
        return r.status_code == 200 and r.json().get("app") == "ClashBench"
    except Exception:
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="ClashBench - Clash 节点测速与 IP 纯净度检测工具")
    parser.add_argument("--host", default=None, help="监听地址（默认读取 config.yaml，通常 127.0.0.1）")
    parser.add_argument("--port", type=int, default=None, help="监听端口（默认 8765）")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args()

    cfg = load_config(DEFAULT_CONFIG_PATH)
    host = args.host or cfg.host
    port = args.port or cfg.port

    # Handle port-already-in-use gracefully
    if _is_port_in_use(host, port):
        if _is_clashbench_running(host, port):
            url = f"http://{host}:{port}"
            print(f"ClashBench 已在运行中: {url}")
            if not args.no_browser:
                webbrowser.open(url)
            return
        # Find next available port automatically
        for cand in range(port + 1, port + 20):
            if not _is_port_in_use(host, cand):
                print(f"端口 {port} 已被占用，自动切换到端口 {cand}")
                port = cand
                break

    url = f"http://{host}:{port}"
    print("=" * 62)
    print(f"  ClashBench v{__version__} - Clash 节点测速 & 多源 IP 纯净度检测工具")
    print(f"  面板地址  : {url}")
    print(f"  Mihomo内核: {cfg.mihomo_binary}")
    print(f"  Clash目录 : {cfg.clash_data_dir or '(未检测到，可在面板中导入 YAML/订阅链接)'}")
    print("  提示      : 关闭此窗口或按 Ctrl+C 即可退出")
    print("=" * 62)

    if not args.no_browser:
        def _open():
            time.sleep(1.0)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()

    app = create_app(DEFAULT_CONFIG_PATH)
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f"\n[ClashBench] 启动失败: {exc}", file=sys.stderr)
        if getattr(sys, "frozen", False):
            try:
                input("\n按回车键退出...")
            except EOFError:
                pass
        sys.exit(1)
