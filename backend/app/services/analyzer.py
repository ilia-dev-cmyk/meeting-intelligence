"""Transcript analysis: summary, action items, topics, sentiment (one LLM call)."""

import json

from pydantic import ValidationError

from app.core.logging import get_logger
from app.schemas.auth import MeetingAnalysis
from app.services.llm import LLMClient, record_llm_usage

logger = get_logger(__name__)

_SYSTEM_PROMPT = """You are a meeting-intelligence engine.
Analyze the meeting transcript and respond ONLY with a JSON object:
{
  "summary": "concise 3-5 sentence summary",
  "action_items": [{"task": "...", "assignee": "name or null", "deadline": "as stated or null", "status": "pending"}],
  "topics": ["topic1", "topic2"],
  "sentiment": {"label": "positive|neutral|negative|mixed", "score": 0.0-1.0}
}"""


class MeetingAnalysisService:
    def __init__(self, llm: LLMClient):
        self._llm = llm

    async def analyze(self, transcript: str) -> MeetingAnalysis:
        user_prompt = f"Transcript:\n{transcript[:15000]}"
        for attempt in (1, 2):
            response = await self._llm.complete(_SYSTEM_PROMPT, user_prompt, json_mode=True)
            record_llm_usage("analysis", self._llm.provider_name, response)
            parsed = self._parse(response.text)
            if parsed is not None:
                return parsed
            logger.warning("analysis_parse_retry", attempt=attempt)
        logger.warning("analysis_fallback_used")
        return MeetingAnalysis(
            summary=transcript[:400], sentiment={"label": "neutral", "score": 0.5}
        )

    @staticmethod
    def _parse(raw: str) -> MeetingAnalysis | None:
        text = raw.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:]
        try:
            return MeetingAnalysis.model_validate(json.loads(text))
        except (json.JSONDecodeError, ValidationError):
            return None
