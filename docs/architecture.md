# 架构与设计说明

## 1. 设计目标

把“硬件联调时读懂一段日志”的经验拆成一条可解释、可测试的 AI 应用流水线：

1. **确定性解析**：先把日志变成带原始行号的结构化事件，不让 LLM 直接数行号。
2. **证据约束生成**：RAG 只提供候选知识片段；Prompt 要求模型只依据日志原文与候选片段。
3. **服务端校验**：模型输出的证据行号、引文、引用编号必须真实可回查，非法结果被丢弃或整体回退。
4. **离线可演示**：没有 API Key 或网络异常时仍有确定性规则引擎可用，并明确标注模式。
5. **安全边界**：只使用公开标准/自写笔记/合成日志；不内置 Key、不使用公司材料。

## 2. 数据流

```text
原始文本
  │
  ├─ parsers.parse_log ──► ParsedLog { lines, events[], issues[] }
  │      ├─ UART_RE：时间戳/等级/模块/消息/错误码
  │      ├─ CAN_RE：candump ID#DATA → bytes → protocol.decode_can()
  │      └─ NMEA checksum → ParseIssue(kind="nmea_checksum")
  │
  ├─ rag.build_query(parsed) ─► 错误码 + 异常 UART 行 + 异常 CAN 信号 + 解析问题
  │      └─ BM25(search) → Top-5 hits（同一文档最多 2 块）
  │
  ├─ 无 Key / 失败 ─► diagnostics.diagnose_offline(parsed, hits)
  │      ├─ 4 条规则加权打分 + 信号特征加分/惩罚
  │      ├─ 按优先级收集证据行 + 解析问题
  │      └─ 输出统一 JSON
  │
  └─ 有 Key ─► llm.build_messages(parsed, hits)
         ├─ call_llm：POST {base_url}/chat/completions
         ├─ _extract_json（容错 ```json）
         └─ validate_diagnosis：line/quote/citation 校验
                └─ 无有效证据 → LLMError → 回退离线规则
