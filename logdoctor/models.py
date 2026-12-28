"""数据模型：解析事件、解析异常、解析结果。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class LogEvent:
    """一条已结构化的日志事件（UART 行或 CAN 帧）。"""

    line_no: int
    raw: str
    source: str  # "UART" | "CAN"
    ts: Optional[float] = None
    ts_text: str = ""
    level: str = "INFO"
    module: str = ""
    message: str = ""
    code: Optional[str] = None
    can_id: Optional[int] = None
    can_name: str = ""
    dlc: Optional[int] = None
    data: bytes = b""
    signals: dict[str, Any] = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)


@dataclass
class ParseIssue:
    """无法解析或校验失败的行——不静默丢弃。"""

    line_no: int
    raw: str
    reason: str
    kind: str = "unparsed"  # unparsed | nmea_checksum | malformed_can


@dataclass
class ParsedLog:
    raw_text: str
    lines: list[str]
    events: list[LogEvent]
    issues: list[ParseIssue]

    @property
    def uart_events(self) -> list[LogEvent]:
        return [e for e in self.events if e.source == "UART"]

    @property
    def can_events(self) -> list[LogEvent]:
        return [e for e in self.events if e.source == "CAN"]

    def stats(self) -> dict[str, int]:
        errors = sum(1 for e in self.events if e.level in ("ERROR", "FATAL"))
        warnings = sum(1 for e in self.events if e.level == "WARN")
        codes = {e.code for e in self.events if e.code}
        can_ids = {e.can_id for e in self.can_events if e.can_id is not None}
        return {
            "total_lines": len(self.lines),
            "events": len(self.events),
            "uart_events": len(self.uart_events),
            "can_frames": len(self.can_events),
            "errors": errors,
            "warnings": warnings,
            "issues": len(self.issues),
            "error_codes": len(codes),
            "can_ids": len(can_ids),
        }
