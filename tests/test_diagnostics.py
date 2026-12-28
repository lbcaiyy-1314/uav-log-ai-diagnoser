# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

from logdoctor.diagnostics import diagnose_offline, rule_id_for, score_rules
from logdoctor.parsers import parse_log
from logdoctor.rag import KnowledgeBase, retrieve

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
KB = KnowledgeBase()

EXPECTED_RULE = {
    "01_gnss_loss.log": "gnss_loss",
    "02_esc_timeout.log": "esc_timeout",
    "03_uart_link_glitch.log": "uart_link",
    "04_power_brownout.log": "power_brownout",
    "05_normal_flight.log": "no_fault",
}


def _load(name: str):
    text = (SAMPLES / name).read_text(encoding="utf-8")
    parsed = parse_log(text)
    hits = retrieve(parsed, KB, top_k=5)
    result = diagnose_offline(parsed, hits)
    return parsed, hits, result


class TestOfflineDiagnosis(unittest.TestCase):
    def test_expected_rule_for_all_samples(self):
        for name, expected in EXPECTED_RULE.items():
            parsed = parse_log((SAMPLES / name).read_text(encoding="utf-8"))
            self.assertEqual(rule_id_for(parsed), expected, name)

    def test_evidence_lines_exist_and_quotes_match_raw_lines(self):
        for name in EXPECTED_RULE:
            parsed, hits, result = _load(name)
            for ev in result["evidence"]:
                line = ev["line"]
                self.assertIsInstance(line, int)
                self.assertGreaterEqual(line, 1)
                self.assertLessEqual(line, len(parsed.lines))
                self.assertEqual(parsed.lines[line - 1].strip(), ev["quote"].strip(), name)
                self.assertTrue(ev["explanation"].strip())
            lines = [ev["line"] for ev in result["evidence"]]
            self.assertEqual(lines, sorted(lines), name)
            self.assertEqual(len(lines), len(set(lines)), name)

    def test_evidence_specifics_gnss(self):
        _parsed, _hits, result = _load("01_gnss_loss.log")
        quotes = [ev["quote"] for ev in result["evidence"]]
        self.assertTrue(any("E-GNSS-NOFIX" in q for q in quotes))
        self.assertTrue(any("W-FS-GNSS-LOSS" in q for q in quotes))
        self.assertTrue(any("can0 201#0000" in q or "can0 201#0200" in q for q in quotes))
        self.assertTrue(result["citations"])
        self.assertGreater(result["possible_causes"][0]["confidence"], 0.8)

    def test_evidence_specifics_esc(self):
        _parsed, _hits, result = _load("02_esc_timeout.log")
        quotes = [ev["quote"] for ev in result["evidence"]]
        self.assertTrue(any("E-ESC-TIMEOUT" in q for q in quotes))
        self.assertTrue(any("W-CAN-BUS-WARN" in q for q in quotes))
        self.assertTrue(any("can0 301#" in q for q in quotes))
        self.assertTrue(any("es" in ev["explanation"] and "其它 ESC" in ev["explanation"] for ev in result["evidence"]))

    def test_evidence_specifics_uart(self):
        _parsed, _hits, result = _load("03_uart_link_glitch.log")
        quotes = [ev["quote"] for ev in result["evidence"]]
        self.assertTrue(any("E-UART-FRAMING" in q for q in quotes))
        self.assertTrue(any("W-UART-OVERRUN" in q for q in quotes))
        self.assertTrue(any("W-GNSS-NMEA-CRC" in q for q in quotes))
        # 无法解析的乱码行也作为证据保留原始行号
        self.assertTrue(any("校验失败" in ev["explanation"] or "无法解析" in ev["explanation"] for ev in result["evidence"]))
        # 不应把 GNSS 丢失当根因
        self.assertIn("UART", result["possible_causes"][0]["title"])

    def test_evidence_specifics_power(self):
        _parsed, _hits, result = _load("04_power_brownout.log")
        quotes = [ev["quote"] for ev in result["evidence"]]
        self.assertTrue(any("W-PWR-LOW" in q for q in quotes))
        self.assertTrue(any("E-PWR-BROWNOUT" in q for q in quotes))
        self.assertTrue(any("reset_reason=BROWNOUT" in q for q in quotes))
        self.assertTrue(any("can0 302#" in q for q in quotes))
        self.assertTrue(any("can0 101#" in q for q in quotes))

    def test_normal_case_has_no_false_alarm(self):
        parsed, hits, result = _load("05_normal_flight.log")
        self.assertEqual(result["possible_causes"], [])
        self.assertEqual(result["evidence"], [])
        self.assertEqual(result["citations"], [])
        self.assertIn("未发现明确故障", result["summary"])

    def test_deterministic(self):
        a = _load("01_gnss_loss.log")[2]
        b = _load("01_gnss_loss.log")[2]
        self.assertEqual(a, b)
        scores_a = [(m.rule.rule_id, m.score) for m in score_rules(parse_log((SAMPLES / "01_gnss_loss.log").read_text(encoding="utf-8")))]
        self.assertEqual(len(scores_a), 4)


if __name__ == "__main__":
    unittest.main()
