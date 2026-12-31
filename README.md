# ⚡ ClashBench

<p align="center">
  <strong>轻量级本地 Clash / Mihomo 节点并发测速、多源 IP 纯净度检测与智能筛选导出工具</strong>
</p>

<p align="center">
  <a href="https://github.com/jayshen2/ClashBench/releases/latest">
    <img src="https://img.shields.io/github/v/release/jayshen2/ClashBench?label=Release&color=16a34a" alt="Latest Release" />
  </a>
  <img src="https://img.shields.io/badge/Core-Mihomo%20(Clash%20Meta)-0ea5e9" alt="Mihomo" />
  <img src="https://img.shields.io/badge/Web%20UI-FastAPI%20%2B%20SSE-10b981" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-6366f1" alt="Cross-platform" />
  <img src="https://img.shields.io/badge/License-MIT-f59e0b" alt="MIT License" />
</p>

<p align="center">
  <a href="https://github.com/jayshen2/ClashBench/releases/latest"><strong>📥 前往 Releases 下载开箱即用便携版（免装 Python &amp; 内置 Mihomo）</strong></a>
</p>

**ClashBench** 是一个纯本地运行的节点质量评估工作台：它会在后台拉起一个**完全独立的 Mihomo 内核进程**对你的 Clash 订阅节点进行**零干扰**并发测速、真实下载吞吐测试、多源 IP 纯净度/住宅/原生/风险分识别以及可选流媒体/AI 解锁检测，最后按你的条件一键重命名并导出可直接导入 Clash 的新 YAML 配置。

---

## ✨ 核心特性

