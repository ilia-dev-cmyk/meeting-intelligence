"""LLM client abstraction (OpenAI-compatible or deterministic offline stub)."""

import re
from dataclasses import dataclass
from typing import Protocol

from app.config import Settings, get_settings
from app.core.metrics import LLM_CALLS, LLM_TOKENS


@dataclass
class LLMResponse:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMClient(Protocol):
    provider_name: str = "base"

    async def complete(self, system: str, user: str, json_mode: bool = False) -> LLMResponse: ...


class OpenAILLMClient:
    provider_name = "openai"

    def __init__(self, settings: Settings):
        from openai import AsyncOpenAI

        self._settings = settings
        self._client = AsyncOpenAI(
            api_key=settings.openai_api_key, base_url=settings.openai_base_url
        )

    async def complete(self, system: str, user: str, json_mode: bool = False) -> LLMResponse:  # pragma: no cover
        kwargs = {}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        result = await self._client.chat.completions.create(
            model=self._settings.llm_model,
            temperature=0.2,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            **kwargs,
        )
        usage = getattr(result, "usage", None)
        return LLMResponse(
            text=result.choices[0].message.content or "",
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
        )


class StubLLMClient:
    """Deterministic, offline, zero-cost LLM for dev and tests."""

    provider_name = "stub"

    async def complete(self, system: str, user: str, json_mode: bool = False) -> LLMResponse:
        if json_mode:
            return LLMResponse(text=self._analysis_json(user))
        return LLMResponse(text=self._chat_answer(user))

    # -- heuristic "analysis" --
    def _analysis_json(self, user_prompt: str) -> str:
        import json

        transcript_match = re.search(r"Transcript:\s*(.+)", user_prompt, re.DOTALL)
        transcript = (transcript_match.group(1) if transcript_match else user_prompt).strip()
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", transcript) if s.strip()]

        action_items = []
        deadline_pat = re.compile(
            r"\b(by|before|until)\s+([A-Z][a-z]+\s*\d*(?:st|nd|rd|th)?)", re.IGNORECASE
        )
        for sentence in sentences:
            lowered = sentence.lower()
            if any(k in lowered for k in ("will ", "promised", "deadline", "pending", "to do")):
                assignee = None
                m = re.match(r"([A-Z][a-z]+)\s+(will|promised)", sentence)
                if m:
                    assignee = m.group(1)
                d = deadline_pat.search(sentence)
                action_items.append(
                    {
                        "task": sentence.rstrip("."),
                        "assignee": assignee,
                        "deadline": d.group(0) if d else None,
                        "status": "pending" if "pending" in lowered else "open",
                    }
                )
        words = re.findall(r"\b[a-z]{5,}\b", transcript.lower())
        stop = {"meeting", "about", "their", "before", "still", "everyone", "promised"}
        freq: dict[str, int] = {}
        for w in words:
            if w not in stop:
                freq[w] = freq.get(w, 0) + 1
        topics = [w for w, _ in sorted(freq.items(), key=lambda kv: -kv[1])[:4]]
        sentiment = "positive" if any(
            k in transcript.lower() for k in ("positive", "great", "good", "excited")
        ) else "neutral"
        summary = " ".join(sentences[:2])
        return json.dumps(
            {
                "summary": summary or transcript[:300],
                "action_items": action_items,
                "topics": topics or ["general"],
                "sentiment": {"label": sentiment, "score": 0.65},
            }
        )

    # -- extractive "chat" --
    def _chat_answer(self, user_prompt: str) -> str:
        context_match = re.search(r"Context:(.*?)Question:", user_prompt, re.DOTALL)
        question_match = re.search(r"Question:\s*(.+)", user_prompt, re.DOTALL)
        context = context_match.group(1).strip() if context_match else ""
        question = question_match.group(1).strip() if question_match else ""
        snippets = [s.strip() for s in re.split(r"\[\d+\]", context) if s.strip()]
        q_terms = set(re.findall(r"\w+", question.lower())) - {"the", "what", "did", "are", "is", "a"}
        best = ""
        best_score = -1
        for snippet in snippets:
            words = set(re.findall(r"\w+", snippet.lower()))
            score = len(q_terms & words)
            if score > best_score:
                best, best_score = snippet, score
        if best:
            return f"Based on the meeting transcript: {best[:300]} [1]"
        return "The provided meeting context does not contain an answer to this question."


def build_llm_client(settings: Settings | None = None) -> LLMClient:
    settings = settings or get_settings()
    if settings.resolve_llm_provider() == "openai":
        return OpenAILLMClient(settings)
    return StubLLMClient()


def record_llm_usage(kind: str, provider: str, response: LLMResponse) -> None:
    LLM_CALLS.labels(kind=kind, provider=provider).inc()
    LLM_TOKENS.labels(kind="prompt").inc(response.prompt_tokens)
    LLM_TOKENS.labels(kind="completion").inc(response.completion_tokens)