```

## 3. 关键设计取舍

### 3.1 为什么自己写解析器与 BM25（不用 LangChain/向量库）

- 日志协议解析是确定性规则，必须保留**原始行号**并显式记录坏行；框架封装反而会让证据对齐变模糊。
- 24 个知识块的小库用 BM25 足够、完全离线、可解释；中文采用字符 bigram，`E-GNSS-NOFIX` 这类故障码保留为单个英文词元。后续可无痛换成 BM25 + embedding 混合检索。
- 运行时唯一第三方依赖是 Streamlit，降低部署门槛。

### 3.2 证据校验规则

LLM 输出的每条 `evidence` 必须满足：

- `line` 是整数且 `1 ≤ line ≤ len(lines)`；
- 该行不是空行/注释；
- 模型 `quote` 如与原始行不一致，用**原始行**替换并记录 warning；
- 重复行去重；
- 若校验后没有任何有效证据，拒绝整份 LLM 结果并回退离线。

`citations` 只允许出现在本次 RAG 候选片段编号集合中，不在集合中的引用被剔除并 warning。

### 3.3 离线规则得分（启发式）

- 每个故障码命中给固定权重（如 `E-GNSS-NOFIX` +3.0、`W-FS-GNSS-LOSS` +3.0）；
- 多次出现同错误码有小幅加成；
- 专属信号特征加/减分：例如 CAN 0x201 变为 `NO_FIX` +2.0；同时出现 `E-UART-FRAMING`/`W-GNSS-NMEA-CRC` 时 GNSS 规则 −5.0（所以在场景 03 中根因是 UART 链路而不是 GNSS）；
- ESC 规则额外识别“某个 esc_id 超时后没有遥测帧，而其它 ESC 仍持续上报”→ +2.5；
- 电源规则额外识别 CAN 0x302 低压/ BROWNOUT 标志、`reset_reason=BROWNOUT`、0x101 `uptime_s` 回退；
- 最高分低于 4.0 → 输出“未发现明确故障特征”（正常样本不误报）。

置信度：`min(0.95, 0.58 + 0.04 × score)`，仅作排序用的启发式分数。

### 3.4 4 条规则与主要惩罚/加成

| 规则 | 主故障码 | 专属信号加成 | 惩罚 |
|---|---|---|---|
| `gnss_loss` | E-GNSS-NOFIX、W-FS-GNSS-LOSS、E-EKF-FUSE-DEGRADED、W-EKF-YAW-VAR、W-GNSS-HDOP | CAN 0x201 `fix=NO_FIX` 或 `satellites=0` +2.0 | 同时出现 UART 帧错误或 NMEA CRC 失败 −5.0 |
| `esc_timeout` | E-ESC-TIMEOUT、W-FS-ESC-LOSS、W-MOTOR-OUTPUT-LIMIT、W-CAN-BUS-WARN | 超时 esc_id 在超时后无 0x301，其它 ESC 仍上报 +2.5 | — |
| `uart_link` | E-UART-FRAMING、W-UART-OVERRUN、W-GNSS-NMEA-CRC | 不可解析行每个 +0.8（上限 3.0）、NMEA 校验失败每个 +1.0（上限 2.0） | — |
| `power_brownout` | E-PWR-BROWNOUT、W-PWR-LOW、E-SYS-WATCHDOG | CAN 0x302 <11 V +2.0、BROWNOUT 标志 +1.5、uptime 回退 +1.5、boot reset_reason=BROWNOUT +3.0 | — |

## 4. 模块职责

| 模块 | 职责 |
|---|---|
| `logdoctor/models.py` | `LogEvent` / `ParseIssue` / `ParsedLog` 数据类与统计 |
| `logdoctor/protocol.py` | `SIM-DRONE X1` 虚构协议解码；`encode_*` 用于合成日志生成 |
| `logdoctor/parsers.py` | UART 正则解析、candump 解析、NMEA XOR 校验、解析问题记录 |
| `logdoctor/knowledge.py` | front matter 元数据 + 按二级标题切块，稳定编号 `K01…` |
| `logdoctor/rag.py` | tokenizer（英文词 + 中文 bigram）、BM25、查询构造、检索 |
| `logdoctor/diagnostics.py` | 离线规则表、加权打分、证据链生成、置信度 |
| `logdoctor/llm.py` | BYOK 配置、system/user Prompt、urllib 调用、JSON 解析与严格校验 |
| `logdoctor/pipeline.py` | `analyze_log` 编排，LLM 失败回退，`AnalysisOutcome` |
| `logdoctor/report.py` | Markdown / JSON 报告渲染 |
| `app.py` | Streamlit 前端：输入、BYOK 设置、结果卡片、明细展开、下载 |
| `diagnose.py` | CLI：离线或 `--llm`（环境变量/本地 .env） |

## 5. 运行模式

- `offline`：不传 `llm_config`，完全本地确定性运行。
- `llm`：传入带 key 的 `LLMConfig`，调用 `POST {base_url}/chat/completions`；输出经 `validate_diagnosis`。
- `llm_fallback`：LLM 出错/无有效证据，回退离线规则；`outcome.error` 记录不含 Key 的错误信息；页面显示黄色提示。

## 6. 测试覆盖

- 解析：UART 字段、级别归一化、行号保留、CAN 解码、扩展 ID、DLC 错误、NMEA 校验、5 个样例计数。
- RAG：24 块加载、中文 bigram/故障码 token、CAN/NMEA/UART 目标文档召回、同文档最多 2 块。
- 规则：5 样例预期规则、证据行号/逐字引文、特定证据存在、正常不误报、确定性。
- LLM：Prompt 含行号/候选片段、无 API Key 泄露、fenced JSON 提取、confidence 截断、越界行号丢弃、引文替换、非法引用剔除、HTTP 401 错误信息不含 Key、LLM 失败自动回退、无有效证据回退。
- 集成/CLI/报告：JSON roundtrip、Markdown 含证据与引用、`diagnose.py` 离线与缺 Key 时的报错。
