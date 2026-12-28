# -*- coding: utf-8 -*-
import json
import subprocess
import sys
import unittest
from pathlib import Path

from logdoctor.pipeline import analyze_log

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"


class TestPipelineAndReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample_text = (SAMPLES / "01_gnss_loss.log").read_text(encoding="utf-8")

    def test_offline_pipeline(self):
        outcome = analyze_log(self.sample_text)
        self.assertEqual(outcome.mode, "offline")
        self.assertIn("离线规则引擎", outcome.mode_label)
        self.assertTrue(outcome.result["evidence"])
        self.assertTrue(outcome.hits)
        allowed = {h.chunk.chunk_id for h in outcome.hits}
        self.assertTrue(set(outcome.result["citations"]).issubset(allowed))

    def test_markdown_report_has_evidence_and_citations(self):
        from logdoctor.report import render_markdown

        md = render_markdown(analyze_log(self.sample_text))
        for needle in ["诊断摘要", "可能根因", "证据链", "下一步排查步骤", "引用来源", "公开标准", "L17", "E-GNSS-NOFIX"]:
            self.assertIn(needle, md)

    def test_json_report_roundtrip(self):
        from logdoctor.report import render_json

        outcome = analyze_log(self.sample_text)
        data = json.loads(render_json(outcome))
        self.assertEqual(data["mode"], "offline")
        self.assertIn(17, [e["line"] for e in data["result"]["evidence"]])
        self.assertTrue(data["hits"])
        self.assertEqual(data["stats"]["issues"], 0)

    def test_cli(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "diagnose.py"), str(SAMPLES / "01_gnss_loss.log"), "--quiet"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("离线规则引擎", proc.stdout)
        self.assertIn("GNSS", proc.stdout)

    def test_cli_without_key_for_llm_errors(self):
        env = {"PYTHONIOENCODING": "utf-8"}
        proc = subprocess.run(
            [sys.executable, str(ROOT / "diagnose.py"), str(SAMPLES / "01_gnss_loss.log"), "--llm"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            env={**__import__("os").environ, **{k: v for k, v in env.items() if k == "PYTHONIOENCODING"}, "UAV_LLM_API_KEY": ""},
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("UAV_LLM_API_KEY", proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()
