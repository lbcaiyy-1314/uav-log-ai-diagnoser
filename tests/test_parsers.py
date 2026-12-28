# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

from logdoctor.parsers import parse_log, verify_nmea_checksum

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"


class TestUartParser(unittest.TestCase):
    def test_uart_event_fields(self):
        line = "[2026-12-20 10:00:03.250] [ERROR] [GNSS ] E-GNSS-NOFIX fix=0 satellites=0"
        parsed = parse_log(line)
        self.assertEqual(len(parsed.events), 1)
        e = parsed.events[0]
        self.assertEqual(e.line_no, 1)
        self.assertEqual(e.source, "UART")
        self.assertEqual(e.level, "ERROR")
        self.assertEqual(e.module, "GNSS")
        self.assertEqual(e.code, "E-GNSS-NOFIX")
        self.assertIn("fix=0", e.message)
        self.assertEqual(e.ts_text, "2026-12-20 10:00:03.250")
        self.assertIsNotNone(e.ts)

    def test_level_normalization(self):
        parsed = parse_log("[10:00:01.000] [WARNING] [EKF] W-EKF-YAW-VAR yaw_variance=0.5")
        self.assertEqual(parsed.events[0].level, "WARN")
        self.assertIsNotNone(parsed.events[0].ts)  # 仅时间无日期也按 1970-01-01 解析为秒数
        self.assertEqual(parsed.events[0].ts_text, "10:00:01.000")

    def test_line_numbers_preserved_with_comments_and_blanks(self):
        text = "# comment\n\n[10:00:01.000] [INFO ] [BOOT] boot\n[10:00:02.000] [ERROR] [GNSS] E-GNSS-NOFIX fix=0 satellites=0\n"
        parsed = parse_log(text)
        self.assertEqual(len(parsed.events), 2)
        self.assertEqual(parsed.events[0].line_no, 3)
        self.assertEqual(parsed.events[1].line_no, 4)
        self.assertEqual(parsed.issues, [])


class TestCanParser(unittest.TestCase):
    def test_candump_frame_with_timestamp(self):
        line = "(1797760800.800000) can0 201#0205260000000000"
        parsed = parse_log(line)
        self.assertEqual(len(parsed.events), 1)
        e = parsed.events[0]
        self.assertEqual(e.source, "CAN")
        self.assertEqual(e.can_id, 0x201)
        self.assertEqual(e.can_name, "GNSS_STATUS")
        self.assertEqual(e.dlc, 8)
        self.assertEqual(e.data, bytes.fromhex("0205260000000000"))
        self.assertEqual(e.signals["fix"], "3D_FIX")
        self.assertEqual(e.signals["satellites"], 5)
        self.assertAlmostEqual(e.signals["hdop"], 3.8)
        self.assertIsNotNone(e.ts)

    def test_power_bus_decode(self):
        line = "can0 302#F028E88001000000"
        parsed = parse_log(line)
        e = parsed.events[0]
        self.assertEqual(e.can_id, 0x302)
        self.assertEqual(e.signals["voltage_mv"], 10480)
        self.assertAlmostEqual(e.signals["voltage_v"], 10.48)
        self.assertEqual(e.signals["current_ma"], 33000)
        self.assertEqual(e.signals["flags_set"], ["LOW_VOLTAGE"])

    def test_esc_telemetry_decode(self):
        line = "can0 301#002AF11379A00000"
        parsed = parse_log(line)
        s = parsed.events[0].signals
        self.assertEqual(s["esc_id"], 0)
        self.assertEqual(s["temp_c"], 42)
        self.assertEqual(s["rpm"], 5105)
        self.assertEqual(s["current_a"], 12.1)
        self.assertEqual(s["voltage_v"], 16.0)
        self.assertEqual(s["faults"], [])

    def test_extended_id_and_unknown_message(self):
        line = "(1797760800.100000) can0 18F0A001#0102"
        parsed = parse_log(line)
        self.assertEqual(len(parsed.events), 1)
        e = parsed.events[0]
        self.assertEqual(e.can_id, 0x18F0A001)
        self.assertIn("extended_id", e.flags)
        self.assertEqual(e.dlc, 2)
        self.assertEqual(e.signals, {})

    def test_malformed_can_payload_is_recorded_not_dropped(self):
        line = "can0 201#ABC"  # 奇数个 hex 字符
        parsed = parse_log(line)
        self.assertEqual(parsed.events, [])
        self.assertEqual(len(parsed.issues), 1)
        self.assertEqual(parsed.issues[0].kind, "malformed_can")

    def test_unknown_line_recorded(self):
        parsed = parse_log("this is not a log line")
        self.assertEqual(len(parsed.issues), 1)
        self.assertEqual(parsed.issues[0].kind, "unparsed")
        self.assertEqual(parsed.issues[0].line_no, 1)


class TestNmea(unittest.TestCase):
    def test_nmea_checksum(self):
        body = "GNGGA,100000.50,3040.1234,N,10403.5678,E,1,09,1.0,120.0,M,-2.0,M,,"
        calc = 0
        for ch in body:
            calc ^= ord(ch)
        sentence = f"${body}*{calc:02X}"
        ok, got, claimed = verify_nmea_checksum(sentence)
        self.assertTrue(ok)
        self.assertEqual(got, calc)
        self.assertEqual(claimed, calc)

        bad = sentence[:-2] + f"{calc ^ 0x5A:02X}"
        ok2, _, _ = verify_nmea_checksum(bad)
        self.assertFalse(ok2)

    def test_bad_nmea_checksum_becomes_issue_and_flags_event(self):
        bad = "$GNGGA,100002.15,,,,,0,00,99.99,120.0,M,-2.0,M,,*09"
        parsed = parse_log("[10:00:02.150] [INFO ] [GNSS ] nmea " + bad)
        self.assertEqual(len(parsed.events), 1)
        self.assertFalse(parsed.events[0].signals["nmea"]["checksum_ok"])
        self.assertEqual(len(parsed.issues), 1)
        self.assertEqual(parsed.issues[0].kind, "nmea_checksum")


class TestSampleFiles(unittest.TestCase):
    def test_all_samples_parse(self):
        expected = {
            "01_gnss_loss.log": (24, 0),
            "02_esc_timeout.log": (31, 0),
            "03_uart_link_glitch.log": (17, 2),
            "04_power_brownout.log": (22, 0),
            "05_normal_flight.log": (15, 0),
        }
        for name, (events, issues) in expected.items():
            parsed = parse_log((SAMPLES / name).read_text(encoding="utf-8"))
            self.assertEqual(len(parsed.events), events, name)
            self.assertEqual(len(parsed.issues), issues, name)
            for e in parsed.events:
                self.assertEqual(parsed.lines[e.line_no - 1].strip(), e.raw)

    def test_uart_glitch_sample_has_both_issue_kinds(self):
        parsed = parse_log((SAMPLES / "03_uart_link_glitch.log").read_text(encoding="utf-8"))
        kinds = {i.kind for i in parsed.issues}
        self.assertEqual(kinds, {"nmea_checksum", "unparsed"})


if __name__ == "__main__":
    unittest.main()
