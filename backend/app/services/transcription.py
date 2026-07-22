"""Speech-to-text providers (OpenAI Whisper API / faster-whisper / offline stub)."""

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from app.config import Settings, get_settings


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str


@dataclass
class TranscriptResult:
    text: str
    segments: list[TranscriptSegment] = field(default_factory=list)
    language: str = "en"
    duration_seconds: float | None = None


class TranscriptionService(Protocol):
    provider_name: str = "base"

    async def transcribe(self, file_path: str) -> TranscriptResult: ...


# Deterministic demo transcript so the offline experience end-to-end is meaningful.
_STUB_TRANSCRIPT = (
    "Welcome everyone to the product planning meeting. "
    "Ali promised to deliver the quarterly report by Friday. "
    "Sara will prepare the marketing plan before the end of March. "
    "The deadline for the beta release is April 15th. "
    "Two tasks are still pending: the pricing page and the onboarding emails. "
    "Overall the team felt positive about the roadmap and the customer feedback."
)


class StubTranscriptionService:
    """Deterministic offline transcriber (dev/tests without API keys)."""

    provider_name = "stub"

    async def transcribe(self, file_path: str) -> TranscriptResult:
        await asyncio.sleep(0)
        sentences = [
            s.strip().rstrip(".") + "." for s in _STUB_TRANSCRIPT.split(". ") if s.strip()
        ]
        segments = []
        cursor = 0.0
        for sentence in sentences:
            end = cursor + max(2.0, len(sentence) / 15.0)
            segments.append(
                TranscriptSegment(start=round(cursor, 2), end=round(end, 2), text=sentence)
            )
            cursor = end
        return TranscriptResult(
            text=" ".join(s.text for s in segments),
            segments=segments,
            language="en",
            duration_seconds=round(cursor, 2),
        )


class OpenAIWhisperService:
    provider_name = "openai"

    def __init__(self, settings: Settings):
        from openai import AsyncOpenAI

        self._settings = settings
        self._client = AsyncOpenAI(
            api_key=settings.openai_api_key, base_url=settings.openai_base_url
        )

    async def transcribe(self, file_path: str) -> TranscriptResult:  # pragma: no cover
        with open(file_path, "rb") as handle:
            result = await self._client.audio.transcriptions.create(
                model=self._settings.whisper_model,
                file=handle,
                response_format="verbose_json",
                timestamp_granularities=["segment"],
            )
        data = result.model_dump()
        segments = [
            TranscriptSegment(
                start=float(s.get("start", 0.0)),
                end=float(s.get("end", 0.0)),
                text=str(s.get("text", "")).strip(),
            )
            for s in data.get("segments", [])
        ]
        return TranscriptResult(
            text=data.get("text", ""),
            segments=segments,
            language=data.get("language", "en"),
            duration_seconds=data.get("duration"),
        )


class FasterWhisperService:
    provider_name = "faster-whisper"

    def __init__(self, settings: Settings):  # pragma: no cover
        from faster_whisper import WhisperModel

        self._model = WhisperModel("base", device="cpu", compute_type="int8")

    async def transcribe(self, file_path: str) -> TranscriptResult:  # pragma: no cover
        def _run() -> TranscriptResult:
            segments_iter, info = self._model.transcribe(file_path)
            segments = [
                TranscriptSegment(start=s.start, end=s.end, text=s.text.strip())
                for s in segments_iter
            ]
            return TranscriptResult(
                text=" ".join(s.text for s in segments),
                segments=segments,
                language=info.language,
                duration_seconds=info.duration,
            )

        return await asyncio.to_thread(_run)


def extract_text_from_pdf(file_path: str) -> str:
    from pypdf import PdfReader

    reader = PdfReader(file_path)
    return "\n".join(page.extract_text() or "" for page in reader.pages).strip()


def is_pdf(path_or_name: str) -> bool:
    return Path(path_or_name).suffix.lower() == ".pdf"


def build_transcription_service(settings: Settings | None = None) -> TranscriptionService:
    settings = settings or get_settings()
    provider = settings.resolve_whisper_provider()
    if provider == "openai":
        return OpenAIWhisperService(settings)
    if provider == "faster-whisper":  # pragma: no cover
        return FasterWhisperService(settings)
    return StubTranscriptionService()
