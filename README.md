# ⚡ ClashBench

<p align="center">
  <strong>轻量级本地 Clash / Mihomo 节点并发测速、多源 IP 纯净度检测工具</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Core-Mihomo%20(Clash%20Meta)-0ea5e9" alt="Mihomo" />
  <img src="https://img.shields.io/badge/Web%20UI-FastAPI%20%2B%20SSE-10b981" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-6366f1" alt="Cross-platform" />
  <img src="https://img.shields.io/badge/License-MIT-f59e0b" alt="MIT License" />
</p>

**ClashBench** 是一个纯本地运行的节点质量评估工作台：它会在后台拉起一个**完全独立的 Mihomo 内核进程**对你的 Clash 订阅节点进行**零干扰**并发测速、真实下载吞吐测试、多源 IP 纯净度/住宅/原生/风险分识别以及可选流媒体/AI 解锁检测，最后按你的条件一键重命名并导出可直接导入 Clash 的新 YAML 配置。

---

## ✨ 核心特性

- **🛡️ 零干扰独立内核（模式 A）**：后台隔离启动单个 `mihomo` / `verge-mihomo` 实例，通过多 `listeners` 槽位实现并发探测，**无需手动切换节点，完全不影响你正在使用的 Clash 代理**。
- **🧩 全协议原生兼容**：直接复用本机 Mihomo Meta 内核，原生支持 `VLESS`、`Reality`、`AnyTLS`、`Hysteria2`、`TUIC`、`Shadowsocks`、`Trojan`、`VMess`、`WireGuard` 等全部协议。
- **📂 三种订阅导入方式**：
  - 自动识别 **Clash Verge Rev / Mihomo Party / FlClash** 当前正在应用的订阅文件；
  - 支持在 Web 面板直接**上传本地 `.yaml` 文件**；
  - 支持在 Web 面板直接**粘贴 Clash 订阅链接**在线拉取。
