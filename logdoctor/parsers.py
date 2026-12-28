"""UART 文本日志与 SocketCAN/candump 日志解析器。

设计原则：
- 保留原始行号（证据行号必须能对回原文）；
- 容错：不认识的/乱码行不静默丢弃，记录为 ParseIssue；
- 只做“格式解析 + 模拟协议解码”，不下诊断结论（诊断在 diagnostics.py）。
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .models import LogEvent, ParsedLog, ParseIssue
from .protocol import MESSAGE_NAMES, decode_can, describe_signals

# [2026-12-20 10:00:00.100] [ERROR] [GNSS ] E-GNSS-NOFIX fix=0 satellites=0
UART_RE = re.compile(
    r"^\[(?P<ts>[^\]]+)\]\s*\[(?P<level>[A-Za-z]+)\s*\]\s*\[(?P<module>[^\]]*?)\s*\]\s*(?P<msg>.*)$"
)

# (1766224800.100000) can0 201#0205051E00000000
# 也支持无时间戳：can0 201#0205051E00000000 / 0x201#0205
CAN_RE = re.compile(
    r"^(?:\((?P<ts>\d+(?:\.\d+)?)\)\s+)?(?P<iface>[A-Za-z0-9_.-]+)\s+"
    r"(?P<id>(?:0x)?[0-9A-Fa-f]+)#(?P<data>[0-9A-Fa-f]*)\s*$"
)

CODE_RE = re.compile(r"\b([EWIF]-[A-Z0-9]+(?:-[A-Z0-9]+)+)\b")
NMEA_SENTENCE_RE = re.compile(r"\$[A-Z]{2}[A-Z0-9]{3},[^\s]*\*[0-9A-Fa-f]{2}")

_UART_TS_FORMATS = (
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S",
    "%H:%M:%S.%f",
    "%H:%M:%S",
)


def verify_nmea_checksum(sentence: str) -> tuple[bool, int, int]:
    """计算 NMEA 0183 的 XOR 校验和。

    返回 (是否一致, 计算值, 语句中声明的值)。格式：$....*HH
    """

    text = sentence.strip()
    star = text.rfind("*")
    if not text.startswith("$") or star < 1 or len(text) < star + 3:
        return False, 0, 0
    try:
        claimed = int(text[star + 1 : star + 3], 16)
    except ValueError:
        return False, 0, 0
    calc = 0
    for ch in text[1:star]:
        calc ^= ord(ch)
    return calc == claimed, calc, claimed


def _parse_uart_timestamp(ts_text: str) -> float | None:
    s = ts_text.strip()
    for fmt in _UART_TS_FORMATS:
        try:
            dt = datetime.strptime(s, fmt)
        except ValueError:
            continue
        if fmt.startswith("%H"):
            dt = dt.replace(year=1970, month=1, day=1)
        return dt.replace(tzinfo=timezone.utc).timestamp()
    return None


def _canonical_utc(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def _decode_uart_line(line_no: int, raw: str, match: re.Match[str]) -> tuple[LogEvent, list[ParseIssue]]:
    issues: list[ParseIssue] = []
    ts_text = match.group("ts").strip()
    level = match.group("level").strip().upper()
    if level == "WARNING":
        level = "WARN"
    if level == "ERR":
        level = "ERROR"
    module = match.group("module").strip()
    message = match.group("msg").strip()
    code_match = CODE_RE.search(message)
    event = LogEvent(
        line_no=line_no,
        raw=raw,
        source="UART",
        ts=_parse_uart_timestamp(ts_text),
        ts_text=ts_text,
        level=level,
        module=module,
        message=message,
        code=code_match.group(1) if code_match else None,
    )

    nmea = NMEA_SENTENCE_RE.search(message)
    if nmea:
        sentence = nmea.group(0)
        ok, calc, claimed = verify_nmea_checksum(sentence)
        talker = sentence[1:6]
        event.signals["nmea"] = {
            "type": talker,
            "checksum_ok": ok,
            "sentence": sentence,
        }
        if not ok:
            issues.append(
                ParseIssue(
                    line_no=line_no,
                    raw=raw,
                    kind="nmea_checksum",
                    reason=(
                        f"NMEA {talker} 校验失败：按语句计算应为 0x{calc:02X}，"
                        f"语句声明为 0x{claimed:02X}"
                    ),
                )
            )
    return event, issues


def _decode_can_line(line_no: int, raw: str, match: re.Match[str]) -> tuple[LogEvent | None, list[ParseIssue]]:
    issues: list[ParseIssue] = []
    id_tok = match.group("id")
    data_hex = match.group("data")

    if len(data_hex) % 2 != 0 or len(data_hex) > 16:
        issues.append(
            ParseIssue(
                line_no=line_no,
                raw=raw,
                kind="malformed_can",
                reason=f"CAN 数据字段非法（{len(data_hex)} 个十六进制字符，应为偶数且 ≤16）",
            )
        )
        return None, issues

    if id_tok.lower().startswith("0x"):
        can_id = int(id_tok, 16)
        is_extended = can_id > 0x7FF
    else:
        can_id = int(id_tok, 16)
        is_extended = len(id_tok) > 3

    data = bytes.fromhex(data_hex) if data_hex else b""
    ts = float(match.group("ts")) if match.group("ts") else None
    can_name = MESSAGE_NAMES.get(can_id, "UNKNOWN")
    signals = decode_can(can_id, data) if can_id in MESSAGE_NAMES else {}
    flags: list[str] = []
    if can_id in MESSAGE_NAMES and not signals:
        flags.append("dlc_short")

    desc = describe_signals(can_id, signals)
    if not desc:
        desc = f"CAN ID=0x{can_id:X} DLC={len(data)} data={data.hex(' ').upper()}"

    event = LogEvent(
        line_no=line_no,
        raw=raw,
        source="CAN",
        ts=ts,
        ts_text=_canonical_utc(ts) if ts is not None else "",
        level="INFO",
        module=can_name,
        message=desc,
        can_id=can_id,
        can_name=can_name,
        dlc=len(data),
        data=data,
        signals=signals,
        flags=flags + (["extended_id"] if is_extended else []),
    )
    return event, issues


def parse_log(text: str) -> ParsedLog:
    """逐行解析混合 UART / CAN 日志。行号从 1 开始，对应原始文本行。"""

    lines = text.splitlines()
    events: list[LogEvent] = []
    issues: list[ParseIssue] = []

    for line_no, raw_line in enumerate(lines, start=1):
        raw = raw_line.rstrip("\r\n")
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue

        m = UART_RE.match(stripped)
        if m:
            event, line_issues = _decode_uart_line(line_no, stripped, m)
            events.append(event)
            issues.extend(line_issues)
            continue

        m = CAN_RE.match(stripped)
        if m:
            event, line_issues = _decode_can_line(line_no, stripped, m)
            if event is not None:
                events.append(event)
            issues.extend(line_issues)
            continue

        reason = "无法识别为 UART 或 CAN 日志行（可能为乱码、截断或不完整）"
        if "#" in stripped and not stripped.startswith("#"):
            reason = "疑似 CAN/candump 行但格式不完整，无法解析"
        issues.append(ParseIssue(line_no=line_no, raw=stripped, reason=reason, kind="unparsed"))

    return ParsedLog(raw_text=text, lines=lines, events=events, issues=issues)
