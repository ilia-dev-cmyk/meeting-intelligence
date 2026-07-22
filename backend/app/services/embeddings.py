"""Embedding providers: OpenAI or deterministic local hash embeddings."""

import hashlib
import math
import re
from typing import Protocol

from app.config import Settings, get_settings

_TOKEN = re.compile(r"\w+", re.UNICODE)


class EmbeddingProvider(Protocol):
    provider_name: str = "base"
    dimensions: int

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class OpenAIEmbeddingProvider:
    provider_name = "openai"

    def __init__(self, settings: Settings):
        from openai import AsyncOpenAI

        self._settings = settings
        self.dimensions = settings.embedding_dimensions
        self._client = AsyncOpenAI(
            api_key=settings.openai_api_key, base_url=settings.openai_base_url
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:  # pragma: no cover
        if not texts:
            return []
        result = await self._client.embeddings.create(
            model=self._settings.embedding_model, input=texts
        )
        return [list(item.embedding) for item in result.data]


class HashEmbeddingProvider:
    """Feature-hashing embeddings: deterministic, offline, surprisingly usable
    for lexical similarity. Perfect for dev, CI and zero-cost demos."""

    provider_name = "hash"

    def __init__(self, dimensions: int = 1536):
        self.dimensions = dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        tokens = _TOKEN.findall((text or "").lower())
        for token in tokens:
            digest = hashlib.sha1(token.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            return vec
        return [v / norm for v in vec]


def build_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    settings = settings or get_settings()
    if settings.resolve_embedding_provider() == "openai":
        return OpenAIEmbeddingProvider(settings)
    return HashEmbeddingProvider(dimensions=settings.embedding_dimensions)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
