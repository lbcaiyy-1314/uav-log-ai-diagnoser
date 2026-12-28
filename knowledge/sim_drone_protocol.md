---
title: SIM-DRONE X1 模拟协议与故障码（虚构）
source: knowledge/sim_drone_protocol.md
source_label: 项目自写模拟协议（非真实厂商协议）
tags: SIM-DRONE, 模拟协议, 错误码, CAN, 0x101, 0x201, 0x301, 0x302, candump
---

## 声明：完全虚构

**SIM-DRONE X1 是本项目为演示而虚构的机型与协议**，不对应任何真实无人机、飞控、ESC 或厂商；日志和数值全部由 `scripts/generate_samples.py` 合成。真实设备问题请以对应厂商的协议文档、DBC 和手册为准。

## 日志格式

UART 文本行（行号就是原始文件的行号，注释行 `#` 不参与解析）：

```text
[2026-12-20 10:00:03.250] [ERROR] [GNSS ] E-GNSS-NOFIX fix=0 satellites=0
```

- 方括号依次为：时间戳（UTC 模拟时间）、等级（INFO/WARN/ERROR）、模块名、消息。
- 故障码形如 `E-GNSS-NOFIX`、`W-FS-GNSS-LOSS`（E/W 前缀 + 大写单词）。

CAN 日志行采用 SocketCAN `candump` 默认风格：

```text
(1766224800.100000) can0 201#0205051E00000000
```

时间戳是 UTC epoch 秒，`can0` 为接口名，`201` 是 3 位十六进制标准 ID，`#` 后为数据字节（每字节两个十六进制字符）。

## UART 等级与模拟故障码表

| 故障码 | 级别 | 含义 |
|---|---|---|
| `E-GNSS-NOFIX` | ERROR | GNSS 报告无有效定位（fix=0、satellites=0） |
| `W-GNSS-HDOP` | WARN | 水平精度因子 HDOP 偏高（定位精度下降） |
| `W-EKF-YAW-VAR` | WARN | EKF 偏航角方差升高（航向估计不确定） |
| `E-EKF-FUSE-DEGRADED` | ERROR | EKF 融合退化/不可用 |
| `E-UART-FRAMING` | ERROR | UART 检测到 framing/parity 错误计数 |
| `W-UART-OVERRUN` | WARN | UART 接收溢出（rx_overrun 上升） |
| `W-GNSS-NMEA-CRC` | WARN | GNSS NMEA 语句校验失败计数升高 |
| `E-ESC-TIMEOUT` | ERROR | 未在超时时间内收到指定 ESC 的遥测 |
| `W-CAN-BUS-WARN` | WARN | CAN 控制器错误计数（tx_err/rx_err）升高 |
| `W-MOTOR-OUTPUT-LIMIT` | WARN | 电机输出被限幅/置零 |
| `W-FS-GNSS-LOSS` | WARN | GNSS 丢失触发 failsafe 动作 |
| `W-FS-ESC-LOSS` | WARN | ESC 遥测丢失触发 failsafe 动作 |
| `W-PWR-LOW` | WARN | 供电电压低于告警阈值（`threshold_mv`） |
| `E-PWR-BROWNOUT` | ERROR | 供电电压跌破欠压阈值（brownout） |
| `E-SYS-WATCHDOG` | ERROR | 系统看门狗复位/复位原因记录 |

## CAN 报文定义（模拟）

| CAN ID | 名称 | DLC | 字段布局（little-endian） |
|---|---|---|---|
| `0x101` | `FC_HEARTBEAT` | 8 | byte0 `mode`（0=BOOT,1=STANDBY,2=POSCTL,3=AUTO_MISSION,4=LAND,5=FAILSAFE）；byte1 `armed`（0/1）；byte2–3 `uptime_s`（uint16，秒）；其余保留 |
| `0x201` | `GNSS_STATUS` | 8 | byte0 `fix_type`（0=NO_FIX,1=2D_FIX,2=3D_FIX,3=DGPS,4=RTK_FIXED）；byte1 `satellites`（uint8）；byte2 `hdop_x10`（HDOP × 10）；其余保留 |
| `0x301` | `ESC_TELEMETRY` | 8 | byte0 `esc_id`；byte1 `temp_c`（°C）；byte2–3 `rpm`（uint16）；byte4 `current_a_x10`（A × 10）；byte5 `voltage_v_x10`（V × 10）；byte6 `fault_flags`（bit0=OVERCURRENT, bit1=OVERTEMP, bit2=STALL）；byte7 保留 |
| `0x302` | `POWER_BUS` | 8 | byte0–1 `voltage_mv`（uint16，mV）；byte2–3 `current_ma`（uint16，mA）；byte4 `flags`（bit0=LOW_VOLTAGE, bit1=BROWNOUT, bit2=OVERCURRENT）；byte5–7 保留 |

> 说明：本模拟协议的 `fix_type` 是 CAN 状态枚举（0=NO_FIX, 1=2D_FIX, 2=3D_FIX, 3=DGPS, 4=RTK_FIXED），与 NMEA GGA 的 `quality` 字段不是同一套编码；两者只用于互相印证“有无有效定位”。

示例解读（均来自合成日志）：

- `can0 201#0000000000000000` → `fix=NO_FIX`, `satellites=0`, `hdop=0.0`。
- `can0 302#1040E02E00000000` → `voltage_mv=16400`（16.40 V），`current_ma=12000`（12.0 A），`flags=0`。
- `can0 301#002AF11379A00000` → `esc_id=0`, `temp_c=42`, `rpm=5105`, `current_a=12.1`, `voltage_v=16.0`, `fault_flags=0`。

## 如何合成日志

```powershell
python scripts/generate_samples.py
```

脚本会重写 `samples/*.log` 与 `samples/sim_drone.dbc`，所有数值均来自固定种子的模拟场景，可复现。
