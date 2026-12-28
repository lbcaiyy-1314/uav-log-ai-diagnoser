"""加载 knowledge/*.md：front matter 元数据 + 按二级标题切块。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"


@dataclass(frozen=True)
class KnowledgeChunk:
    chunk_id: str
    doc: str
    title: str
    section: str
    text: str
    source: str
    source_label: str
    tags: tuple[str, ...] = ()

    @property
    def search_text(self) -> str:
        return " ".join([self.title, self.section, self.text, " ".join(self.tags)])

    @property
    def prompt_text(self) -> str:
        return f"[{self.chunk_id}] 《{self.title}》§ {self.section}\n{self.text}"


def _parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}, text
    meta: dict[str, str] = {}
    for line in lines[1:end]:
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip('"').strip("'")
    body = "\n".join(lines[end + 1 :]).strip()
    return meta, body


_H2_RE = re.compile(r"(?m)^##\s+(.+?)\s*$")


def _split_sections(body: str) -> list[tuple[str, str]]:
    matches = list(_H2_RE.finditer(body))
    if not matches:
        return [("概述", body.strip())] if body.strip() else []
    sections: list[tuple[str, str]] = []
    preamble = body[: matches[0].start()].strip()
    if preamble:
        sections.append(("概述", preamble))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        section = m.group(1).strip()
        content = body[m.end() : end].strip()
        if content:
            sections.append((section, content))
    return sections


def load_chunks(knowledge_dir: str | Path | None = None) -> list[KnowledgeChunk]:
    """读取目录下带 front matter 的 .md，切块并分配稳定编号 K01、K02…"""

    root = Path(knowledge_dir) if knowledge_dir else DEFAULT_KNOWLEDGE_DIR
    chunks: list[KnowledgeChunk] = []
    if not root.exists():
        return chunks
    for path in sorted(root.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        meta, body = _parse_front_matter(text)
        if not meta:
            continue  # 例如 README.md 不参与索引
        title = meta.get("title", path.stem)
        source = meta.get("source", "")
        source_label = meta.get("source_label", source)
        tags = tuple(t.strip() for t in meta.get("tags", "").split(",") if t.strip())
        for section, content in _split_sections(body):
            chunks.append(
                KnowledgeChunk(
                    chunk_id="",
                    doc=path.name,
                    title=title,
                    section=section,
                    text=content,
                    source=source,
                    source_label=source_label,
                    tags=tags,
                )
            )
    # 稳定编号：按文件顺序 + 文档内章节顺序
    numbered = [
        KnowledgeChunk(
            chunk_id=f"K{i:02d}",
            doc=c.doc,
            title=c.title,
            section=c.section,
            text=c.text,
            source=c.source,
            source_label=c.source_label,
            tags=c.tags,
        )
        for i, c in enumerate(chunks, start=1)
    ]
    return numbered
