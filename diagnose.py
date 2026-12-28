#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""命令行入口：离线规则诊断 / 可选 LLM（BYOK，环境变量或本地 .env）。

用法：
    python diagnose.py samples/01_gnss_loss.log
    python diagnose.py samples/02_esc_timeout.log --out report.md --json result.json
    python diagnose.py samples/01_gnss_loss.log --llm   # 需设置 UAV_LLM_API_KEY
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from logdoctor.llm import LLMConfig
from logdoctor.pipeline import analyze_log, get_default_knowledge_base
from logdoctor.report import render_json, render_markdown

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"


def _load_dotenv_if_present(path: Path) -> None:
    """极简 .env 读取：仅用于本地 CLI；不覆盖已有环境变量；文件被 .gitignore 忽略。"""

    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="UAV Log Doctor — 无人机/设备日志 AI 诊断助手（CLI）")
    parser.add_argument("logfile", nargs="?", default=None, help="UART/CAN 日志文件；省略则读标准输入")
    parser.add_argument("--out", "-o", default=None, help="Markdown 报告输出路径")
    parser.add_argument("--json", dest="json_out", default=None, help="JSON 结果输出路径")
    parser.add_argument("--llm", action="store_true", help="调用 OpenAI 兼容 LLM（BYOK；需 UAV_LLM_API_KEY）")
    parser.add_argument("--base-url", default=None, help="OpenAI 兼容 Base URL（默认读 UAV_LLM_BASE_URL）")
    parser.add_argument("--model", default=None, help="模型名（默认读 UAV_LLM_MODEL）")
    parser.add_argument("--top-k", type=int, default=5, help="RAG 检索片段数量，默认 5")
    parser.add_argument("--quiet", action="store_true", help="只输出简短摘要，不打印完整 Markdown 报告")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    _load_dotenv_if_present(Path.cwd() / ".env")

    if args.logfile:
        text = Path(args.logfile).read_text(encoding="utf-8", errors="replace")
    else:
        text = sys.stdin.read()

    llm_config: LLMConfig | None = None
    if args.llm:
        api_key = os.environ.get("UAV_LLM_API_KEY", "").strip()
        if not api_key:
            parser.error("--llm 需要先设置环境变量 UAV_LLM_API_KEY（或写入本地 .env，.env 不会被提交）")
        base_url = args.base_url or os.environ.get("UAV_LLM_BASE_URL", DEFAULT_BASE_URL)
        model = args.model or os.environ.get("UAV_LLM_MODEL", DEFAULT_MODEL)
        llm_config = LLMConfig(api_key=api_key, base_url=base_url, model=model)

    outcome = analyze_log(text, kb=get_default_knowledge_base(), top_k=args.top_k, llm_config=llm_config)
    md = render_markdown(outcome)
    js = render_json(outcome)

    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"已写入 Markdown 报告：{args.out}", file=sys.stderr)
    if args.json_out:
        Path(args.json_out).write_text(js, encoding="utf-8")
        print(f"已写入 JSON 结果：{args.json_out}", file=sys.stderr)

    print(f"[模式] {outcome.mode_label}")
    if outcome.error:
        print(f"[提示] LLM 调用失败，已回退离线规则：{outcome.error}", file=sys.stderr)
    if outcome.warnings:
        print(f"[提示] 证据校验提示：{len(outcome.warnings)} 条", file=sys.stderr)
    print(f"[摘要] {outcome.result.get('summary', '')}")
    if not args.quiet:
        print()
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
