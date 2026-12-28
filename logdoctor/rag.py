"""轻量 RAG 检索：BM25 + 中文 bigram，无第三方依赖。"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Iterable

from .knowledge import KnowledgeChunk, load_chunks
from .models import ParsedLog

_WORD_RE = re.compile(r"[a-z0-9_]+(?:[./:-][a-z0-9_]+)*")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")


def tokenize(text: str) -> list[str]:
    """英文/数字按词，中文按字符 bigram（单字保留）。"""

    text = text.lower()
    tokens: list[str] = list(_WORD_RE.findall(text))
    for run in _CJK_RE.findall(text):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


@dataclass
class RetrievalHit:
    chunk: KnowledgeChunk
    score: float


class BM25Index:
    """经典 BM25（Okapi）实现；适合几十到几百个知识块的本地演示。"""

    def __init__(
        self,
        chunks: list[KnowledgeChunk],
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self._tf: list[Counter[str]] = []
        self._doc_len: list[int] = []
        df: Counter[str] = Counter()
        for chunk in chunks:
            tokens = tokenize(chunk.search_text)
            counts = Counter(tokens)
            self._tf.append(counts)
            self._doc_len.append(len(tokens))
            df.update(counts.keys())
        self._df = df
        self._n = len(chunks)
        self._avgdl = (sum(self._doc_len) / self._n) if self._n else 0.0

    def _idf(self, term: str) -> float:
        df = self._df.get(term, 0)
        return math.log(1.0 + (self._n - df + 0.5) / (df + 0.5))

    def search(self, query: str, top_k: int = 5, max_per_doc: int = 2) -> list[RetrievalHit]:
        """返回 top_k 个片段；同一文档最多入选 max_per_doc 个，保证引用来源多样。"""

        q_counts = Counter(tokenize(query))
        if not q_counts or not self.chunks:
            return []
        scored: list[tuple[float, int]] = []
        for i, tf in enumerate(self._tf):
            dl = self._doc_len[i]
            norm = self.k1 * (1.0 - self.b + self.b * dl / self._avgdl) if self._avgdl else 0.0
            score = 0.0
            for term, qf in q_counts.items():
                f = tf.get(term, 0)
                if not f:
                    continue
                score += qf * self._idf(term) * (f * (self.k1 + 1.0)) / (f + norm)
            if score > 0:
                scored.append((score, i))
        scored.sort(key=lambda x: (-x[0], x[1]))

        hits: list[RetrievalHit] = []
        per_doc: Counter[str] = Counter()
        for score, i in scored:
            doc = self.chunks[i].doc
            if per_doc[doc] >= max_per_doc:
                continue
            hits.append(RetrievalHit(chunk=self.chunks[i], score=round(score, 3)))
            per_doc[doc] += 1
            if len(hits) >= top_k:
                break
        return hits


class KnowledgeBase:
    """知识库 + 索引，方便界面和 pipeline 复用。"""

    def __init__(self, chunks: list[KnowledgeChunk] | None = None) -> None:
        self.chunks = chunks if chunks is not None else load_chunks()
        self.index = BM25Index(self.chunks)

    def get(self, chunk_id: str) -> KnowledgeChunk | None:
        for c in self.chunks:
            if c.chunk_id == chunk_id:
                return c
        return None

    def search(self, query: str, top_k: int = 5) -> list[RetrievalHit]:
        return self.index.search(query, top_k=top_k)


def build_query(parsed: ParsedLog) -> str:
    """把解析到的异常证据转成检索查询（错误码 + 级别 + 异常 CAN 信号 + 解析问题）。"""

    parts: list[str] = []
    for e in parsed.events:
        if e.source == "UART":
            if e.level in ("WARN", "ERROR", "FATAL") or e.code:
                if e.code:
                    parts.append(e.code)
                if e.module:
                    parts.append(e.module)
                if e.message:
                    parts.append(e.message)
        else:  # CAN: 只把异常/关键状态加进查询
            if e.can_id == 0x201 and e.signals:
                if e.signals.get("fix") == "NO_FIX" or e.signals.get("satellites", 1) == 0:
                    parts.append("GNSS NO_FIX 无定位 satellites=0 HDOP 天线")
            elif e.can_id == 0x302 and e.signals:
                if e.signals.get("flags", 0) or e.signals.get("voltage_mv", 99999) < 11000:
                    parts.append("POWER_BUS 欠压 LOW_VOLTAGE BROWNOUT 电池 BEC 电压跌落")
            elif e.can_id == 0x101 and e.signals:
                if e.signals.get("mode") == "FAILSAFE":
                    parts.append("FAILSAFE 飞控 保护 动作")
            elif e.can_id == 0x301 and e.signals:
                if e.signals.get("faults"):
                    parts.append("ESC_TELEMETRY fault OVERCURRENT OVERTEMP STALL")

    for issue in parsed.issues:
        if issue.kind == "nmea_checksum":
            parts.append("NMEA 校验失败 校验和 UART 串口 噪声 波特率")
        elif issue.kind == "unparsed":
            parts.append("乱码 未解析 UART 串口 帧错误 波特率 接线")
        elif issue.kind == "malformed_can":
            parts.append("CAN 帧 格式 DLC 数据长度 非法")
    return " ".join(parts)


def retrieve(parsed: ParsedLog, kb: KnowledgeBase | None = None, top_k: int = 5) -> list[RetrievalHit]:
    kb = kb or KnowledgeBase()
    query = build_query(parsed)
    if not query.strip():
        return []
    return kb.search(query, top_k=top_k)
