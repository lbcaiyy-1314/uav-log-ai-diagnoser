# -*- coding: utf-8 -*-
"""生成 100% 合成的 SIM-DRONE X1 演示日志与说明性 DBC 文件。

所有场景均为虚构，不对应任何真实机型或厂商；不含公司数据。
运行：python scripts/generate_samples.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from logdoctor.protocol import (  # noqa: E402
    encode_esc_telemetry,
    encode_gnss_status,
    encode_heartbeat,
    encode_power_bus,
)

T0 = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
SAMPLES = ROOT / "samples"


def uart(offset: float, level: str, module: str, message: str) -> str:
    t = T0 + timedelta(seconds=offset)
    return f"[{t.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}] [{level:<5}] [{module:<5}] {message}"


def can(offset: float, can_id: int, payload: bytes) -> str:
    ts = T0.timestamp() + offset
    return f"({ts:.6f}) can0 {can_id:03X}#{payload.hex().upper()}"


def gga(time_text: str, quality: int, sats: int, hdop: str, fixed: bool = True) -> str:
    if fixed:
        lat, ns, lon, ew = "3040.1234", "N", "10403.5678", "E"
    else:
        lat = ns = lon = ew = ""
    body = f"GNGGA,{time_text},{lat},{ns},{lon},{ew},{quality},{sats:02d},{hdop},120.0,M,-2.0,M,,"
    calc = 0
    for ch in body:
        calc ^= ord(ch)
    return f"${body}*{calc:02X}"


def bad_checksum(sentence: str) -> str:
    claimed = int(sentence[-2:], 16)
    return sentence[:-2] + f"{claimed ^ 0x5A:02X}"


def esc_frames(offset: float, values: list[tuple[int, int, int, float, float]]) -> list[str]:
    """values: (esc_id, temp_c, rpm, current_a, voltage_v)"""

    return [
        can(offset + i * 0.01, 0x301, encode_esc_telemetry(eid, temp, rpm, cur, volt))
        for i, (eid, temp, rpm, cur, volt) in enumerate(values)
    ]


def sample_01_gnss_loss() -> list[str]:
    lines: list[str] = []
    a = lines.append
    a("# SIM-DRONE X1 合成日志 · 场景 01：GNSS 定位丢失（100% 模拟数据，非真实飞行日志）")
    a(uart(0.100, "INFO", "BOOT", "boot firmware=simfc-1.4.2 reset_reason=POWER_ON"))
    a(uart(0.250, "INFO", "SENSOR", "gnss init uart=UART2 baud=115200"))
    a(can(0.300, 0x101, encode_heartbeat("STANDBY", False, 10)))
    a(uart(0.700, "INFO", "MODE", "armed=1 mode=POSCTL"))
    a(can(0.750, 0x101, encode_heartbeat("POSCTL", True, 125)))
    a(can(0.800, 0x201, encode_gnss_status("3D_FIX", 9, 1.0)))
    a(uart(0.850, "INFO", "GNSS", "nmea " + gga("100000.85", 1, 9, "1.0")))
    a(can(0.900, 0x302, encode_power_bus(16400, 12000, 0)))
    lines.extend(esc_frames(1.000, [
        (0, 42, 5120, 12.3, 16.1),
        (1, 44, 5040, 11.8, 16.1),
        (2, 45, 5010, 12.0, 16.1),
        (3, 43, 5050, 11.9, 16.1),
    ]))
    a(uart(2.100, "WARN", "GNSS", "W-GNSS-HDOP hdop=3.8 satellites=5"))
    a(can(2.110, 0x201, encode_gnss_status("3D_FIX", 5, 3.8)))
    a(uart(2.200, "WARN", "EKF", "W-EKF-YAW-VAR yaw_variance=0.92"))
    a(uart(3.250, "ERROR", "GNSS", "E-GNSS-NOFIX fix=0 satellites=0"))
    a(uart(3.260, "INFO", "GNSS", "nmea " + gga("100003.26", 0, 0, "99.99", fixed=False)))
    a(can(3.270, 0x201, encode_gnss_status("NO_FIX", 0, 0.0)))
    a(uart(4.600, "ERROR", "GNSS", "E-GNSS-NOFIX fix=0 satellites=0"))
    a(can(4.650, 0x201, encode_gnss_status("NO_FIX", 0, 0.0)))
    a(uart(5.000, "WARN", "FAILSAFE", "W-FS-GNSS-LOSS gnss_lost=1 action=LAND"))
    a(can(5.050, 0x101, encode_heartbeat("FAILSAFE", True, 129)))
    a(uart(5.100, "ERROR", "EKF", "E-EKF-FUSE-DEGRADED fusing=0"))
    a(can(5.200, 0x302, encode_power_bus(16100, 8500, 0)))
    a("# end of synthetic log")
    return lines


def sample_02_esc_timeout() -> list[str]:
    lines: list[str] = []
    a = lines.append
    a("# SIM-DRONE X1 合成日志 · 场景 02：ESC 2 的 CAN 遥测超时（100% 模拟数据，非真实飞行日志）")
    a(uart(0.100, "INFO", "BOOT", "boot firmware=simfc-1.4.2 reset_reason=POWER_ON"))
    a(uart(0.300, "INFO", "SENSOR", "esc init count=4"))
    a(can(0.350, 0x101, encode_heartbeat("STANDBY", False, 12)))
    a(uart(0.700, "INFO", "MODE", "armed=1 mode=POSCTL"))
    a(can(0.750, 0x101, encode_heartbeat("POSCTL", True, 240)))
    a(can(0.800, 0x302, encode_power_bus(16200, 18000, 0)))
    base = [(0, 42, 5100, 12.1, 16.1), (1, 44, 5050, 11.9, 16.1),
            (2, 46, 5120, 12.4, 16.1), (3, 43, 4980, 11.8, 16.1)]
    lines.extend(esc_frames(0.900, base))
    later = [(0, 42, 5110, 12.2, 16.1), (1, 45, 5040, 11.9, 16.1),
             (2, 47, 5130, 12.5, 16.1), (3, 43, 4990, 11.8, 16.1)]
    lines.extend(esc_frames(1.500, later))
    a(uart(2.000, "ERROR", "ESC", "E-ESC-TIMEOUT esc_id=2 timeout_ms=500"))
    a(can(2.050, 0x101, encode_heartbeat("POSCTL", True, 241)))
    lines.extend(esc_frames(2.100, [(0, 42, 5105, 12.1, 16.0), (1, 45, 5035, 11.8, 16.0), (3, 43, 4985, 11.7, 16.0)]))
    a(uart(2.600, "ERROR", "ESC", "E-ESC-TIMEOUT esc_id=2 timeout_ms=500"))
    lines.extend(esc_frames(2.650, [(0, 42, 5095, 12.0, 16.0), (1, 45, 5030, 11.8, 16.0), (3, 43, 4980, 11.7, 16.0)]))
    a(uart(2.700, "WARN", "CAN", "W-CAN-BUS-WARN tx_err=96 rx_err=32"))
    a(uart(2.760, "WARN", "MOTOR", "W-MOTOR-OUTPUT-LIMIT esc_id=2 output=0"))
    a(uart(3.000, "WARN", "FAILSAFE", "W-FS-ESC-LOSS esc_lost=1 action=LAND"))
    a(can(3.050, 0x101, encode_heartbeat("FAILSAFE", True, 243)))
    a(can(3.100, 0x302, encode_power_bus(16050, 21000, 0)))
    lines.extend(esc_frames(3.200, [(0, 42, 5085, 11.9, 15.9), (1, 45, 5025, 11.7, 15.9), (3, 43, 4975, 11.6, 15.9)]))
    a("# end of synthetic log")
    return lines


def sample_03_uart_link_glitch() -> list[str]:
    lines: list[str] = []
    a = lines.append
    a("# SIM-DRONE X1 合成日志 · 场景 03：UART 链路误码 / NMEA 校验失败（100% 模拟数据，非真实飞行日志）")
    a(uart(0.100, "INFO", "BOOT", "boot firmware=simfc-1.4.2 reset_reason=POWER_ON"))
    a(uart(0.250, "INFO", "SENSOR", "gnss init uart=UART2 baud=115200"))
    a(can(0.300, 0x101, encode_heartbeat("STANDBY", False, 8)))
    a(uart(0.500, "INFO", "GNSS", "nmea " + gga("100000.50", 1, 9, "1.0")))
    a(uart(0.700, "INFO", "MODE", "armed=1 mode=POSCTL"))
    a(can(0.750, 0x101, encode_heartbeat("POSCTL", True, 100)))
    a(can(0.800, 0x201, encode_gnss_status("3D_FIX", 9, 1.0)))
    a(can(0.850, 0x302, encode_power_bus(16200, 10000, 0)))
    a(uart(2.000, "ERROR", "UART", "E-UART-FRAMING framing_errors=37 parity_errors=0"))
    a(uart(2.050, "WARN", "UART", "W-UART-OVERRUN rx_overrun=12"))
    a(uart(2.100, "WARN", "GNSS", "W-GNSS-NMEA-CRC nmea_crc_fail=18/20"))
    valid_but_corrupted = bad_checksum(gga("100002.15", 0, 0, "99.99", fixed=False))
    a(uart(2.150, "INFO", "GNSS", "nmea " + valid_but_corrupted + "  <-- 校验和不匹配"))
    # 故意缺一个右括号的乱码/不完整行（无法解析，行号仍保留）
    a("[2026-12-20 10:00:02.160] [WARN ] [GNSS  $GNGGA,100002.16,3040.1234,N,10403.5678,E,0,00,99.99*")
    a(uart(2.300, "ERROR", "GNSS", "E-GNSS-NOFIX fix=0 satellites=0"))
    a(can(2.350, 0x201, encode_gnss_status("NO_FIX", 0, 0.0)))
    a(uart(2.800, "WARN", "FAILSAFE", "W-FS-GNSS-LOSS gnss_lost=1 action=LAND"))
    a(can(2.850, 0x101, encode_heartbeat("FAILSAFE", True, 103)))
    a(can(2.900, 0x302, encode_power_bus(16200, 9000, 0)))
    a("# end of synthetic log")
    return lines


def sample_04_power_brownout() -> list[str]:
    lines: list[str] = []
    a = lines.append
    a("# SIM-DRONE X1 合成日志 · 场景 04：供电瞬态跌落导致欠压重启（100% 模拟数据，非真实飞行日志）")
    a(uart(0.100, "INFO", "BOOT", "boot firmware=simfc-1.4.2 reset_reason=POWER_ON"))
    a(uart(0.250, "INFO", "SENSOR", "gnss init uart=UART2 baud=115200"))
    a(can(0.300, 0x101, encode_heartbeat("STANDBY", False, 305)))
    a(uart(0.700, "INFO", "MODE", "armed=1 mode=POSCTL"))
    a(can(0.750, 0x101, encode_heartbeat("POSCTL", True, 310)))
    a(can(0.800, 0x302, encode_power_bus(16400, 12000, 0)))
    lines.extend(esc_frames(0.900, [
        (0, 41, 5060, 12.0, 16.2), (1, 43, 5010, 11.8, 16.2),
        (2, 44, 4990, 11.9, 16.2), (3, 42, 5030, 11.7, 16.2),
    ]))
    a(can(4.500, 0x302, encode_power_bus(14800, 28000, 0)))
    a(can(5.000, 0x302, encode_power_bus(12400, 31000, 1)))
    a(uart(5.300, "WARN", "PWR", "W-PWR-LOW voltage_mv=10480 threshold_mv=14000"))
    a(can(5.350, 0x302, encode_power_bus(10480, 33000, 1)))
    a(uart(5.500, "ERROR", "PWR", "E-PWR-BROWNOUT voltage_mv=9150"))
    a(can(5.550, 0x302, encode_power_bus(9150, 34000, 3)))
    a(uart(5.600, "ERROR", "SYS", "E-SYS-WATCHDOG reset_reason=BROWNOUT"))
    a(uart(5.650, "WARN", "SYS", "brownout snapshot saved=1"))
    a(uart(6.900, "INFO", "BOOT", "boot firmware=simfc-1.4.2 reset_reason=BROWNOUT"))
    a(can(6.950, 0x101, encode_heartbeat("STANDBY", False, 1)))
    a(can(7.000, 0x302, encode_power_bus(16300, 500, 0)))
    a(uart(7.050, "INFO", "SENSOR", "gnss init uart=UART2 baud=115200"))
    a("# end of synthetic log")
    return lines


def sample_05_normal_flight() -> list[str]:
    lines: list[str] = []
    a = lines.append
    a("# SIM-DRONE X1 合成日志 · 场景 05：正常起降（对照组，100% 模拟数据）")
    a(uart(0.100, "INFO", "BOOT", "boot firmware=simfc-1.4.2 reset_reason=POWER_ON"))
    a(uart(0.250, "INFO", "SENSOR", "gnss init uart=UART2 baud=115200"))
    a(can(0.300, 0x101, encode_heartbeat("STANDBY", False, 398)))
    a(uart(0.500, "INFO", "GNSS", "nmea " + gga("100000.50", 1, 10, "0.9")))
    a(uart(0.700, "INFO", "MODE", "armed=1 mode=POSCTL"))
    a(can(0.750, 0x101, encode_heartbeat("POSCTL", True, 400)))
    a(can(0.800, 0x201, encode_gnss_status("3D_FIX", 10, 0.9)))
    a(can(0.850, 0x302, encode_power_bus(16200, 10000, 0)))
    lines.extend(esc_frames(0.900, [
        (0, 41, 5020, 11.8, 16.1), (1, 42, 5000, 11.7, 16.1),
        (2, 43, 5010, 11.8, 16.1), (3, 41, 4985, 11.6, 16.1),
    ]))
    a(uart(1.500, "INFO", "MODE", "disarmed mode=STANDBY"))
    a(can(1.550, 0x101, encode_heartbeat("STANDBY", False, 402)))
    a(can(1.600, 0x302, encode_power_bus(16300, 500, 0)))
    a("# end of synthetic log")
    return lines


DBC_TEXT = """VERSION ""

