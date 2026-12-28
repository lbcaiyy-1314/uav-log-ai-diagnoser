"""把诊断结果渲染为 Markdown / JSON 报告。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from .pipeline import AnalysisOutcome

DISCLAIMER = (
    "本报告仅基于公开标准与合成模拟日志（SIM-DRONE X1 为虚构机型），"
    "不含任何公司代码、真实日志或客户数据；结论为辅助诊断建议，需结合现场复核。"
)


def _escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def render_markdown(outcome: AnalysisOutcome, include_time: bool = True) -> str:
    result = outcome.result
    stats = outcome.parsed.stats()
    lines: list[str] = []
    lines.append("# 无人机/设备日志 AI 诊断报告")
    lines.append("")
    lines.append(f"> {DISCLAIMER}")
    lines.append("")
    lines.append(f"- **诊断模式**：{outcome.mode_label}")
    lines.append(
        f"- **日志规模**：{stats['total_lines']} 行；UART 事件 {stats['uart_events']}；"
        f"CAN 帧 {stats['can_frames']}；ERROR {stats['errors']}；WARN {stats['warnings']}；"
        f"解析问题 {stats['issues']}"
    )
    if include_time:
        lines.append(f"- **生成时间（UTC）**：{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("")
    lines.append("## 诊断摘要")
    lines.append("")
    lines.append(str(result.get("summary", "")).strip() or "（无）")
    lines.append("")

    lines.append("## 可能根因")
    lines.append("")
    causes = result.get("possible_causes") or []
    if not causes:
        lines.append("- 未命中明确故障规则。")
    for i, c in enumerate(causes, start=1):
        try:
            pct = float(c.get("confidence", 0)) * 100
        except (TypeError, ValueError):
            pct = 0
        lines.append(f"{i}. **{c.get('title', '')}** — 置信度 {pct:.0f}%")
        rationale = str(c.get("rationale") or "").strip()
        if rationale:
            lines.append(f"   - {rationale}")
    lines.append("")

    lines.append("## 证据链（原始行号）")
    lines.append("")
    evidence = result.get("evidence") or []
    if not evidence:
        lines.append("- 无有效证据行。")
    for ev in evidence:
        quote = str(ev.get("quote", "")).replace("`", "\\`")
        lines.append(f"- **L{ev.get('line')}** `{quote}`")
        explanation = str(ev.get("explanation") or "").strip()
        if explanation:
            lines.append(f"  - {explanation}")
    lines.append("")

    lines.append("## 下一步排查步骤")
    lines.append("")
    steps = result.get("next_steps") or []
    if not steps:
        lines.append("- 无。")
    for i, step in enumerate(steps, start=1):
        lines.append(f"{i}. {step}")
    lines.append("")

    lines.append("## 引用来源")
    lines.append("")
    by_id = {h.chunk.chunk_id: h for h in outcome.hits}
    citations = list(result.get("citations") or [])
    if not citations:
        lines.append("- 未引用知识库片段。")
    for cid in citations:
        hit = by_id.get(cid)
        if hit is None:
            continue
        ch = hit.chunk
        src = f"[{ch.source_label}]({ch.source})" if str(ch.source).startswith("http") else f"{ch.source_label}（{ch.source}）"
        lines.append(f"- **[{cid}]** 《{ch.title}》§ {ch.section} — {src}")
    lines.append("")

    lines.append("## 局限与声明")
    lines.append("")
    for item in result.get("limitations") or []:
        lines.append(f"- {item}")
    lines.append("")

    lines.append("## 解析健康度")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("|---|---|")
    lines.append(f"| 原始行数 | {stats['total_lines']} |")
    lines.append(f"| 已解析事件 | {stats['events']} |")
    lines.append(f"| UART 事件 | {stats['uart_events']} |")
    lines.append(f"| CAN 帧 | {stats['can_frames']} |")
    lines.append(f"| ERROR / WARN | {stats['errors']} / {stats['warnings']} |")
    lines.append(f"| 解析问题（不静默丢弃） | {stats['issues']} |")
    lines.append("")

    return "\n".join(lines)


def outcome_to_dict(outcome: AnalysisOutcome) -> dict[str, Any]:
    return {
        "mode": outcome.mode,
        "mode_label": outcome.mode_label,
        "model": outcome.model,
        "error": outcome.error,
        "warnings": outcome.warnings,
        "result": outcome.result,
        "stats": outcome.parsed.stats(),
        "hits": [
            {
                "chunk_id": h.chunk.chunk_id,
                "title": h.chunk.title,
                "section": h.chunk.section,
                "doc": h.chunk.doc,
                "source": h.chunk.source,
                "source_label": h.chunk.source_label,
                "score": h.score,
            }
            for h in outcome.hits
        ],
    }


def render_json(outcome: AnalysisOutcome) -> str:
    return json.dumps(outcome_to_dict(outcome), ensure_ascii=False, indent=2)
