# UAV Log Doctor · 无人机 / 设备日志 AI 诊断助手

> 把 UART / CAN 日志变成一条可回查的**证据链**：结构化解析 → RAG 检索公开规范与排障手册 → LLM 给出「可能根因 + 证据行号 + 下一步排查」→ 服务端校验证据真实性。
>
> **数据声明：仅使用公开标准与 100% 合成的模拟日志（SIM-DRONE X1 为虚构机型），不包含任何公司代码、真实日志、客户数据或 API Key。**

![GNSS 场景演示](docs/screenshots/demo-gnss.png)

## 为什么这个项目不一样

| 常见日志助手 | UAV Log Doctor |
|---|---|
| 把整段日志丢给大模型，让它“猜” | 先做确定性解析：**行号 / 时间戳 / 级别 / 错误码 / CAN ID / DLC / 解码信号** |
| 模型自由发挥，无法复核 | 每条证据必须通过校验：**行号在日志中存在、引文逐字一致、引用来自候选知识片段** |
| 没网/没 Key 就演示不了 | **离线规则引擎**给出同构结果（5 个合成样例 5/5 命中），LLM 失败自动回退 |
| 只懂 AI 或只懂硬件 | **SocketCAN candump 解析 + 模拟 CAN 协议解码 + BM25 RAG + BYOK LLM + Streamlit** |
| 可能泄露真实数据 | 冻结的合成日志 + 公开参考资料 + 自有排障笔记；无任何真实设备数据 |

## 核心能力

- **UART 文本解析**：时间戳、级别、模块、错误码、键值信息；兼容带日期/仅时间；无法解析的乱码行保留行号并标记原因。
- **CAN 帧解析**：SocketCAN `candump` 格式（`(ts) iface ID#DATA`，标准/扩展 ID、DLC、数据校验），按模拟协议解码 `FC_HEARTBEAT / GNSS_STATUS / ESC_TELEMETRY / POWER_BUS`。
- **NMEA 校验**：识别 `$GNGGA,...*HH`，验证 XOR 校验和；校验失败行同时作为解析问题和证据候选。
- **本地 RAG**：24 个知识块，BM25 + 中文 bigram + 错误码词元，同一文档最多入选 2 块保证来源多样性；引用带 `Kxx` 编号、标题、章节、来源链接。
- **离线规则引擎**：GNSS 丢失 / ESC CAN 遥测超时 / UART 链路误码 / 供电欠压重启 四类故障规则 + 正常对照组；输出与 LLM 完全同构的 JSON。
- **LLM BYOK**：支持 DeepSeek、OpenAI 与任意 OpenAI 兼容接口；由**访问者自行填写自己的 API Key**，只保存在当前浏览器会话内存，不写盘、不提交、不写日志；无 Key 走离线模式。
- **证据校验器**：LLM 返回的行号越界、引文不一致、引用不存在等情况会被丢弃/修正并显示告警；无有效证据时拒绝结果并回退离线规则。
- **报告导出**：Streamlit 单页（根因卡片、证据高亮、排查步骤、引用来源、解析明细）+ CLI + Markdown / JSON 报告。

## 5 个合成演示场景

| 场景 | 合成日志 | 离线引擎命中根因 | 关键证据（原始行号） |
|---|---|---|---|
| 01 GNSS 定位丢失 | `samples/01_gnss_loss.log` | GNSS 天线/卫星信号受阻或受干扰 | L17 `E-GNSS-NOFIX`、L19 CAN 0x201 `NO_FIX`、L22 `W-FS-GNSS-LOSS` |
| 02 ESC CAN 遥测超时 | `samples/02_esc_timeout.log` | 单个 ESC 的 CAN 分支线束/接插件接触不良 | L16 `E-ESC-TIMEOUT`、L18 其它 ESC 仍在遥测、L25 `W-CAN-BUS-WARN` |
| 03 UART 链路误码 | `samples/03_uart_link_glitch.log` | UART 波特率/接线/共地不良（不是先换天线） | L10 `E-UART-FRAMING`、L11 `W-UART-OVERRUN`、L12 `W-GNSS-NMEA-CRC`、L13 NMEA 校验失败、L14 乱码行 |
| 04 供电欠压重启 | `samples/04_power_brownout.log` | 电池/ BEC 瞬态压降导致 Brownout 重启 | L14 `W-PWR-LOW`、L16 `E-PWR-BROWNOUT`、L17 CAN 0x302 `BROWNOUT`、L20 BOOT `reset_reason=BROWNOUT`、L21 uptime 复位 |
| 05 正常飞行对照组 | `samples/05_normal_flight.log` | 未发现明确故障（不误报） | 无 |