NS_ :
    NS_DESC_
    CM_
    BA_DEF_
    BA_
    VAL_
    CAT_DEF_
    CAT_
    FILTER
    BA_DEF_DEF_
    EV_DATA_
    ENVVAR_DATA_
    SGTYPE_
    SGTYPE_VAL_
    BA_DEF_SGTYPE_
    BA_SGTYPE_
    SIG_TYPE_REF_
    VAL_TABLE_
    SIG_GROUP_
    SIG_VALTYPE_
    SIGTYPE_VALTYPE_
    BO_TX_BU_
    BA_DEF_REL_
    BA_REL_
    BA_DEF_DEF_REL_
    BU_SG_REL_
    BU_EV_REL_
    BU_BO_REL_
    SG_MUL_VAL_

BS_:

BU_: FC GNSS ESC PDB

BO_ 257 FC_HEARTBEAT: 8 FC
 SG_ mode : 0|8@1+ (1,0) [0|255] "" ESC
 SG_ armed : 8|8@1+ (1,0) [0|1] "" ESC
 SG_ uptime_s : 16|16@1+ (1,0) [0|65535] "s" ESC

BO_ 513 GNSS_STATUS: 8 FC
 SG_ fix_type : 0|8@1+ (1,0) [0|255] "" ESC
 SG_ satellites : 8|8@1+ (1,0) [0|255] "" ESC
 SG_ hdop_x10 : 16|8@1+ (1,0) [0|255] "" ESC

