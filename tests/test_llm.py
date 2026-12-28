# -*- coding: utf-8 -*-
import io
import json
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from logdoctor.llm import (
    LLMConfig,
    LLMError,
    build_messages,
    call_llm,
    validate_diagnosis,
)
from logdoctor.parsers import parse_log
from logdoctor.pipeline import analyze_log
from logdoctor.rag import KnowledgeBase, retrieve

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
SAMPLE_TEXT = (SAMPLES / "01_gnss_loss.log").read_text(encoding="utf-8")
PARSED = parse_log(SAMPLE_TEXT)
HITS = retrieve(PARSED, KnowledgeBase(), top_k=5)


class _FakeResponse:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._data


class TestPrompt(unittest.TestCase):
    def test_prompt_contains_numbered_log_and_chunks(self):
        messages = build_messages(PARSED, HITS)
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[0]["role"], "system")
        user = messages[1]["content"]
        self.assertIn("【日志原文（每行前是原始行号）】", user)
        self.assertIn("17: [2026-12-20 10:00:03.250] [ERROR] [GNSS ] E-GNSS-NOFIX", user)
        for h in HITS:
            self.assertIn(f"[{h.chunk.chunk_id}]", user)
        self.assertIn("JSON", messages[0]["content"])

    def test_prompt_has_no_api_key(self):
        messages = build_messages(PARSED, HITS)
        self.assertNotIn("sk-secret", json.dumps(messages, ensure_ascii=False))


class TestValidation(unittest.TestCase):
    def test_bad_lines_and_citations_are_rejected_or_repaired(self):
        raw = {
            "summary": "测试摘要",
            "possible_causes": [
                {"title": "GNSS 天线故障", "confidence": 1.5, "rationale": "证据"},
                {"title": "", "confidence": 0.5, "rationale": "空标题应被忽略"},
                {"title": "第二个原因", "confidence": "0.4", "rationale": "x"},
            ],
            "evidence": [
                {"line": 17, "quote": "伪造的引文", "explanation": "引文不符应被替换"},
                {"line": 99999, "quote": "x", "explanation": "越界应被丢弃"},
                {"line": 22, "quote": PARSED.lines[21].strip(), "explanation": "合法证据"},
                {"line": 22, "quote": PARSED.lines[21].strip(), "explanation": "重复行应去重"},
            ],
            "next_steps": ["步骤一", "步骤二"],
            "citations": ["K20", "K999", "K20"],
            "limitations": [],
        }
        result, warnings = validate_diagnosis(raw, PARSED, HITS)
        self.assertEqual(result["possible_causes"][0]["confidence"], 1.0)  # clamp
        self.assertEqual(result["possible_causes"][0]["title"], "GNSS 天线故障")
        self.assertEqual(len(result["possible_causes"]), 2)
        self.assertEqual([e["line"] for e in result["evidence"]], [17, 22])
        self.assertEqual(result["evidence"][0]["quote"], PARSED.lines[16].strip())
        self.assertEqual(result["citations"], ["K20"])
        self.assertTrue(any("引文" in w for w in warnings))
        self.assertTrue(any("K999" in w for w in warnings))
        self.assertTrue(result["limitations"])


class TestCallLLM(unittest.TestCase):
    def _valid_content(self):
        return json.dumps(
            {
                "summary": "GNSS 无有效定位",
                "possible_causes": [{"title": "天线/干扰问题", "confidence": 0.8, "rationale": "NOFIX"}],
                "evidence": [{"line": 17, "quote": PARSED.lines[16].strip(), "explanation": "无定位"}],
                "next_steps": ["检查天线"],
                "citations": ["K20"],
                "limitations": ["仅模拟演示"],
            },
            ensure_ascii=False,
        )

    def test_success_and_request_shape(self):
        payload = {
            "model": "deepseek-chat",
            "choices": [{"message": {"content": "```json\n" + self._valid_content() + "\n```"}, "finish_reason": "stop"}],
            "usage": {"total_tokens": 123},
        }
        captured = {}

        def fake_urlopen(request, timeout=None):
            captured["url"] = request.full_url
            captured["headers"] = dict(request.header_items())
            captured["body"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return _FakeResponse(payload)

        config = LLMConfig(api_key="sk-secret-TEST", base_url="https://example.test/v1/", model="deepseek-chat")
        with mock.patch("logdoctor.llm.urllib.request.urlopen", side_effect=fake_urlopen):
            content, meta = call_llm(config, build_messages(PARSED, HITS))
        self.assertEqual(captured["url"], "https://example.test/v1/chat/completions")
        self.assertTrue(captured["headers"].get("Authorization", "").startswith("Bearer "))
        self.assertEqual(captured["body"]["model"], "deepseek-chat")
        self.assertEqual(meta["usage"]["total_tokens"], 123)
        self.assertIn("GNSS", content)

    def test_http_error_message_does_not_leak_key(self):
        error = urllib.error.HTTPError(
            "https://example.test/v1/chat/completions",
            401,
            "Unauthorized",
            {},
            io.BytesIO(b'{"error":{"message":"invalid api key"}}'),
        )
        config = LLMConfig(api_key="sk-secret-TEST", base_url="https://example.test/v1", model="m")
        with mock.patch("logdoctor.llm.urllib.request.urlopen", side_effect=error):
            with self.assertRaises(LLMError) as ctx:
                call_llm(config, [{"role": "user", "content": "hi"}])
        self.assertIn("401", str(ctx.exception))
        self.assertNotIn("sk-secret-TEST", str(ctx.exception))

    def test_fallback_to_offline_when_llm_fails(self):
        config = LLMConfig(api_key="sk-secret-TEST", base_url="https://example.test/v1", model="m")
        with mock.patch("logdoctor.pipeline.diagnose_with_llm", side_effect=LLMError("模型服务返回 HTTP 401：invalid api key")):
            outcome = analyze_log(SAMPLE_TEXT, llm_config=config)
        self.assertEqual(outcome.mode, "llm_fallback")
        self.assertIn("LLM 调用失败", outcome.mode_label)
        self.assertNotIn("sk-secret-TEST", outcome.error or "")
        self.assertTrue(outcome.result["evidence"])
        self.assertEqual(outcome.result["possible_causes"][0]["title"][:4], "GNSS")

    def test_fallback_when_model_returns_no_valid_evidence(self):
        bad_result = {
            "summary": "瞎编",
            "possible_causes": [{"title": "x", "confidence": 0.9, "rationale": ""}],
            "evidence": [],
            "next_steps": [],
            "citations": [],
            "limitations": [],
        }
        config = LLMConfig(api_key="sk-secret-TEST", base_url="https://example.test/v1", model="m")
        with mock.patch("logdoctor.pipeline.diagnose_with_llm", return_value=(bad_result, [], {"model": "m"})):
            outcome = analyze_log(SAMPLE_TEXT, llm_config=config)
        self.assertEqual(outcome.mode, "llm_fallback")
        self.assertIn("可校验的证据", outcome.error or "")


if __name__ == "__main__":
    unittest.main()
