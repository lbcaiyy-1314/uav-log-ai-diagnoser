---
title: 无人机飞控故障日志排障手册（自写笔记）
source: https://docs.px4.io/v1.16/en/config/safety
source_label: PX4 — Safety (Failsafe) Configuration（参考）
tags: failsafe, GNSS, ESC, 遥测, 欠压, brownout, 飞控, 排障步骤
---

## 日志判读总原则

1. **安全第一**：先断电、拆桨、在地面测试；任何日志诊断结论都不能替代现场检查与安全规程。
2. **按时间线找第一个异常**，区分根因和后果：`W-FS-*` 表示 failsafe 动作，通常是保护性响应，而不是根因本身。
3. **UART 日志与 CAN 帧交叉验证**：同一个故障应当有两种证据相互印证（例如 UART 报 `E-GNSS-NOFIX`，CAN 0x201 显示 `fix=NO_FIX`）。
4. 关注异常出现的时机、重复次数、是否只影响局部节点；只有一条孤立告警时应谨慎下结论。
5. 结论只写“可能根因 + 证据 + 下一步”，不确定就明确写不确定。

## GNSS 丢失（E-GNSS-NOFIX / W-FS-GNSS-LOSS）

**典型证据**：`E-GNSS-NOFIX` 重复出现（fix=0、satellites=0），HDOP 升高（`W-GNSS-HDOP`），CAN 0x201 的 GNSS_STATUS 变为 `fix=NO_FIX, satellites=0`，随后出现 `W-FS-GNSS-LOSS`、EKF 融合退化/偏航方差升高（`E-EKF-FUSE-DEGRADED`、`W-EKF-YAW-VAR`）。

**更可能的原因**：GNSS 天线/卫星信号受阻或受干扰（遮挡、多路径、图传/电机干扰、天线接触）；其次是模块供电或连接异常；再次是配置/协议不匹配。若同时出现 `E-UART-FRAMING`、`W-UART-OVERRUN`、`W-GNSS-NMEA-CRC`，优先怀疑 UART 链路。

**下一步**：检查天线与朝向、去开阔处 A/B；对比 `$GNGGA` 原始输出；测模块供电与 UART；复核 failsafe 动作；记录 `fix_type/satellites/HDOP` 的变化。

## ESC 遥测超时 / 电机输出受限（E-ESC-TIMEOUT / W-CAN-BUS-WARN / W-FS-ESC-LOSS）

**典型证据**：某个 `esc_id` 的 `E-ESC-TIMEOUT` 反复出现；`W-CAN-BUS-WARN`（tx_err/rx_err 增大）；`W-MOTOR-OUTPUT-LIMIT`；空速/电机输出受限；`W-FS-ESC-LOSS` 触发 failsafe。CAN 帧中可看到某个 ESC 的 0x301 遥测中断，而其它 ESC 仍有 0x301 帧。

**更可能的原因**：单个 ESC 节点的 CAN 分支线束/接插件接触不良；该 ESC 供电（BEC/电源线）异常；ESC 过流/过温/堵转保护；飞控 CAN 接口或共地问题。若所有 ESC 同时超时，则更像整条 CAN 总线或终端电阻问题。

**下一步**：断电测 CAN_H–CAN_L 约 60 Ω；检查 ESC 2 的分支线与接插件；检查 BEC 电压与负载；核对 CAN 错误计数；与其它 ESC 对调做 A/B 验证。

## UART 乱码 / NMEA 校验失败（E-UART-FRAMING / W-UART-OVERRUN / W-GNSS-NMEA-CRC）

**典型证据**：`E-UART-FRAMING`（framing/parity errors 上升）、`W-UART-OVERRUN`（rx_overrun 上升）、`W-GNSS-NMEA-CRC`（NMEA 校验失败计数），以及无法解析的乱码行。**这组现象是 UART 链路问题的强信号**，即使后面出现 `E-GNSS-NOFIX` 也应先查 UART。

**更可能的原因**：两端波特率/格式不一致、TX/RX 虚接、缺少共地、电平不匹配、线太长/受干扰、供电噪声。

**下一步**：核对 115200 8N1 等串口参数；检查共地与线束；示波器/逻辑分析仪看波形；降低波特率或换屏蔽线 A/B；修复后再确认 GNSS 是否仍有 `E-GNSS-NOFIX`。

## 欠压与飞控重启（W-PWR-LOW / E-PWR-BROWNOUT / E-SYS-WATCHDOG）

**典型证据**：`W-PWR-LOW`（voltage_mv 低于 threshold_mv）、`E-PWR-BROWNOUT`、CAN 0x302 POWER_BUS 电压骤降且 flags 出现 `LOW_VOLTAGE`/`BROWNOUT`、`E-SYS-WATCHDOG reset_reason=BROWNOUT`、重新启动后的 BOOT 行 `reset_reason=BROWNOUT`，以及 0x101 心跳中的 `uptime_s` 归零/变小。

**更可能的原因**：电池电量低/老化内阻大导致大电流瞬态压降；BEC/电源模块功率余量不足或过热；电源线/接插件压降大；负载异常过流。应以电压和电流的时间线为准，不要只凭单条重启日志下结论。

**下一步**：检查电池单节电压与内阻；检查电池→电源→飞控/ESC 的线径、焊点、XT60 压接；核对 BEC 额定电流与余量；示波器抓取欠压瞬态；地面长时测试并复核复位原因。

## 结论措辞与证据

- 写成“最可能 / 其次可能是”，并给出证据行号；不要把启发式分数当成绝对概率。
- 引用知识库条目并附来源；不要编造数据手册页码或行号。
- 能写清“目前日志不足以确认”的问题，不要强行下结论。
- 本手册是项目自写排障笔记，参考公开文档（如 PX4 failsafe 配置文档）；“SIM-DRONE X1”与全部错误码均为模拟演示，不对应任何真实厂商。
