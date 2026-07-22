"""Rough per-meeting processing cost estimation (USD)."""

WHISPER_COST_PER_MINUTE = 0.006
LLM_INPUT_PER_1M = 0.15
LLM_OUTPUT_PER_1M = 0.60
EMBEDDING_PER_1M = 0.02


def estimate_cost_usd(
    duration_seconds: float | None,
    transcript_chars: int,
    llm_prompt_tokens: int = 0,
    llm_completion_tokens: int = 0,
    embedding_tokens: int = 0,
) -> float:
    minutes = (duration_seconds or 0.0) / 60.0
    whisper = minutes * WHISPER_COST_PER_MINUTE
    fallback_tokens = transcript_chars // 4 or 0
    llm_in = (llm_prompt_tokens or fallback_tokens) / 1_000_000 * LLM_INPUT_PER_1M
    llm_out = (llm_completion_tokens or 400) / 1_000_000 * LLM_OUTPUT_PER_1M
    emb = (embedding_tokens or fallback_tokens) / 1_000_000 * EMBEDDING_PER_1M
    return round(whisper + llm_in + llm_out + emb, 6)
