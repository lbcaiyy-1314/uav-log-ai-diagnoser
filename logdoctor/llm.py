"""OpenAI 兼容的 LLM 调用（BYOK）与诊断结果校验。

- 不内置任何 API Key；Key 由提交请求的调用方传入，只存在于内存。
- 证据行号/引文/引用编号必须经过校验，不能盲信模型输出。
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .models import ParsedLog
from .rag import RetrievalHit


class LLMError(RuntimeError):
    """模型调用失败（消息中绝不包含 API Key）。"""


@dataclass
class LLMConfig:
    api_key: str
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-chat"
    timeout: float = 90.0

    @property
    def endpoint(self) -> str:
        base = self.base_url.strip().rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return base + "/chat/completions"


SYSTEM_PROMPT = """你是一名严谨的无人机/嵌入式设备故障诊断助手。你只能依据用户提供的《日志原文》和《知识库候选片段》作答，不得编造事实、行号或引用编号。

请输出一个 JSON 对象（不要 Markdown 代码块，不要输出 JSON 以外的文字），字段固定如下：
{
  "summary": "一句话中文诊断摘要，点明最可能的问题与直接证据",
  "possible_causes": [
    {"title": "可能根因", "confidence": 0.0, "rationale": "为什么这样判断（引用证据）"}
  ],
  "evidence": [
    {"line": 12, "quote": "该行日志原文（逐字摘自日志）", "explanation": "这行说明什么"}
  ],
  "next_steps": ["按优先级排列的下一步排查步骤"],
  "citations": ["K01", "K05"],
  "limitations": ["本次判断的局限或不确定之处"]
}

硬性规则：
1. possible_causes 按可能性从高到低排序，confidence 为 0 到 1 的小数。
2. evidence 中的 line 必须是《日志原文》前面标注的真实行号，quote 必须与该行内容逐字一致；至少给出 1 条有效证据。
3. citations 只能选取《知识库候选片段》里出现的编号（如 K03），最多 5 个；优先引用标准/手册片段。
4. 如果证据不足或现象存在多种解释，请降低置信度并在 limitations 里写明。
5. 不要把 failsafe 等保护动作直接当成根因；要区分根因与后果，并注意多个通道（UART 与 CAN）的相互印证。
6. 不要声称已经修复设备，不要输出与诊断无关的内容。"""


def _numbered_log(parsed: ParsedLog, max_lines: int = 400) -> str:
    lines = parsed.lines
    shown = lines[:max_lines]
    text = "\n".join(f"{i}: {line}" for i, line in enumerate(shown, start=1))
    if len(lines) > max_lines:
        text += f"\n...（日志过长，仅展示前 {max_lines} 行，共 {len(lines)} 行）"
    return text


def _key_events(parsed: ParsedLog, limit: int = 45) -> str:
    rows: list[str] = []
    for e in parsed.events:
        if e.source == "UART" and (e.level in ("WARN", "ERROR", "FATAL") or e.code):
            rows.append(f"L{e.line_no} | UART | {e.level} | {e.module} | {e.code or '-'} | {e.message}")
    for e in parsed.can_events:
        show = False
        if e.can_id == 0x201 and (e.signals.get("fix") == "NO_FIX" or e.signals.get("satellites", 1) == 0):
            show = True
        elif e.can_id == 0x302 and (e.signals.get("flags") or e.signals.get("voltage_mv", 99999) < 11000):
            show = True
        elif e.can_id == 0x101 and e.signals.get("mode") == "FAILSAFE":
            show = True
        elif e.can_id == 0x301 and e.signals.get("faults"):
            show = True
        if show:
            rows.append(f"L{e.line_no} | CAN | 0x{e.can_id:X} {e.can_name} | {e.message}")
    for issue in parsed.issues:
        rows.append(f"L{issue.line_no} | ISSUE | {issue.kind} | {issue.reason}")
    if len(rows) > limit:
        rows = rows[:limit] + [f"...（其余 {len(rows) - limit} 条略）"]
    return "\n".join(rows) if rows else "（无异常事件）"


def build_messages(parsed: ParsedLog, hits: list[RetrievalHit]) -> list[dict[str, str]]:
    stats = parsed.stats()
    chunks_text = "\n\n".join(
        f"[{h.chunk.chunk_id}] 《{h.chunk.title}》§ {h.chunk.section}\n"
        f"来源: {h.chunk.source_label} | {h.chunk.source}\n{_clip(h.chunk.text, 1800)}"
        for h in hits
    ) or "（无检索片段）"

    user = f"""【解析统计】
