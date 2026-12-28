---
title: NMEA 0183 与 GNSS 定位故障排查
source: https://gpsd.gitlab.io/gpsd/NMEA.html
source_label: GPSD — NMEA Revealed
tags: NMEA, GGA, GNSS, HDOP, 校验和, 天线, 定位
---

## NMEA 0183 校验和

GNSS 模块常通过 UART 输出 NMEA 0183 文本语句，格式为 `$<talker><sentence>,<fields>*<HH>`。星号后的两位十六进制数是校验和：对 `$` 与 `*` 之间所有字符（包括逗号）做 **8 位 XOR**。

例如 `$GNGGA,...,*47`：只计算 `$` 后到 `*` 前的字符。校验失败说明该语句在生成或传输中被破坏，可能来自噪声、波特率偏差、接线或模块异常；若大量语句校验失败并伴随 `E-UART-FRAMING`，应优先排查 UART 链路，而不是直接换天线。

## GGA 字段怎么读

GGA 语句的典型格式：

```text
$--GGA,hhmmss.ss,Lat,N/S,Lon,E/W,quality,numSV,HDOP,alt,M,geoid,M,age,station*hh
```

- `quality`：定位质量。`0` = 无效/无定位，`1` = GPS SPS，`2` = DGPS，`4` = RTK fixed，`5` = RTK float，`6` = 估算/航位推算等。
- `numSV`：参与解算的卫星数。
- `HDOP`：水平精度因子，数值越小越好；很大或 `99.99` 通常表示无有效定位。

若 GGA 的 quality 为 0、卫星数为 0，或 CAN 状态帧显示 `fix=NO_FIX`、`satellites=0`，应优先考虑天线、遮挡、射频干扰、模块供电与配置，而不是先怀疑飞控算法。

## GNSS 无定位（no fix）常见原因

- 天线未连接、接头松动、天线损坏或被金属遮挡；
- 室内/遮挡环境、多路径，或图传/4G 发射机等射频干扰；
- GNSS 模块供电不足、电源纹波或地线异常；
- 飞控与 GNSS 模块之间的 UART 参数/协议配置不一致；
- 卫星几何差、HDOP 升高，冷启动尚未完成搜星；
- 模块初始化未完成或固件异常。

## 排查步骤

1. 检查天线位置、朝向、连接器是否拧紧/插紧；移到开阔处做 A/B 对比。
2. 对照 GNSS 模块原始 NMEA `$GNGGA`（quality、numSV、HDOP）与飞控 CAN 状态帧，确认是模块本身无定位还是飞控侧解析问题。
3. 检查模块供电（电压、纹波）和 UART 连接；核对波特率与协议配置。
4. 排查射频干扰：暂时关闭图传/4G 模块看是否恢复；让天线远离电机线和图传天线。
5. 复核飞控 failsafe（例如 GNSS 丢失动作），日志中的 `W-FS-GNSS-LOSS` 是保护动作的结果，不一定是根因。
6. 记录修复前后的 `fix_type / satellites / HDOP` 对照结果。
