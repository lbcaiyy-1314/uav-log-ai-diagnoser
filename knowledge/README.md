# 知识库说明

本目录是 RAG（检索增强生成）使用的本地知识库，全部为项目自写内容，参考公开资料整理，**不包含任何公司内部文档、真实日志或客户数据**。

| 文件 | 主题 | 主要参考 |
|---|---|---|
| `can_bus_basics.md` | CAN 帧、candump、终端电阻与物理层排查 | Kvaser CAN Protocol Tutorial、Linux SocketCAN |
| `uart_errors.md` | UART 帧错误、溢出、波特率与接线排查 | UART 公开资料（Wikipedia 等） |
| `nmea_and_gnss.md` | NMEA 校验、GGA 字段、GNSS 无定位排查 | GPSD — NMEA Revealed |
| `uav_fault_playbook.md` | 飞控日志判读与 GNSS/ESC/供电/串口排障手册 | PX4 Safety (Failsafe) 配置文档（参考） |
| `sim_drone_protocol.md` | SIM-DRONE X1 虚构模拟协议、故障码与 CAN 报文定义 | 项目自写（虚构） |

## 来源与引用

- 各文档 front matter 的 `source` / `source_label` 是主要参考链接，便于核对公开标准；正文为项目自写的中文摘要与排障笔记。
- `SIM-DRONE X1` 为虚构演示机型，不对应任何真实厂商。
- 公开文档仅作学习/演示用途；本项目代码采用 MIT License。
- 检索：`logdoctor/rag.py` 的 BM25（中文字符 bigram + ASCII 词元）。引用来源会随诊断结果展示。
