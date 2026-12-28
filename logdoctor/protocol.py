"""SIM-DRONE X1 模拟协议：CAN 信号解码与模拟日志编码。

注意：SIM-DRONE X1 是完全虚构的演示机型与协议，不对应任何真实厂商；
字段布局写在 knowledge/sim_drone_protocol.md 中，仅用于本项目合成日志。
"""

from __future__ import annotations

from typing import Any

MODE_NAMES: dict[int, str] = {
    0: "BOOT",
    1: "STANDBY",
    2: "POSCTL",
    3: "AUTO_MISSION",
    4: "LAND",
    5: "FAILSAFE",
}
MODE_BY_NAME = {v: k for k, v in MODE_NAMES.items()}

FIX_TYPE_NAMES: dict[int, str] = {
    0: "NO_FIX",
    1: "2D_FIX",
    2: "3D_FIX",
    3: "DGPS",
    4: "RTK_FIXED",
}
FIX_TYPE_BY_NAME = {v: k for k, v in FIX_TYPE_NAMES.items()}

POWER_FLAGS = ["LOW_VOLTAGE", "BROWNOUT", "OVERCURRENT"]
ESC_FAULT_FLAGS = ["OVERCURRENT", "OVERTEMP", "STALL"]

MESSAGE_NAMES: dict[int, str] = {
    0x101: "FC_HEARTBEAT",
    0x201: "GNSS_STATUS",
    0x301: "ESC_TELEMETRY",
    0x302: "POWER_BUS",
}


def _bits_to_names(value: int, names: list[str]) -> list[str]:
    return [name for bit, name in enumerate(names) if value & (1 << bit)]


def decode_can(can_id: int, data: bytes) -> dict[str, Any]:
    """把一帧模拟 CAN 数据解码成具名信号字典；未知 ID 返回空字典。"""

    if can_id == 0x101 and len(data) >= 4:  # FC_HEARTBEAT
        return {
            "mode": MODE_NAMES.get(data[0], f"UNKNOWN({data[0]})"),
            "mode_id": data[0],
            "armed": bool(data[1]),
            "uptime_s": int.from_bytes(data[2:4], "little"),
        }
    if can_id == 0x201 and len(data) >= 3:  # GNSS_STATUS
        return {
            "fix_type": data[0],
            "fix": FIX_TYPE_NAMES.get(data[0], f"UNKNOWN({data[0]})"),
            "satellites": data[1],
            "hdop": round(data[2] / 10.0, 1),
        }
    if can_id == 0x301 and len(data) >= 7:  # ESC_TELEMETRY
        return {
            "esc_id": data[0],
            "temp_c": data[1],
            "rpm": int.from_bytes(data[2:4], "little"),
            "current_a": round(data[4] / 10.0, 1),
            "voltage_v": round(data[5] / 10.0, 1),
            "fault_flags": data[6],
            "faults": _bits_to_names(data[6], ESC_FAULT_FLAGS),
        }
    if can_id == 0x302 and len(data) >= 5:  # POWER_BUS
        return {
            "voltage_mv": int.from_bytes(data[0:2], "little"),
            "voltage_v": round(int.from_bytes(data[0:2], "little") / 1000.0, 2),
            "current_ma": int.from_bytes(data[2:4], "little"),
            "current_a": round(int.from_bytes(data[2:4], "little") / 1000.0, 1),
            "flags": data[4],
            "flags_set": _bits_to_names(data[4], POWER_FLAGS),
        }
    return {}


def describe_signals(can_id: int, signals: dict[str, Any]) -> str:
    """生成适合在日志/界面中展示的简短信号描述。"""

    if not signals:
        return ""
    if can_id == 0x101:
        return (
            f"mode={signals['mode']} armed={1 if signals['armed'] else 0} "
            f"uptime={signals['uptime_s']}s"
        )
    if can_id == 0x201:
        return (
            f"fix={signals['fix']} sats={signals['satellites']} "
            f"hdop={signals['hdop']:.1f}"
        )
    if can_id == 0x301:
        faults = "|".join(signals.get("faults") or []) or "none"
        return (
            f"esc={signals['esc_id']} temp={signals['temp_c']}C rpm={signals['rpm']} "
            f"current={signals['current_a']}A voltage={signals['voltage_v']}V faults={faults}"
        )
    if can_id == 0x302:
        flags = "|".join(signals.get("flags_set") or []) or "none"
        return (
            f"{signals['voltage_v']:.2f}V {signals['current_a']}A flags={flags}"
        )
    return ""


# ---------------------------------------------------------------------------
# 编码辅助函数：供 scripts/generate_samples.py 生成合成日志（不是诊断路径）
# ---------------------------------------------------------------------------


def encode_heartbeat(mode: int | str, armed: bool, uptime_s: int) -> bytes:
    mode_id = MODE_BY_NAME[mode] if isinstance(mode, str) else mode
    return bytes([mode_id, 1 if armed else 0]) + int(uptime_s).to_bytes(2, "little") + bytes(4)


def encode_gnss_status(fix_type: int | str, satellites: int, hdop: float) -> bytes:
    fix_id = FIX_TYPE_BY_NAME[fix_type] if isinstance(fix_type, str) else fix_type
    return bytes([fix_id, max(0, min(255, int(satellites))), int(round(hdop * 10))]) + bytes(5)


def encode_esc_telemetry(
    esc_id: int,
    temp_c: int,
    rpm: int,
    current_a: float,
    voltage_v: float,
    fault_flags: int = 0,
) -> bytes:
    return (
        bytes([esc_id, int(temp_c)])
        + int(rpm).to_bytes(2, "little")
        + bytes([int(round(current_a * 10)), int(round(voltage_v * 10)), fault_flags, 0])
    )


def encode_power_bus(voltage_mv: int, current_ma: int, flags: int = 0) -> bytes:
    return (
        int(voltage_mv).to_bytes(2, "little")
        + int(current_ma).to_bytes(2, "little")
        + bytes([flags, 0, 0, 0])
    )
