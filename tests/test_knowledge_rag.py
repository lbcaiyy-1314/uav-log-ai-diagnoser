# -*- coding: utf-8 -*-
import unittest
from pathlib import Path

from logdoctor.knowledge import load_chunks
from logdoctor.parsers import parse_log
from logdoctor.rag import KnowledgeBase, build_query, retrieve, tokenize

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"


class TestKnowledge(unittest.TestCase):
    def test_chunks_loaded_with_metadata(self):
        chunks = load_chunks()
        self.assertGreaterEqual(len(chunks), 20)
        ids = [c.chunk_id for c in chunks]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(i.startswith("K") for i in ids))
        for c in chunks:
            self.assertTrue(c.title)
            self.assertTrue(c.section)
            self.assertTrue(c.source)
            self.assertTrue(c.text.strip())

    def test_tokenize_handles_chinese_bigrams_and_codes(self):
        tokens = tokenize("GNSS 无有效定位 E-GNSS-NOFIX")
        self.assertIn("e-gnss-nofix", tokens)
        self.assertIn("gnss", tokens)
        self.assertIn("有效", tokens)
        self.assertIn("定位", tokens)


class TestBM25(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = KnowledgeBase()

    def test_can_termination_query(self):
        hits = self.kb.search("终端电阻 120Ω CAN_H CAN_L 60Ω 排查", top_k=5)
        self.assertTrue(hits)
        self.assertTrue(any("can_bus_basics" in h.chunk.doc for h in hits[:3]))

    def test_nmea_query(self):
        hits = self.kb.search("NMEA GGA 校验和 HDOP 卫星数", top_k=5)
        self.assertTrue(any("nmea_and_gnss" in h.chunk.doc for h in hits[:3]))

    def test_uart_query(self):
        hits = self.kb.search("UART framing error 波特率 不匹配 共地", top_k=5)
        self.assertTrue(any("uart_errors" in h.chunk.doc for h in hits[:3]))

    def test_error_code_query(self):
        hits = self.kb.search("E-ESC-TIMEOUT", top_k=5)
        self.assertTrue(hits)
        self.assertTrue(any("E-ESC-TIMEOUT" in h.chunk.text for h in hits))

    def test_diversity_cap_per_doc(self):
        hits = self.kb.search("CAN 总线 终端电阻 错误计数 CAN_H CAN_L 排查", top_k=5)
        docs = [h.chunk.doc for h in hits]
        self.assertLessEqual(max(docs.count(d) for d in set(docs)), 2)


class TestSampleRetrieval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = KnowledgeBase()

    def test_queries_and_hits(self):
        checks = {
            "01_gnss_loss.log": ("E-GNSS-NOFIX", "E-GNSS-NOFIX"),
            "02_esc_timeout.log": ("E-ESC-TIMEOUT", "E-ESC-TIMEOUT"),
            "03_uart_link_glitch.log": ("UART", "UART"),
            "04_power_brownout.log": ("BROWNOUT", "BROWNOUT"),
        }
        for name, (q_sub, hit_sub) in checks.items():
            parsed = parse_log((SAMPLES / name).read_text(encoding="utf-8"))
            query = build_query(parsed)
            self.assertIn(q_sub, query.upper(), name)
            hits = retrieve(parsed, self.kb, top_k=5)
            self.assertTrue(hits, name)
            self.assertTrue(any(hit_sub in h.chunk.text.upper() for h in hits), name)

    def test_normal_no_query(self):
        parsed = parse_log((SAMPLES / "05_normal_flight.log").read_text(encoding="utf-8"))
        self.assertEqual(build_query(parsed).strip(), "")
        self.assertEqual(retrieve(parsed, self.kb), [])


if __name__ == "__main__":
    unittest.main()