> 每个样例与“预期根因 + 必含证据”的对应关系在 `scripts/eval_cases.py` 中固化，可一键回归。

![ESC 遥测超时场景](docs/screenshots/demo-esc.png)

## 快速开始

要求：Python 3.10+（已在 Python 3.12 测试）。运行时唯一第三方依赖是 Streamlit。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

打开 <http://localhost:8501>。页面首屏会自动加载场景 01 并展示离线诊断结果；切换示例 → 点击「开始诊断」即可。

### 命令行（无界面）

```powershell
# 离线规则诊断（不需要网络/Key）
python diagnose.py samples/01_gnss_loss.log
python diagnose.py samples/02_esc_timeout.log --out report.md --json result.json

# 可选：调用自己的 LLM（BYOK）
# 复制 .env.example 为 .env，填入自己的 UAV_LLM_API_KEY（.env 已在 .gitignore）
python diagnose.py samples/01_gnss_loss.log --llm
```

### LLM BYOK 说明

- 网页右侧选择 DeepSeek / OpenAI / 自定义，填写**自己的** API Key（或留空走离线模式）。
- Key 只用于当前会话的模型请求，不会写入仓库、不会出现在 URL、不会由本项目记录。
- 公开部署后每个访问者用自己的 Key；不需要在仓库或 Streamlit secrets 里放任何 Key。
- 真实模型调用效果取决于所选模型与 Key。请求/响应解析与证据校验路径已用 mock HTTP 单元测试覆盖；**本仓库未包含或测试任何真实 API Key**。
- 任何 LLM 错误（401/超时/网络异常/返回非法 JSON/证据全部无效）都会自动回退离线规则，并在页面显示原因。

## 架构

```mermaid
flowchart LR
    A["原始日志<br/>UART 文本 + candump CAN"] --> B["解析器<br/>行号 · 时间戳 · 级别 · 错误码<br/>CAN ID/DLC/信号解码 · NMEA 校验"]
    B --> C["结构化事件表 + ParseIssue"]
    B --> D["检索查询构造<br/>错误码 + 异常信号 + 解析问题"]
    D --> E["BM25 索引<br/>24 个知识块"]
    E --> F["Top-5 片段 (K01…)"]
    C --> G["离线规则引擎<br/>4 类故障规则 + 阈值"]
    F --> G
    C --> H["LLM 提示词<br/>带行号原文 + 关键事件 + 候选片段"]
    F --> H
    H --> I["OpenAI 兼容 /chat/completions<br/>(BYOK)"]
    I --> J["证据校验器<br/>行号存在 · 引文逐字一致<br/>引用 ∈ 候选片段"]
    G --> J
    J --> K["统一诊断 JSON<br/>summary / possible_causes / evidence<br/>next_steps / citations / limitations"]
    K --> L["Streamlit 单页 · CLI · Markdown/JSON 报告"]
```

更多设计说明见 [docs/architecture.md](docs/architecture.md)。

### 代码结构

```text
uav-log-ai-diagnoser/
├── app.py                      # Streamlit 单页前端（暗色主题、证据高亮、导出）
├── diagnose.py                 # CLI（离线 / --llm BYOK）
├── logdoctor/
│   ├── models.py               # LogEvent / ParseIssue / ParsedLog 数据模型
│   ├── protocol.py             # SIM-DRONE X1 虚构协议：CAN 解码与编码
│   ├── parsers.py              # UART + candump 解析、NMEA XOR 校验
│   ├── knowledge.py            # 知识库 front matter + 章节切块
│   ├── rag.py                  # 中文 bigram BM25 索引、查询构造
│   ├── diagnostics.py          # 离线规则引擎：打分、证据链、下一步
│   ├── llm.py                  # OpenAI 兼容客户端、Prompt、JSON/证据校验
│   ├── pipeline.py             # 解析 → 检索 → LLM/离线 → 回退
│   └── report.py               # Markdown / JSON 报告
├── knowledge/                  # 5 篇自写文档，共 24 个可检索知识块
│   ├── can_bus_basics.md
│   ├── uart_errors.md
│   ├── nmea_and_gnss.md
│   ├── uav_fault_playbook.md
│   └── sim_drone_protocol.md
├── samples/                    # 5 个合成日志 + sim_drone.dbc
├── scripts/
│   ├── generate_samples.py     # 可复现地生成全部合成日志
│   └── eval_cases.py           # 5 个场景的离线回归评估
├── tests/                      # unittest：42 个测试
├── docs/                       # 架构说明、截图
├── .streamlit/config.toml      # 暗色主题
├── .env.example                # 仅 CLI 可选使用；无任何真实 Key
├── .gitignore
├── LICENSE                     # MIT
├── README.md
└── requirements.txt            # streamlit==1.69.0
```