BO_ 769 ESC_TELEMETRY: 8 ESC
 SG_ esc_id : 0|8@1+ (1,0) [0|255] "" FC
 SG_ temp_c : 8|8@1+ (1,0) [0|255] "degC" FC
 SG_ rpm : 16|16@1+ (1,0) [0|65535] "rpm" FC
 SG_ current_a : 32|8@1+ (0.1,0) [0|25.5] "A" FC
 SG_ voltage_v : 40|8@1+ (0.1,0) [0|25.5] "V" FC
 SG_ fault_flags : 48|8@1+ (1,0) [0|255] "" FC

BO_ 770 POWER_BUS: 8 PDB
 SG_ voltage_mv : 0|16@1+ (1,0) [0|65535] "mV" FC
 SG_ current_ma : 16|16@1+ (1,0) [0|65535] "mA" FC
 SG_ flags : 32|8@1+ (1,0) [0|255] "" FC

VAL_ 257 mode 0 "BOOT" 1 "STANDBY" 2 "POSCTL" 3 "AUTO_MISSION" 4 "LAND" 5 "FAILSAFE" ;
VAL_ 513 fix_type 0 "NO_FIX" 1 "2D_FIX" 2 "3D_FIX" 3 "DGPS" 4 "RTK_FIXED" ;
VAL_ 769 esc_id 0 "ESC0" 1 "ESC1" 2 "ESC2" 3 "ESC3" ;

