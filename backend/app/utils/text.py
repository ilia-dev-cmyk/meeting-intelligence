"""Text helpers: token estimation, sentence-aware chunking."""

import re

_SENTENCE_END = re.compile(r"(?<=[.!?؟\n])\s+")
_WORD = re.compile(r"\w+", re.UNICODE)


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def estimate_tokens(text: str) -> int:
    """Rough token estimate (~4 chars per token for English, works ok mixed)."""
    return max(1, len(text) // 4) if text else 0


def word_count(text: str) -> int:
    return len(_WORD.findall(text or ""))


def chunk_text(text: str, max_chars: int = 1200, overlap: int = 150) -> list[str]:
    """Split text into <=max_chars chunks on sentence boundaries with overlap."""
    text = normalize_whitespace(text)
    if not text:
        return []
    if max_chars <= 0 or len(text) <= max_chars:
        return [text]
    overlap = max(0, min(overlap, max_chars // 2))

    sentences = [s for s in _SENTENCE_END.split(text) if s]
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if not current:
            current = sentence
        elif len(current) + 1 + len(sentence) <= max_chars:
            current = f"{current} {sentence}"
        else:
            chunks.append(current)
            tail = current[-overlap:] if overlap else ""
            candidate = f"{tail} {sentence}".strip()
            current = candidate if len(candidate) <= max_chars else sentence
    if current:
        chunks.append(current)

    # Hard-split any oversized chunk (very long "sentence").
    final: list[str] = []
    for chunk in chunks:
        while len(chunk) > max_chars:
            final.append(chunk[:max_chars])
            chunk = chunk[max_chars - overlap:] if overlap else chunk[max_chars:]
        if chunk:
            final.append(chunk)
    return final