- **📦 绿色便携、开箱即用**：[Releases](https://github.com/jayshen2/ClashBench/releases/latest) 提供 Windows / macOS / Linux 独立压缩包，**免装 Python、内置官方 Mihomo 内核**，解压双击即可使用。
- **🛡️ 零干扰独立内核（模式 A）**：后台隔离启动单个 `mihomo` 实例，通过多 `listeners` 槽位实现并发探测，**无需手动切换节点，完全不影响你正在使用的 Clash 代理**。
- **🧩 全协议原生兼容**：基于 Mihomo (Clash Meta) 内核，原生支持 `VLESS`、`Reality`、`AnyTLS`、`Hysteria2`、`TUIC`、`Shadowsocks`、`Trojan`、`VMess`、`WireGuard` 等全部主流协议。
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
- **🏷️ 条件筛选、智能重命名与多格式导出**：
  - 按存活状态、最低速度（MB/s）、最大延迟（ms）、最大风险分、仅住宅 IP、排除广播 IP、国家/关键词实时过滤；
  - 支持模板重命名（例如 `🇺🇸 节点01 | 25.4MB/s | 原生住宅 | 风险10`）；
  - 一键导出完整保留规则与策略组的 **Clash YAML**、Excel 友好的 **CSV**、以及可分享的独立 **HTML 报表**。

---

## 📥 下载与安装教程（新手推荐）

无需安装 Python，也无需单独下载 Mihomo，直接去 [GitHub Releases](https://github.com/jayshen2/ClashBench/releases/latest) 下载对应系统的便携压缩包即可：

| 系统与架构 | 下载文件 | 内含内容 |
| :--- | :--- | :--- |
| **Windows (64位 / x64)** | `ClashBench-v*-windows-x64.zip` | `ClashBench.exe` + `mihomo.exe` + 配置模板 |
| **macOS (Apple Silicon / M1–M4)** | `ClashBench-v*-macos-arm64.tar.gz` | `ClashBench` + `mihomo` + 配置模板 |
| **Linux (64位 / x64)** | `ClashBench-v*-linux-x64.tar.gz` | `ClashBench` + `mihomo` + 配置模板 |

### Windows 使用步骤

1. **下载并完整解压**：下载 `ClashBench-v*-windows-x64.zip`，右键选择 **「全部解压缩」** 到一个独立文件夹（例如 `ClashBench`）。
   > ⚠️ 请勿在压缩包预览窗口里直接双击运行，否则无法保存配置且找不到同目录的 `mihomo.exe`。
2. **双击运行**：进入解压后的文件夹，双击 **`ClashBench.exe`**。
   - 首次运行如弹出蓝色 **Windows Defender SmartScreen（「Windows 已保护你的电脑」）**，点击 **「更多信息」→「仍要运行」**（因开源软件未购买商业代码签名证书）。
   - 启动后会自动弹出控制台窗口，并在 1 秒后自动打开浏览器面板：`http://127.0.0.1:8765`。
3. **退出软件**：直接关闭黑色控制台窗口，或在窗口内按 `Ctrl + C`，后台隔离的 Mihomo 进程会自动清理退出。

### macOS 使用步骤

1. 下载 `ClashBench-v*-macos-arm64.tar.gz` 并解压到任意文件夹。
2. 打开「终端（Terminal）」，进入解压目录并执行：

```bash
# 首次运行移除 macOS 下载隔离属性并赋予可执行权限（仅首次需要）
xattr -cr .
chmod +x ClashBench mihomo

# 启动 ClashBench（自动打开浏览器）
./ClashBench
```

### Linux 使用步骤

```bash
tar -xzf ClashBench-v*-linux-x64.tar.gz
cd ClashBench-v*-linux-x64
chmod +x ClashBench mihomo
./ClashBench
```

> 💡 **绿色便携与升级说明**：
> - 所有本地配置（`config.yaml`）与缓存/上传记录（`data/`）均保存在程序同级目录，不会污染系统目录；
> - 移动文件夹到其他位置后，程序会自动重新识别同级目录的 `mihomo` 内核；
> - 升级新版本时，下载新版压缩包并将新版 `ClashBench` 与 `mihomo` 覆盖到原目录即可，原有 `config.yaml` 与 `data/` 完整保留。

---

## 🧭 保姆级使用教程（4 步优选节点）

### 第 1 步：选择或导入订阅

打开 `http://127.0.0.1:8765` 后，在页面顶部订阅栏选择要测试的节点来源（三选一）：

- **方式 A（自动读取本机 Clash）**：如果你本机安装了 Clash Verge Rev / Mihomo Party / FlClash，下拉框会自动列出你当前正在使用的订阅，直接选中即可。
- **方式 B（上传本地 YAML）**：点击 **「📥 导入 YAML / 链接」**，选择本机的 Clash `.yaml` / `.yml` 配置文件上传。
- **方式 C（粘贴订阅链接）**：点击 **「📥 导入 YAML / 链接」**，粘贴你的 Clash 订阅 URL 在线拉取。

### 第 2 步：按需勾选检测项目

在顶栏快速配置本次测试策略（默认配置已适合 90% 场景，直接点开始即可）：

- **下载测速**：默认开启（内置 Cloudflare / Hetzner / OVH，遇到 CF Workers 节点会自动切换备用测速源）。
- **IP 纯净度**：默认开启，使用免 Key 的 `IPPure`（自动降级 `IPQuery`），可在下拉框一键切换任意其他 9 种检测源。
- **高延迟自动跳过**：默认开启（`> 1000ms` 跳过测速与纯净度检测），大订阅能提速数倍；如需全量检测可取消勾选或调大阈值。
- **AI / 流媒体解锁**：按需勾选（支持 ChatGPT / Claude / Gemini / Netflix / TikTok）。
- **进阶设置**：点击右上角 **「⚙ 设置 / 检测源管理」** 可调整并发数、自定义测速 URL、填写 CleanIP / ProxyCheck / AbuseIPDB 等 API Key 或指定自定义 Mihomo 内核路径。

### 第 3 步：开始并发测试并实时查看结果

点击 **「▶ 开始测试」** 后，ClashBench 会在后台自动拉起独立 Mihomo 进程并按 3 个阶段执行（页面实时流式刷新，不影响你本机上网）：

```mermaid
flowchart LR
    A["订阅节点列表"] --> B["独立 Mihomo 内核 (N 个并发槽位)"]
    B --> C["阶段 1：高并发探测<br/>连通性 · 延迟 · 出口 IP · 可选解锁"]
    C --> D["阶段 2：低并发真实测速<br/>避免抢带宽，测得真实速率"]
    D --> E["阶段 3：去重 IP 纯净度<br/>24h 缓存 → 主源 → 自动降级"]
    E --> F["筛选 · 智能重命名 · 导出"]
```

测试表格中可直观对比每个节点的 **延迟（ms）**、**平均/峰值下载速度（MB/s）**、**落地地区与出口 IP**、**IP 类型（原生住宅 / 住宅IP / 机房IP / 广播IP）**、**风险分（0–100，越低越干净）** 与 **解锁状态**。

### 第 4 步：筛选、智能重命名并导出回 Clash

测试完成后，在筛选导出栏按需组合条件：

- **场景示例 1 — 日常高速主力**：勾选「仅存活」+ 最低速度 `5 MB/s` + 最大延迟 `300 ms`
- **场景示例 2 — AI / 账号注册纯净节点**：勾选「仅存活」+ 最大风险分 `25` +「仅住宅 IP」+「排除广播 IP」
- **重命名模板**：默认 `{flag} {name} | {speed} | {ip_type} | 风险{risk}`（导出后节点名如 `🇺🇸 节点01 | 25.4MB/s | 原生住宅 | 风险10`）
- **一键导出**：
  - **导出 Clash YAML**：完整保留原订阅的规则与策略组，并可自动生成「🏆 优选节点」分组，直接导入 Clash Verge / Mihomo Party 即可使用；
  - **导出 CSV / HTML 报表**：方便用 Excel 二次分析或分享测速结果。

---

## 🔍 内置 IP 纯净度检测源对比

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

## 💻 源码运行与开发者打包指南

如果你希望修改源码、二次开发或自行构建：

### 1. 源码启动（需 Python 3.10+）

```bash
git clone https://github.com/jayshen2/ClashBench.git
cd ClashBench
```

- **Windows**：双击 [`start.bat`](start.bat)（自动创建 `.venv`、安装依赖并打开浏览器）
- **macOS / Linux**：`chmod +x start.sh && ./start.sh`
- **手动启动**：

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

常用命令行参数（便携版与源码版均适用）：
- `--port 9000`：指定监听端口（默认 `8765`，若端口被占用会自动顺延）
- `--host 127.0.0.1`：指定监听地址
- `--no-browser`：启动后不自动弹出浏览器

### 2. 本地打包便携软件

使用根目录的 [`build.py`](build.py) 一键生成当前系统的独立可执行文件与含 Mihomo 内核的便携压缩包：

```bash
pip install -r requirements.txt pyinstaller
python build.py --download-mihomo --archive
```

其他常用打包选项：
- `python build.py --mihomo-path /path/to/mihomo --archive`：捆绑本地已有的 Mihomo 二进制文件
- `python build.py --no-mihomo --archive`：仅打包 ClashBench 可执行程序（不捆绑 Mihomo）

打包产物会输出到 `dist/` 目录（例如 `dist/ClashBench-v1.1.0-windows-x64.zip`）。

### 3. 自动构建并发布新版 GitHub Release

仓库已配置 [`.github/workflows/release.yml`](.github/workflows/release.yml)，发布新版本只需三步：

1. 更新 [`clashbench/__init__.py`](clashbench/__init__.py) 中的 `__version__` 并提交；
2. 打版本标签并推送：
   ```bash
   git tag -a v1.2.0 -m "Release v1.2.0"
   git push origin main
   git push origin v1.2.0
   ```
3. GitHub Actions 将自动运行单元测试、并行构建 Windows / macOS / Linux 便携包、对每个产物做真实启动烟雾测试，并自动发布到 GitHub Releases（附带 `SHA256SUMS.txt`）。

### 4. 可替换测速源与代码扩展

- **零代码替换**：在网页右上角 **「⚙ 设置 / 检测源管理 → 测速源管理」** 直接修改或新增自定义测速直链，或编辑同级目录的 `config.yaml`（参考 [`config.example.yaml`](config.example.yaml)）。
- **代码级扩展**：在 [`clashbench/speedtest/providers.py`](clashbench/speedtest/providers.py) 中继承 `BaseSpeedTester` 并调用 `register_speedtester("my_tester", factory)` 即可接入自定义测速逻辑。

---

## 📁 项目结构

```text
ClashBench/
├── .github/workflows/release.yml # 三平台自动测试、构建与 Releases 发布工作流
├── build.py                     # 跨平台 PyInstaller + Mihomo 便携打包脚本
├── start.bat                    # Windows 源码一键启动脚本
├── start.sh                     # macOS / Linux 源码一键启动脚本
├── run.py                       # 服务入口（自动检测端口冲突与防重复启动）
├── config.example.yaml          # 配置模板（运行后自动生成本地 config.yaml）
├── requirements.txt             # Python 依赖清单
├── clashbench/
│   ├── config.py                # 跨平台路径自动发现（兼容打包与便携模式）
│   ├── clash_source.py          # Clash Verge / 本地 YAML / 订阅链接解析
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

- **Q：Windows 双击 `ClashBench.exe` 提示「Windows 已保护你的电脑」或杀毒软件提醒怎么办？**  
  A：PyInstaller 打包的未签名开源程序常会触发 Windows SmartScreen 提醒，点击 **「更多信息」→「仍要运行」** 即可。本项目全部源码与 [GitHub Actions 构建日志](https://github.com/jayshen2/ClashBench/actions) 完全公开，也支持自行用 `python build.py` 本地打包。
- **Q：macOS 打开提示「无法验证开发者」或「文件已损坏」怎么办？**  
  A：在终端进入解压目录执行 `xattr -cr . && chmod +x ClashBench mihomo`，再运行 `./ClashBench` 即可。
- **Q：下载便携版还需要自己装 Python 或 Clash / Mihomo 吗？**  
  A：都不需要！Releases 便携包已经内置独立可执行程序与官方 Mihomo 内核；如果你电脑上没有安装 Clash Verge，只需在网页里点击 **「📥 导入 YAML / 链接」** 即可开始测速和导出。
- **Q：源码运行提示找不到 `mihomo` 内核怎么办？**  
  A：如未安装 Clash Verge Rev / Mihomo Party，可从 [MetaCubeX/mihomo Releases](https://github.com/MetaCubeX/mihomo/releases) 下载对应平台的 `mihomo` 放到 ClashBench 根目录，或在网页 **「⚙ 设置 → Clash 与并发设置」** 中填入路径并保存。
- **Q：为什么测试不会影响我现在正在用的网络/Clash？**  
  A：ClashBench 启动的是独立临时目录与随机端口的后台 Mihomo 进程，不开启 TUN、不修改系统代理、不触碰你主 Clash 的配置与策略组，测试结束自动清理退出。
- **Q：我的订阅、测试结果或 API Key 会上传到外部吗？**  
  A：所有配置文件（`config.yaml`）、缓存与测试记录（`data/`）均仅保存在你的本机，Web 服务默认仅监听 `127.0.0.1`。

---

## ⚠️ 免责声明

本项目仅供个人网络质量诊断、学习与研究用途，请严格遵守所在地区的法律法规及第三方检测接口的服务条款与频率限制。

## 📄 License

本项目基于 [MIT License](LICENSE) 开源。