CM_ "SIM-DRONE X1 是完全虚构的演示协议，不对应任何真实厂商或机型。";
CM_ BO_ 257 "FC_HEARTBEAT: mode(byte0), armed(byte1), uptime_s(uint16 LE)";
CM_ BO_ 513 "GNSS_STATUS: fix_type(byte0), satellites(byte1), hdop_x10(byte2)";
CM_ BO_ 769 "ESC_TELEMETRY: esc_id(byte0), temp_c(byte1), rpm(uint16 LE), current_a_x10(byte4), voltage_v_x10(byte5), fault_flags(byte6)";
CM_ BO_ 770 "POWER_BUS: voltage_mv(uint16 LE), current_ma(uint16 LE), flags(byte4)";
"""


def main() -> None:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    builders = [
        ("01_gnss_loss.log", sample_01_gnss_loss),
        ("02_esc_timeout.log", sample_02_esc_timeout),
        ("03_uart_link_glitch.log", sample_03_uart_link_glitch),
        ("04_power_brownout.log", sample_04_power_brownout),
        ("05_normal_flight.log", sample_05_normal_flight),
    ]
    for name, builder in builders:
        path = SAMPLES / name
        path.write_text("\n".join(builder()) + "\n", encoding="utf-8", newline="\n")
        print("wrote", path.relative_to(ROOT), "lines=", len(builder()))
    (SAMPLES / "sim_drone.dbc").write_text(DBC_TEXT, encoding="utf-8", newline="\n")
    print("wrote samples/sim_drone.dbc")


if __name__ == "__main__":
    main()
