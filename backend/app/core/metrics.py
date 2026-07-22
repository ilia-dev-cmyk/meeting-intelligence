"""Prometheus metrics registry (import-safe, single definition site)."""

from prometheus_client import Counter, Histogram

REQUEST_COUNT = Counter(
    "http_requests_total", "Total HTTP requests", ["method", "path", "status"]
)
REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds", "HTTP request latency", ["method", "path"]
)
PIPELINE_EVENTS = Counter(
    "pipeline_events_total", "Pipeline stage outcomes", ["stage", "outcome"]
)
PIPELINE_STAGE_DURATION = Histogram(
    "pipeline_stage_duration_seconds", "Pipeline stage duration", ["stage"]
)
LLM_CALLS = Counter("llm_calls_total", "LLM invocations", ["kind", "provider"])
LLM_TOKENS = Counter("llm_tokens_total", "LLM tokens consumed", ["kind"])
RAG_QUERIES = Counter("rag_queries_total", "RAG question-answering requests", ["result"])
