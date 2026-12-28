# -*- coding: utf-8 -*-
"""离线规则引擎回归评估：5 个合成样例的预期根因 + 必须出现的证据。

运行：python scripts/eval_cases.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from logdoctor.diagnostics import diagnose_offline, rule_id_for  # noqa: E402
from logdoctor.knowledge import load_chunks  # noqa: E402
from logdoctor.parsers import parse_log  # noqa: E402
from logdoctor.rag import KnowledgeBase, retrieve  # noqa: E402

CASES: dict[str, dict] = {
    "01_gnss_loss.log": {
        "rule": "gnss_loss",
        "quote_contains": [
            "E-GNSS-NOFIX",
            "W-FS-GNSS-LOSS",
            "can0 201#",
            "E-EKF-FUSE-DEGRADED",
        ],
    },
    "02_esc_timeout.log": {
        "rule": "esc_timeout",
        "quote_contains": [
            "E-ESC-TIMEOUT",
            "W-CAN-BUS-WARN",
            "W-MOTOR-OUTPUT-LIMIT",
            "W-FS-ESC-LOSS",
            "can0 301#",
        ],
    },
    "03_uart_link_glitch.log": {
        "rule": "uart_link",
        "quote_contains": [
            "E-UART-FRAMING",
            "W-UART-OVERRUN",
            "W-GNSS-NMEA-CRC",
            "$GNGGA,100002.15",
            "[GNSS  $GNGGA",
        ],
    },
    "04_power_brownout.log": {
        "rule": "power_brownout",
        "quote_contains": [
            "W-PWR-LOW",
            "E-PWR-BROWNOUT",
            "E-SYS-WATCHDOG",
            "reset_reason=BROWNOUT",
            "can0 302#",
            "can0 101#",
        ],
    },
    "05_normal_flight.log": {"rule": "no_fault", "quote_contains": []},
}


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    kb = KnowledgeBase(load_chunks())
    passed = 0
    print(f"知识块数量: {len(kb.chunks)}")
    for name, spec in CASES.items():
        text = (ROOT / "samples" / name).read_text(encoding="utf-8")
        parsed = parse_log(text)
        hits = retrieve(parsed, kb, top_k=5)
        result = diagnose_offline(parsed, hits)
        actual = rule_id_for(parsed)
        quotes = "\n".join(ev["quote"] for ev in result["evidence"])
        missing = [needle for needle in spec["quote_contains"] if needle not in quotes]
        ok = actual == spec["rule"] and not missing
        passed += int(ok)
        print(
            f"{'PASS' if ok else 'FAIL'} {name}  rule={actual} (expect {spec['rule']}) "
            f"evidence={len(result['evidence'])} citations={len(result['citations'])}"
            + (f" missing={missing}" if missing else "")
        )
    print(f"RESULT: {passed}/{len(CASES)} passed")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
