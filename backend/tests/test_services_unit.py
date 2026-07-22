"""Unit tests for pure services: analyzer, embeddings, cost, text utils, events."""

import json

from app.services.analyzer import MeetingAnalysisService
from app.services.cost import estimate_cost_usd
from app.services.embeddings import HashEmbeddingProvider, cosine_similarity
from app.services.events import RedisStatusPublisher, build_event
from app.services.llm import LLMResponse
from app.utils.enums import MeetingStatus
from app.utils.text import (
    chunk_text,
    estimate_tokens,
    normalize_whitespace,
    word_count,
)

# ------------------------------------------------------------------ analyzer


class _ScriptedLLM:
    provider_name = "scripted"

    def __init__(self, responses):
        self.responses = list(responses)

    async def complete(self, system, user, json_mode=False):
        return LLMResponse(text=self.responses.pop(0), prompt_tokens=1, completion_tokens=1)


async def test_analyzer_parses_valid_json():
    payload = {
        "summary": "A short summary.",
        "action_items": [{"task": "Ship it", "assignee": "Ali", "deadline": "Friday"}],
        "topics": ["release"],
        "sentiment": {"label": "positive", "score": 0.9},
    }
    analyzer = MeetingAnalysisService(_ScriptedLLM([json.dumps(payload)]))
    result = await analyzer.analyze("transcript text")
    assert result.summary == "A short summary."
    assert result.action_items[0].assignee == "Ali"
    assert result.action_items[0].status == "pending"
    assert result.sentiment.label == "positive"


async def test_analyzer_handles_fenced_json():
    payload = {"summary": "S.", "action_items": [], "topics": [], "sentiment": {"label": "neutral", "score": 0.5}}
    analyzer = MeetingAnalysisService(_ScriptedLLM([f"```json\n{json.dumps(payload)}\n```"]))
    result = await analyzer.analyze("x")
    assert result.summary == "S."


async def test_analyzer_retries_then_fallback():
    analyzer = MeetingAnalysisService(_ScriptedLLM(["garbage", "still garbage"]))
    result = await analyzer.analyze("fallback transcript content")
    assert result.summary == "fallback transcript content"[:400]
    assert result.sentiment.label == "neutral"
    assert result.action_items == []


async def test_analyzer_recovers_on_second_attempt():
    payload = {"summary": "ok", "action_items": [], "topics": ["a"], "sentiment": {"label": "neutral", "score": 0.4}}
    analyzer = MeetingAnalysisService(_ScriptedLLM(["not-json", json.dumps(payload)]))
    result = await analyzer.analyze("x")
    assert result.summary == "ok"


# ---------------------------------------------------------------- embeddings


async def test_hash_embeddings_deterministic_normalized():
    provider = HashEmbeddingProvider(dimensions=64)
    (a1, a2, b) = await provider.embed(["hello world", "hello world", "quantum physics"])
    assert a1 == a2
    assert len(a1) == 64
    assert abs(sum(v * v for v in a1) ** 0.5 - 1.0) < 1e-6
    assert cosine_similarity(a1, a1) > 0.999
    assert cosine_similarity(a1, b) < 0.9


def test_cosine_similarity_edges():
    assert cosine_similarity([], []) == 0.0
    assert cosine_similarity([1.0], [1.0, 2.0]) == 0.0
    assert cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0


# ---------------------------------------------------------------------- cost


def test_cost_estimation_monotonic_and_zero():
    assert estimate_cost_usd(None, 0) >= 0
    small = estimate_cost_usd(60, 1000)
    bigger = estimate_cost_usd(600, 10000)
    assert bigger > small


# ------------------------------------------------------------------ text utils


def test_normalize_and_counts():
    assert normalize_whitespace("  a  b\n c ") == "a b c"
    assert word_count("one two three") == 3
    assert estimate_tokens("abcd" * 10) >= 5


def test_chunk_text_cases():
    assert chunk_text("") == []
    assert chunk_text("short text") == ["short text"]

    long_text = ". ".join(f"Sentence number {i} about meetings" for i in range(40))
    chunks = chunk_text(long_text, max_chars=200, overlap=40)
    assert len(chunks) > 3
    assert all(len(c) <= 200 for c in chunks)
    assert "Sentence number 39" in chunks[-1]


def test_chunk_text_hard_splits_long_sentence():
    text = "x" * 1000
    chunks = chunk_text(text, max_chars=300, overlap=50)
    assert len(chunks) >= 3
    assert all(len(c) <= 300 for c in chunks)


# --------------------------------------------------------------------- events


def test_build_event_shape():
    event = build_event("m1", MeetingStatus.transcribing, "working")
    assert event["meeting_id"] == "m1"
    assert event["stage"] == "transcribing"
    assert event["progress"] == 25
    assert event["message"] == "working"
    assert event["timestamp"]


async def test_redis_publisher_never_raises_on_failure():
    class BrokenRedis:
        async def set(self, *args, **kwargs):
            raise ConnectionError("down")

        async def publish(self, *args, **kwargs):
            raise ConnectionError("down")

    publisher = RedisStatusPublisher(BrokenRedis())
    await publisher.publish("m1", MeetingStatus.finished)  # must not raise
