"""端到端诊断流水线：解析 → 检索 → LLM（可选）或离线规则 → 校验后的结果。"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from .diagnostics import diagnose_offline
from .llm import LLMConfig, LLMError, diagnose_with_llm
from .models import ParsedLog
from .parsers import parse_log
from .rag import KnowledgeBase, RetrievalHit, retrieve

DEFAULT_TOP_K = 5


@lru_cache(maxsize=1)
def get_default_knowledge_base() -> KnowledgeBase:
    return KnowledgeBase()


@dataclass
class AnalysisOutcome:
    parsed: ParsedLog
    hits: list[RetrievalHit]
    result: dict[str, Any]
    mode: str = "offline"  # offline | llm | llm_fallback
    model: str = ""
    warnings: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def mode_label(self) -> str:
        if self.mode == "llm":
            return f"LLM 诊断（{self.model or '未知模型'}）"
        if self.mode == "llm_fallback":
            return "离线规则引擎（LLM 调用失败，已回退）"
        return "离线规则引擎（无需 API Key）"


def analyze_log(
    text: str,
    *,
    kb: KnowledgeBase | None = None,
    top_k: int = DEFAULT_TOP_K,
    llm_config: LLMConfig | None = None,
) -> AnalysisOutcome:
    """运行完整诊断；若传入带 key 的 llm_config 则调用 LLM，失败自动回退离线规则。"""

    parsed = parse_log(text)
    kb = kb or get_default_knowledge_base()
    hits = retrieve(parsed, kb, top_k=top_k)

    if llm_config is not None and llm_config.api_key.strip():
        try:
            validated, warnings, meta = diagnose_with_llm(parsed, hits, llm_config)
            if not validated["evidence"]:
                raise LLMError("模型未返回可校验的证据行号，已拒绝该结果")
            if not validated["possible_causes"]:
                raise LLMError("模型未返回可能根因，已回退离线规则")
            return AnalysisOutcome(
                parsed=parsed,
                hits=hits,
                result=validated,
                mode="llm",
                model=str(meta.get("model") or llm_config.model),
                warnings=warnings,
            )
        except LLMError as exc:
            message = str(exc)
            if llm_config.api_key:
                message = message.replace(llm_config.api_key, "***")
            fallback = diagnose_offline(parsed, hits)
            return AnalysisOutcome(
                parsed=parsed,
                hits=hits,
                result=fallback,
                mode="llm_fallback",
                model=llm_config.model,
                error=message,
            )
        except Exception as exc:  # 防御：任何异常都不能让页面崩溃或泄露 key
            message = f"{type(exc).__name__}: {exc}"
            if llm_config.api_key:
                message = message.replace(llm_config.api_key, "***")
            fallback = diagnose_offline(parsed, hits)
            return AnalysisOutcome(
                parsed=parsed,
                hits=hits,
                result=fallback,
                mode="llm_fallback",
                model=llm_config.model,
                error=message[:300],
            )

    return AnalysisOutcome(
        parsed=parsed,
        hits=hits,
        result=diagnose_offline(parsed, hits),
        mode="offline",
    )