- **🔍 内置 10 种可替换 IP 纯净度检测源（免 Key 开箱即用）**：
  - 默认内置免 Key 的 `IPPure` / `IPQuery` / `ProxyCheck.io` / `ip-api.com` / `IP2Location.io`；
  - 原生对接 [CleanIP.io](https://cleanip.io/) 官方 API v2（支持 `/api/v2/batch` 批量查询）、`AbuseIPDB`、`vpnapi.io`、`ipapi.is`；
  - 内置 **自定义 HTTP JSON 字段映射**，未来可零代码接入任意新纯净度网站；
  - **自动出口 IP 去重 + SQLite 24h 本地缓存 + 速度优先配额分配 + 自动降级**，极大节省 API 额度。
- **⚡ 可替换下载测速引擎 & 高延迟自动跳过**：
  - 延迟探测高并发 + 下载测速低并发（避免多节点抢带宽导致测速偏低）；
  - **默认开启高延迟跳过（> 1000ms）**：延迟超过阈值的节点自动跳过下载测速与 IP 纯净度检测，大幅提速并节省查询额度；可在看板顶部或设置中随时关闭或修改阈值；
  - 内置 Cloudflare（25MB/10MB）、Hetzner（美东/新加坡）、OVH，并支持在网页直接新增/替换任意测速文件 URL；
  - 自动回退机制：兼容 **Cloudflare Workers / EdgeTunnel** 节点无法回连 `speed.cloudflare.com` 的限制。
- **🤖 可选 AI / 流媒体解锁检测**：支持一键检测 `ChatGPT`、`Claude`、`Gemini`、`Netflix`、`TikTok`。
- **📦 条件筛选、智能重命名与多格式导出**：
  - 按存活状态、最低速度（MB/s）、最大延迟（ms）、最大风险分、仅住宅 IP、排除广播 IP、国家/关键词实时过滤；
  - 支持模板重命名（例如 `🇺🇸 节点01 | 25.4MB/s | 原生住宅 | 风险10`）；
  - 一键导出完整保留规则与策略组的 **Clash YAML**、Excel 友好的 **CSV**、以及可分享的独立 **HTML 报表**。

---

## 🏗️ 工作原理

```mermaid
flowchart LR
    A["Clash 正在应用的订阅 / 本地 YAML / 订阅链接"] --> B["独立 Mihomo 内核 (N 个并发 Mixed 槽位)"]
    B --> C["阶段 1：高并发探测<br/>连通性 · 延迟 · 出口 IP · 可选解锁"]
    C --> D["阶段 2：低并发真实测速<br/>Cloudflare / Hetzner / 自定义源"]
    D --> E["阶段 3：去重 IP 纯净度检测<br/>SQLite 缓存 → 主源 → 自动降级源"]
    E --> F["本地 Web 实时看板 (SSE)"]
    F --> G["条件筛选 & 模板重命名<br/>导出 Clash YAML / CSV / HTML"]
```

---

## 🚀 快速开始

### 方式一：下载即用（推荐，免装 Python 与 Mihomo）

前往 [GitHub Releases](https://github.com/jayshen2/ClashBench/releases) 下载对应系统的便携压缩包（已内置独立可执行程序与官方 Mihomo 内核，**解压即用**）：

- **Windows (x64)**：下载 `ClashBench-*-windows-x64.zip` → 解压 → 双击 **`ClashBench.exe`**（自动打开浏览器面板 `http://127.0.0.1:8765`）
- **macOS (Apple Silicon)**：下载 `ClashBench-*-macos-arm64.tar.gz` → 解压 → 运行 `./ClashBench`（首次运行如遇系统拦截，请在解压目录执行 `xattr -cr .` 后重试）
- **Linux (x64)**：下载 `ClashBench-*-linux-x64.tar.gz` → 解压 → 运行 `./ClashBench`

> 所有配置（`config.yaml`）与本地缓存（`data/`）均保存在程序同级目录，移动文件夹后会自动重新定位同目录的 `mihomo` 内核，完全绿色便携。

---

### 方式二：源码运行

#### 环境要求

1. **Python 3.10+**（Windows 安装时请勾选 `Add Python to PATH`）
2. **Mihomo 内核**：
   - 如果你已安装 **Clash Verge Rev** 或 **Mihomo Party**，ClashBench 会**自动识别**自带内核与当前订阅，无需额外下载；
   - 如果未安装上述客户端，可从 [MetaCubeX/mihomo Releases](https://github.com/MetaCubeX/mihomo/releases) 下载对应平台的 `mihomo` 可执行文件，在网页「设置 → Clash 与并发设置」中填入路径即可。

#### Windows 一键启动

```bash
git clone https://github.com/jayshen2/ClashBench.git
cd ClashBench
```

双击 **`start.bat`**（首次运行会自动创建 `.venv` 虚拟环境并安装依赖，随后自动打开浏览器访问 `http://127.0.0.1:8765`）。

#### macOS / Linux 一键启动

```bash
git clone https://github.com/jayshen2/ClashBench.git
cd ClashBench
chmod +x start.sh
./start.sh
```

#### 手动命令启动

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
python run.py
```

常用启动参数：
- `python run.py --port 9000`：指定监听端口（默认 `8765`，若端口冲突会自动顺延）
- `python run.py --no-browser`：启动后不自动弹出浏览器

#### 自行打包便携版

```bash
pip install -r requirements.txt pyinstaller
python build.py --download-mihomo --archive
```

打包完成后会在 `dist/` 目录生成对应当前平台的便携压缩包（如 `ClashBench-v1.1.0-windows-x64.zip`）。推送 `v*` 标签（如 `git tag v1.1.0 && git push origin v1.1.0`）时，GitHub Actions 会自动构建 Windows / macOS / Linux 三平台包并发布到 Releases。

---

## 🔍 内置 IP 纯净度检测源对比

工具默认采用 **免 Key 开箱即用** 的 `IPPure` + 自动降级 `IPQuery`，你可以在看板顶部下拉框随时切换任意源：

| 检测源 | ID | Key 要求与免费额度 | 批量查询 | 核心检测字段 | 推荐场景 |
| :--- | :--- | :--- | :---: | :--- | :--- |
| **IPPure** | `ippure` | **免 Key 免费** | 节点直查 | 欺诈分 (0–100)、住宅/机房、原生/广播 | **无 Key 首选**，维度最全 |
| **ProxyCheck.io** | `proxycheck` | **免 Key 100/天**；免费 Key 1000/天 | ✅ 25 IP/次 | 0–100 风险分、Residential/Business/VPN/Hosting | **无 Key 复核首选**，反代理极准 |
| **IPQuery** | `ipquery` | **免 Key 免费** | 并发单查 | `risk_score`、机房/VPN/代理/Tor/移动网络 | 大订阅无 Key 兜底 |
| **ip-api.com** | `ip_api` | **免 Key 免费** | ✅ 100 IP/次 | `proxy` / `hosting` / `mobile`、中文地名 | 超大订阅极速粗筛 |
| **IP2Location.io** | `ip2location` | **免 Key 1000/天**；免费 Key 5万/月 | 并发单查 | `is_proxy`（配 Key 后含细分代理类型） | 免费高额度 |
| **CleanIP.io** | `cleanip` | 需免费 Key（20 不同 IP/天） | ✅ 10 IP/次 | 原生/广播/住宅/机房、纯净分/等级、8 项风险标签 | 精选优质节点精细核验 |
| **AbuseIPDB** | `abuseipdb` | 需免费 Key（1000/天） | 并发单查 | 权威黑名单置信度分、举报次数、`usageType` | 查 IP 历史滥用记录 |
| **vpnapi.io** | `vpnapi` | 需免费 Key（1000/天） | 并发单查 | `vpn` / `proxy` / `tor` / `relay` | 专注 VPN/代理识别 |
| **ipapi.is** | `ipapi_is` | 可选 Key | 并发单查 | 机房/代理/VPN/Tor/滥用/移动网络 | 备选综合检测源 |
| **自定义 JSON** | `custom` | 自定义 | 并发单查 | 支持任意 URL 模板 + 点号 JSON 路径映射 | 自行接入任意第三方接口 |

> 💡 **CleanIP 省额度技巧**：CleanIP 免费版每天 20 个不同 IP（重复 IP 不扣额度）。在「设置 → IP 纯净度源」填入 `cip_...` 密钥并设置「单次最大查询数 = 15~20」，ClashBench 会自动**先按下载速度排序，把最快的唯一出口 IP 优先交给 CleanIP 检测**，其余自动交由备用源补全，同时缓存 24 小时。

---

## ⚡ 可替换测速源与扩展

1. **零代码替换**：点击网页右上角 **「⚙ 设置 / 检测源管理 → 测速源管理」**，即可直接修改测速 URL、单次下载上限、测速时长，或新增自定义测速直链，也可编辑根目录生成的 `config.yaml`（参考 [config.example.yaml](config.example.yaml)）。
2. **代码级扩展**：在 `clashbench/speedtest/providers.py` 中继承 `BaseSpeedTester` 并调用 `register_speedtester("my_tester", factory)` 即可接入任意自定义测速协议。

---

## 🏷️ 导出节点重命名模板变量

在筛选导出栏支持自由组合以下变量（默认：`{flag} {name} | {speed} | {ip_type} | 风险{risk}`）：

| 变量 | 含义示例 | 变量 | 含义示例 |
| :--- | :--- | :--- | :--- |
| `{flag}` | 国旗 Emoji（`🇺🇸`） | `{speed}` | 平均速度（`25.4MB/s`） |
| `{country}` | 国家名（`United States`） | `{peak}` | 峰值速度（`31.2MB/s`） |
| `{cc}` | 国家代码（`US`） | `{latency}` | 延迟（`42ms`） |
| `{city}` | 城市（`Los Angeles`） | `{ip_type}` | IP 类型（`原生住宅` / `机房IP`） |
| `{name}` | 原节点名称 | `{risk}` | 风险分（0–100，越低越干净） |
| `{index}` | 序号（`01`, `02`...） | `{purity}` | 纯净分（0–100，越高越干净） |
| `{grade}` | 纯净等级（`A+`~`F`） | `{ip}` / `{asn}` | 出口 IP / ASN 编号 |

---

## 📁 项目结构

```text
ClashBench/
├── .github/workflows/release.yml # 三平台自动构建与 GitHub Releases 发布工作流
├── build.py                     # 跨平台 PyInstaller + Mihomo 便携打包脚本
├── start.bat                    # Windows 一键安装依赖并启动
├── start.sh                     # macOS / Linux 一键安装依赖并启动
├── run.py                       # 服务入口（自动检测端口冲突）
├── config.example.yaml          # 配置模板（运行后自动生成本地 config.yaml）
├── requirements.txt             # Python 依赖清单
├── clashbench/
│   ├── config.py                # 跨平台路径自动发现与配置管理
│   ├── clash_source.py          # Clash Verge / 本地 YAML / 订阅导入解析
│   ├── mihomo_runner.py         # 模式 A 独立 Mihomo 进程与多槽位调度
│   ├── engine.py                # 分阶段并发测试引擎与 SSE 事件推送
│   ├── exporter.py              # 筛选器、智能重命名与 YAML/CSV/HTML 导出
│   ├── unlock.py                # 可选 AI / 流媒体解锁探测
│   ├── speedtest/               # 可替换测速抽象层与内置测速源
│   ├── purity/                  # 10 种 IP 纯净度源 + SQLite 本地缓存
│   └── web/
│       ├── app.py               # FastAPI 后端 API 与 SSE 流
│       └── static/index.html    # 零构建单页实时 Web 看板
└── tests/
    └── test_core.py             # 单元测试与端到端集成测试
```

---

## ❓ 常见问题 (FAQ)

- **Q：启动后提示找不到 `mihomo` 内核怎么办？**  
  A：如果你没有安装 Clash Verge Rev / Mihomo Party，请下载 `mihomo` 可执行文件，然后打开页面右上角 **「⚙ 设置 → Clash 与并发设置」**，把 `mihomo.exe`（或 `mihomo`）的完整路径填进去并保存即可。
- **Q：为什么没有安装 Clash Verge 也能用？**  
  A：点击订阅栏右侧的 **「📥 导入 YAML / 链接」**，直接上传本地 `.yaml` 文件或粘贴 Clash 订阅链接即可测试和导出。
- **Q：为什么测试不会影响我现在正在用的网络/Clash？**  
  A：ClashBench 启动的是独立临时目录与随机端口的后台 Mihomo 进程，不开启 TUN、不修改系统代理、不触碰你主 Clash 的配置与策略组，测试结束自动清理退出。
- **Q：我的订阅、测试结果或 API Key 会上传到外部吗？**  
  A：所有配置文件（`config.yaml`）、缓存与测试记录（`data/`）均仅保存在你的本机，Web 服务默认仅监听 `127.0.0.1`。

---

## ⚠️ 免责声明

本项目仅供个人网络质量诊断、学习与研究用途，请严格遵守所在地区的法律法规及第三方检测接口的服务条款与频率限制。

## 📄 License

本项目基于 [MIT License](LICENSE) 开源。
