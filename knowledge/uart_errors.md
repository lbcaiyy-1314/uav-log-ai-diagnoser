---
title: UART 串口错误与链路排查
source: https://en.wikipedia.org/wiki/Universal_asynchronous_receiver-transmitter
source_label: Wikipedia — Universal asynchronous receiver-transmitter
tags: UART, framing error, overrun, 波特率, 共地, 串口, NMEA
---

## UART 帧与常见参数

UART 是异步串行通信：空闲为高电平，起始位拉低，随后按 LSB-first 发送数据位，可选校验位，最后是停止位（高电平）。最常见的配置是 **115200 8N1**（115200 baud、8 数据位、无校验、1 停止位）。

硬件接线要点：TX 接对方 RX，RX 接对方 TX，**必须共地（GND）**。TTL 电平常为 3.3 V 或 5 V，不能直接和 RS-232 的 ±电平混接；电平不匹配、接反、虚接、线太长或未屏蔽都会造成误码。

## Framing error / Parity error / Overrun 是什么

- **Framing error（帧错误）**：接收端在预期的停止位位置没有采样到高电平，常见原因是波特率不匹配、TX/RX 接触不良、地线缺失或干扰毛刺。日志中的模拟故障码 `E-UART-FRAMING` 表示接收端记录了这类错误。
- **Parity error（校验错误）**：奇偶校验位不符合约定，常见于噪声、长度不匹配或两端格式配置不一致。
- **Overrun（溢出）**：接收 FIFO 中的字节还没被读走，新字节又到了（溢出计数上升）。可能来自软件读取不及时、流控缺失或异常多的垃圾字节。模拟日志中对应 `W-UART-OVERRUN`。

## 波特率不匹配与接线问题

波特率不匹配时，采样点逐渐漂移，会出现周期性帧错误、乱码和无法解析的行；如果日志里同时出现 NMEA 校验失败（`W-GNSS-NMEA-CRC`）、帧错误和未解析的乱码行，应先排查 **UART 物理链路/配置**，而不是直接判定 GNSS 模块或天线坏了。

常见原因：

- 飞控与模块两端波特率或数据格式不一致（例如一端 115200、另一端 9600）；
- TX/RX 接反或杜邦线虚接；没有共地；
- 3.3 V 与 5 V 电平不兼容、边沿过缓；
- 线缆过长、未屏蔽，与电机三相线或图传走线捆在一起；
- 供电纹波大、地弹，导致接收端误判。

## UART 链路排障步骤

1. 核对两端串口参数（波特率、数据位、校验、停止位）和协议配置是否一致。
2. 检查 TX/RX 交叉、GND 共地；重新插拔/更换杜邦线、接插件。
3. 观察 `framing_errors`、`rx_overrun`、NMEA 校验失败是否随时间、振动或加油门出现，缩小干扰源。
4. 用示波器或逻辑分析仪测 TX 波形与位宽：例如 115200 baud 的 1 位约为 8.68 µs；检查边沿、电平与噪声。
5. 做 A/B 对照：换短屏蔽线、降低波特率临时测试，或把线远离电机/ESC/图传。
6. 如果 UART 链路恢复后仍持续出现 `E-GNSS-NOFIX`，再按 GNSS 天线、供电与模块本身继续排查。