总行数={stats['total_lines']}，解析事件={stats['events']}（UART={stats['uart_events']}，CAN={stats['can_frames']}），
ERROR={stats['errors']}，WARN={stats['warnings']}，解析问题={stats['issues']}。

【解析到的关键事件】
{_key_events(parsed)}

【日志原文（每行前是原始行号）】
{_numbered_log(parsed)}

【知识库候选片段】
{chunks_text}

【任务】
请依据上述日志与知识库片段，输出 JSON 诊断结果。记住：evidence.line 必须是日志原文的真实行号，quote 必须逐字一致；citations 只能使用上面出现的知识库片段编号。"""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def _clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def _extract_json(content: str) -> dict[str, Any]:
    text = content.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.S | re.I)
    if fence:
        text = fence.group(1).strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end <= start:
            raise LLMError("模型返回的内容不是合法 JSON，无法解析") from None
        try:
            obj = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMError(f"模型返回的 JSON 无法解析（{exc.msg}）") from None
    if not isinstance(obj, dict):
        raise LLMError("模型返回的 JSON 顶层不是对象")
    return obj


def call_llm(config: LLMConfig, messages: list[dict[str, str]]) -> tuple[str, dict[str, Any]]:
    """调用 /chat/completions 并返回 (content 文本, 元信息)。"""

    if not config.api_key or not config.api_key.strip():
        raise LLMError("未填写 API Key")
    payload = {
        "model": config.model.strip(),
        "messages": messages,
        "temperature": 0.1,
        "stream": False,
    }
    if not payload["model"]:
        raise LLMError("未填写模型名称")
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        config.endpoint,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config.api_key.strip()}",
            "Accept": "application/json",
            "User-Agent": "uav-log-ai-diagnoser/0.1",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=config.timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:1200]
        detail = body.replace(config.api_key, "***")
        try:
            err = json.loads(body).get("error", {})
            msg = err.get("message") or body
        except Exception:
            msg = detail
        raise LLMError(f"模型服务返回 HTTP {exc.code}：{str(msg)[:300]}") from None
    except urllib.error.URLError as exc:
        reason = str(exc.reason).replace(config.api_key, "***")
        raise LLMError(f"无法连接模型服务：{reason[:200]}") from None
    except TimeoutError:
        raise LLMError("模型服务请求超时") from None
    except OSError as exc:
        raise LLMError(f"模型服务网络错误：{str(exc).replace(config.api_key, '***')[:200]}") from None

    try:
        body = json.loads(raw)
        content = body["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
        if not isinstance(content, str):
            raise TypeError("content 不是字符串")
    except Exception:
        raise LLMError("模型服务返回结构异常，缺少 choices[0].message.content") from None

    meta = {
        "model": body.get("model", config.model),
        "usage": body.get("usage") or {},
        "finish_reason": (body.get("choices") or [{}])[0].get("finish_reason"),
    }
    return content, meta


def diagnose_with_llm(
    parsed: ParsedLog,
    hits: list[RetrievalHit],
    config: LLMConfig,
) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
    """返回 (校验后的诊断 dict, 校验告警列表, 调用元信息)。"""

    messages = build_messages(parsed, hits)
    content, meta = call_llm(config, messages)
    validated, warnings = validate_diagnosis(_extract_json(content), parsed, hits)
    return validated, warnings, meta


def validate_diagnosis(
    raw: dict[str, Any],
    parsed: ParsedLog,
    hits: list[RetrievalHit],
) -> tuple[dict[str, Any], list[str]]:
    """严格校验 LLM 输出：行号存在、引文逐字一致、引用编号在候选片段中。"""

    warnings: list[str] = []
    if not isinstance(raw, dict):
        raise LLMError("诊断结果格式错误：顶层不是对象")

    summary = str(raw.get("summary") or "").strip() or "（模型未返回摘要）"

    causes: list[dict[str, Any]] = []
    raw_causes = raw.get("possible_causes") or []
    if isinstance(raw_causes, dict):
        raw_causes = [raw_causes]
    if not isinstance(raw_causes, list):
        raw_causes = []
    for item in raw_causes[:8]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        try:
            conf = float(item.get("confidence", 0.0))
        except (TypeError, ValueError):
            conf = 0.0
        conf = max(0.0, min(1.0, conf))
        causes.append(
            {
                "title": title,
                "confidence": round(conf, 2),
                "rationale": str(item.get("rationale") or "").strip(),
            }
        )

    allowed_ids = {h.chunk.chunk_id for h in hits}
    evidence: list[dict[str, Any]] = []
    seen_lines: set[int] = set()
    raw_evidence = raw.get("evidence") or []
    if isinstance(raw_evidence, dict):
        raw_evidence = [raw_evidence]
    if not isinstance(raw_evidence, list):
        raw_evidence = []
    for item in raw_evidence[:16]:
        if not isinstance(item, dict):
            continue
        try:
            line_no = int(item.get("line"))
        except (TypeError, ValueError):
            warnings.append("丢弃一条证据：line 不是整数")
            continue
        if line_no < 1 or line_no > len(parsed.lines):
            warnings.append(f"丢弃一条证据：行号 {line_no} 超出日志范围")
            continue
        if line_no in seen_lines:
            continue
        actual_line = parsed.lines[line_no - 1].strip()
        if not actual_line or actual_line.startswith("#"):
            warnings.append(f"丢弃一条证据：第 {line_no} 行是空行或注释")
            continue
        quote = str(item.get("quote") or "").strip()
        if quote != actual_line:
            warnings.append(f"第 {line_no} 行引文与原文不一致，已用日志原文替换")
        seen_lines.add(line_no)
        evidence.append(
            {
                "line": line_no,
                "quote": actual_line,
                "explanation": str(item.get("explanation") or "").strip(),
            }
        )
    evidence.sort(key=lambda x: x["line"])

    citations: list[str] = []
    raw_citations = raw.get("citations") or []
    if isinstance(raw_citations, str):
        raw_citations = [raw_citations]
    if isinstance(raw_citations, list):
        for cid in raw_citations:
            cid = str(cid).strip()
            if not cid:
                continue
            if cid not in allowed_ids:
                warnings.append(f"忽略不在候选片段中的引用：{cid[:20]}")
                continue
            if cid not in citations:
                citations.append(cid)
    citations = citations[:5]

    steps: list[str] = []
    raw_steps = raw.get("next_steps") or []
    if isinstance(raw_steps, str):
        raw_steps = [raw_steps]
    if isinstance(raw_steps, list):
        for s in raw_steps[:12]:
            s = str(s).strip()
            if s:
                steps.append(s)

    limitations: list[str] = []
    raw_lim = raw.get("limitations") or []
    if isinstance(raw_lim, str):
        raw_lim = [raw_lim]
    if isinstance(raw_lim, list):
        for item in raw_lim[:8]:
            s = str(item).strip()
            if s:
                limitations.append(s)
    if not limitations:
        limitations.append("模型输出未经人工复核，请结合现场情况判断。")

    return (
        {
            "summary": summary,
            "possible_causes": causes,
            "evidence": evidence,
            "next_steps": steps,
            "citations": citations,
            "limitations": limitations,
        },
        warnings,
    )
