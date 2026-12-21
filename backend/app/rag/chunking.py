"""Markdown-aware chunking for the knowledge base.

Strategy:
1. Split each document at headings (#, ##, ###), tracking the heading path so every
   chunk knows where it came from ("No Claim Bonus (NCB) > NCB slabs"). This gives
   precise citations and keeps one topic per chunk.
2. If a section is longer than `max_tokens`, pack its paragraphs greedily into
   several chunks, carrying the last paragraph over as overlap. Paragraphs (and
   therefore markdown tables) are never cut in half.
"""

import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache

import tiktoken

HEADING_RE = re.compile(r"^(#{1,3})\s+(.*\S)\s*$")


@dataclass(frozen=True)
class Chunk:
    source: str
    section: str
    content: str
    token_count: int

    @property
    def embedding_text(self) -> str:
        # Prefixing the heading path gives the embedding the topic context.
        return f"{self.section}\n\n{self.content}"

    @property
    def content_hash(self) -> str:
        raw = f"{self.source}|{self.section}|{self.content}".encode()
        return hashlib.sha256(raw).hexdigest()


@lru_cache
def _encoder() -> tiktoken.Encoding:
    return tiktoken.get_encoding("cl100k_base")  # tokenizer used by text-embedding-3-*


def count_tokens(text: str) -> int:
    return len(_encoder().encode(text))


def _split_sections(markdown: str) -> list[tuple[str, str]]:
    """Return (heading_path, body) pairs, skipping headings with no body text."""
    sections: list[tuple[str, str]] = []
    stack: list[str] = []
    body: list[str] = []

    def flush() -> None:
        text = "\n".join(body).strip()
        if text and stack:
            sections.append((" > ".join(stack), text))
        body.clear()

    for line in markdown.splitlines():
        m = HEADING_RE.match(line)
        if m:
            flush()
            level = len(m.group(1))
            stack[:] = stack[: level - 1]
            stack.append(m.group(2))
        else:
            body.append(line)
    flush()
    return sections


def _pack_paragraphs(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0
    for para in paragraphs:
        tokens = count_tokens(para)
        if current and current_tokens + tokens > max_tokens:
            chunks.append("\n\n".join(current))
            last = current[-1]
            current = [last] if count_tokens(last) <= overlap_tokens else []
            current_tokens = sum(count_tokens(p) for p in current)
        current.append(para)
        current_tokens += tokens
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def chunk_markdown(
    markdown: str, source: str, max_tokens: int = 500, overlap_tokens: int = 100
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for section, body in _split_sections(markdown):
        pieces = (
            [body]
            if count_tokens(body) <= max_tokens
            else _pack_paragraphs(body, max_tokens, overlap_tokens)
        )
        for piece in pieces:
            chunks.append(Chunk(source, section, piece, count_tokens(piece)))
    return chunks