## 测试与评估

```powershell
python -m unittest discover -s tests -v
python scripts/eval_cases.py
```

- **42 个单元测试**：UART/CAN/NMEA 解析、证据行号与引文逐字一致、根因命中、正常样本不误报、BM25 检索、LLM 响应校验（越界行号/伪造引文/非法引用被剔除）、HTTP 错误不泄露 Key、LLM 失败自动回退、CLI、报告格式。
- `scripts/eval_cases.py`：**5/5** 合成样例命中预期根因与必含证据。
- 浏览器端到端：用 Streamlit `AppTest` 与真实服务 + Playwright/Chrome 渲染验证启动、点击「开始诊断」、截图（`docs/screenshots/`）。
- 复现合成数据：`python scripts/generate_samples.py`（固定时间基准 `2026-12-20 10:00:00 UTC`）。

## 隐私与安全边界

- **不包含公司代码、真实日志、客户数据**：全部样例由脚本合成；`SIM-DRONE X1` 及故障码是虚构演示协议，不对应任何厂商。
- **不内置 API Key**：前端输入框为密码类型，仅存于当前会话内存；`.env` 被忽略；`requirements.txt` 只有 Streamlit。
- **提示注入/幻觉防护**：解析器只做格式/协议解析，不执行日志文本中的指令；LLM 输出经过服务端结构、行号、引文与引用校验，非法证据被拒绝并回退离线规则。
- **公开仓库边界**：`lbcaiyy-1314/AI` 等私有仓库内容不会因本仓库公开而暴露；本仓库仅含本项目自写代码、自写知识文档与合成数据。
- 公开演示页请勿粘贴真实设备/客户日志；本项目仅为日志诊断辅助，不能替代现场工程判断与飞行安全规程。

## 部署到 Streamlit Community Cloud（可选）

1. 将本仓库保持为 public（公开在线演示需要访问者能打开页面；仓库只含合成数据与公开代码）。
2. 登录 <https://share.streamlit.io> → **Create app** → 选择 `lbcaiyy-1314/uav-log-ai-diagnoser`，Branch `main`，Main file path `app.py`。
3. 不需要配置任何 Secrets：访问者使用自己的 Key，或直接使用离线规则模式。
4. 部署完成后把 `https://<your-app>.streamlit.app` 填到 GitHub About 的 Website 即可。

本地公开展示可直接 `streamlit run app.py` 后共享屏幕。

## 已知限制与后续方向

- 规则引擎的置信度是**启发式分数**，不是真实故障概率；LLM 输出也需要工程师结合现场复核。
- 目前只解析 4 个模拟 CAN 报文 + 自有 UART 错误码；真实项目应加载厂商 DBC/协议文档并扩展解码。
- BM25 的词面匹配对同义表达有限；后续可升级为 BM25 + embedding 混合检索、rerank，并用标注集评估 Recall@K。
- 可扩展：DBC 文件上传、串口/CAN 实时采集、ROS 2 bag / `rosout`/`diagnostic_msgs` 输入、更多故障场景、Human-in-the-loop 标注。
- 本项目为本地演示 Demo，未针对生产可靠性/高并发做工程化加固。

## 公开参考资料

- Kvaser — CAN Protocol Tutorial：<https://www.kvaser.com/can-protocol-tutorial/>
- Linux kernel — SocketCAN documentation：<https://www.kernel.org/doc/html/latest/networking/can.html>
- GPSD — NMEA Revealed：<https://gpsd.gitlab.io/gpsd/NMEA.html>
- PX4 — Safety (Failsafe) Configuration（参考）：<https://docs.px4.io/v1.16/en/config/safety>
- UART 公开资料：<https://en.wikipedia.org/wiki/Universal_asynchronous_receiver-transmitter>

知识库正文为项目自写摘要与排障笔记，参考链接仅用于核对公开资料；`SIM-DRONE X1` 全部为虚构。

## License

MIT © 2026 Cyrus liu
