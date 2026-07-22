# 🧠 AI Meeting Intelligence Platform

A complete SaaS for turning meeting recordings (audio/video) and documents (PDF) into
**searchable, queryable knowledge**: transcription, summarization, action items, topics,
sentiment analysis, vector embeddings, semantic search and a **ChatGPT-style RAG chat**
over all your meetings ("What did Ali promise?", "Which tasks are still pending?").

Built with **FastAPI · Celery · Postgres + pgvector · Redis · MinIO/S3 · WebSocket ·
Prometheus · Docker · GitHub Actions · pytest (86% coverage)**.

---

## ✨ Feature map

| Area | What you get |
|---|---|
| **Authentication** | JWT access tokens, rotating one-time refresh tokens, RBAC (`admin` / `user`), audit-logged logins |
| **Upload** | Audio (mp3/wav/m4a/ogg/flac/aac), Video (mp4/mkv/mov/webm), PDF — streamed, size-limited, stored in S3/MinIO |
| **AI Pipeline** | Whisper transcription → summary → action items → topics → sentiment → chunking → vector embeddings (Celery background job) |
| **RAG Chat** | Ask anything across your meetings, with cited sources `[1]` (meeting title + timestamp); sessions & history persisted |
| **Semantic Search** | pgvector cosine similarity (HNSW index) over transcript chunks |
| **Dashboard** | File counts, processing time, cost (USD), users — overview + daily time-series |
| **Admin Panel API** | User management (role/active/delete), global file management, audit-log browser |
| **Realtime** | WebSocket stage events: `Uploading → Transcribing → Summarizing → Embedding → Finished/Failed` (Redis pub/sub) |
| **Storage** | S3 or MinIO, presigned download URLs |
| **Monitoring** | `/metrics` (Prometheus), `/health/live`, `/health/ready` (db/redis/storage), JSON structured logs with request IDs |
| **CI/CD** | GitHub Actions: ruff lint → alembic sanity (up/down/up) → pytest 80% coverage gate → Docker build |

---

## 🏗️ Architecture

```
            ┌────────────┐   HTTP/WS    ┌───────────────────────────────────────┐
            │   Client   ├─────────────►│ Nginx (reverse proxy, WS upgrade)     │
            └────────────┘              └───────────────┬───────────────────────┘
                                                        │
                                          ┌─────────────▼─────────────┐
                                          │ FastAPI (REST + WebSocket)│──► Postgres (users, meetings, chunks)
                                          │ JWT · RBAC · JSON logging │──► Redis (last-status, pub/sub)
                                          └──────┬──────────────┬─────┘──► MinIO/S3 (raw files)
                                                 │ enqueue      │ ▲ /metrics
                                          ┌──────▼──────────────▼─────┐
                                          │ Celery Worker (AI pipeline)│
                                          │ Whisper → Analyze → Embed  │
                                          └──────┬──────────────┬─────┘
                                                 ▼              ▼
                                        LLM / Whisper      pgvector (HNSW)
```

```
backend/
├── app/
│   ├── api/            # FastAPI routers (auth, files, meetings, chat, dashboard, admin, health, ws)
│   │   └── deps.py     # auth + RBAC + service DI
│   ├── core/           # db, security, logging, exceptions, metrics, celery, redis
│   ├── config/         # settings (pydantic-settings, 12-factor)
│   ├── middleware/     # request logging, prometheus
│   ├── models/         # SQLAlchemy 2.0 models
│   ├── schemas/        # pydantic v2 DTOs
│   ├── repositories/   # data access layer
│   ├── services/       # business logic: auth, storage, whisper, LLM, embeddings, RAG, pipeline, cost
│   ├── workers/        # celery tasks
│   └── utils/          # enums, text chunking
├── migrations/         # alembic (initial schema + pgvector)
├── scripts/            # create_admin
└── tests/              # 83 tests, 86% coverage
```

---

## 🚀 Quick start (Docker)

```bash
git clone <repo> && cd meeting-intelligence
make up                      # copies .env.example → .env, builds & starts everything

# create the first admin
make admin email=admin@example.com password=adminpass123 name="Root Admin"
```

| Service | URL |
|---|---|
| API + Swagger docs | http://localhost/docs |
| REST base | http://localhost/api/v1 |
| Flower (Celery) | http://localhost:5555 |
| Prometheus | http://localhost:9090 |
| MinIO console | http://localhost:9001 |

> **Zero-config AI**: without an OpenAI key the platform runs fully offline —
> a deterministic stub Whisper + stub LLM + local hash-embeddings keep every
> feature (pipeline, RAG, dashboard) working for demos and CI.
> Set `OPENAI_API_KEY` in `.env` and everything switches to real
> Whisper `whisper-1`, `gpt-4o-mini` and `text-embedding-3-small` automatically
> (`*_PROVIDER=auto`).

### Try it

```bash
TOKEN=$(curl -s -X POST localhost:80/api/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"u@x.com","password":"password123","full_name":"U"}' | jq -r .access_token)

curl -s -X POST localhost:80/api/v1/files -H "Authorization: Bearer $TOKEN" \
  -F "upload=@meeting.mp3;type=audio/mpeg"     # 202 -> {"meeting_id": "...", "status": "queued"}

curl -s localhost:80/api/v1/meetings/<id>/status -H "Authorization: Bearer $TOKEN"

curl -s -X POST localhost:80/api/v1/chat/query -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"question": "What deadlines are mentioned?"}'
```

### Live status over WebSocket

```js
const ws = new WebSocket(`ws://localhost/api/v1/ws/meetings/${meetingId}?token=${accessToken}`);
ws.onmessage = (m) => console.log(JSON.parse(m.data));
// {"stage":"transcribing","progress":25,...} → ... → {"stage":"finished","progress":100}
```

---

## 🔄 Pipeline states

`queued → transcribing → summarizing → embedding → finished | failed`

Every transition is (1) persisted to Postgres, (2) published to Redis
(`meeting:<id>:events` channel + last-status key), (3) streamed to WebSocket
clients, and (4) counted in Prometheus (`pipeline_events_total`,
`pipeline_stage_duration_seconds`). Failures store the error message on the
meeting and can be re-run via `POST /meetings/{id}/reprocess`.

---

## 🔌 API overview (v1)

```
POST /api/v1/auth/register | login | refresh | logout        # JWT + rotating refresh tokens
GET/PATCH /api/v1/auth/me ; POST /api/v1/auth/change-password

POST /api/v1/files                 # multipart upload (202, enqueue pipeline)
GET  /api/v1/files                 # paginated, owner-scoped
GET  /api/v1/files/{id}            # detail + presigned download URL
DELETE /api/v1/files/{id}

GET  /api/v1/meetings?status=…     # paginated list
GET  /api/v1/meetings/{id}         # summary, action_items, topics, sentiment, stats
GET  /api/v1/meetings/{id}/transcript
GET  /api/v1/meetings/{id}/status  # polling alternative to WS
POST /api/v1/meetings/{id}/reprocess

POST /api/v1/chat/query            # RAG Q&A with sources; creates/resumes session
POST /api/v1/chat/sessions ; GET /api/v1/chat/sessions
GET  /api/v1/chat/sessions/{id}/messages

GET  /api/v1/dashboard/overview    # totals, processing time, cost (admin: global + users)
GET  /api/v1/dashboard/timeseries?days=30

GET/PATCH/DELETE /api/v1/admin/users[...]   # RBAC: admin only
GET/DELETE       /api/v1/admin/files[...]
GET              /api/v1/admin/logs?action=…

GET /api/v1/health/live | /api/v1/health/ready   ;   GET /metrics   ;   WS /api/v1/ws/meetings/{id}
```

Errors have a consistent envelope: `{"detail": "...", "code": "..."}`
(`401 unauthorized`, `403 forbidden`, `404 not_found`, `409 conflict`, `413 payload_too_large`, `422 validation_error`).

---

## 🗄️ Data model

`users` (role), `refresh_tokens` (hashed, rotatable, revocable), `media_files`,
`meetings` (status, transcript, summary, action_items/topics/sentiment JSON,
duration, processing stats, cost), `transcript_chunks` (text + `vector(1536)`
embedding, HNSW index), `chat_sessions` / `chat_messages` (with sources),
`audit_logs` (every security-sensitive action).

---

## ⚙️ Configuration (env)

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | — | change in production! |
| `DATABASE_URL` | composed from `POSTGRES_*` | must be `postgresql+asyncpg://...` |
| `REDIS_URL` | `redis://localhost:6379/0` | also Celery broker/backend |
| `S3_ENDPOINT_URL` / `S3_*` | MinIO defaults | empty endpoint ⇒ real AWS S3 |
| `OPENAI_API_KEY` | empty ⇒ offline mode | enables real Whisper/GPT/embeddings |
| `LLM_PROVIDER` `WHISPER_PROVIDER` `EMBEDDING_PROVIDER` | `auto` | `auto`/`openai`/`stub`/`faster-whisper`/`hash` |
| `MAX_UPLOAD_SIZE_MB` | `512` | |
| `ACCESS_TOKEN_EXPIRE_MINUTES` / `REFRESH_TOKEN_EXPIRE_DAYS` | `30` / `7` | |

---

## 🧪 Testing

```bash
# needs Postgres+pgvector & Redis (or use the compose stack)
cd backend
python -m pytest                      # 83 tests
python -m pytest --cov=app            # 86% coverage (CI gate: ≥ 80%)
make lint                             # ruff
```

Tests run against a real Postgres (pgvector) with fake S3/Redis/Celery where
appropriate; the whole AI pipeline is executed end-to-end with offline
providers, including failure paths and WebSocket delivery.

## 🔁 CI/CD

`.github/workflows/ci.yml` on every push/PR:

1. **ruff** lint
2. **alembic** upgrade head → downgrade base → upgrade head (migration sanity)
3. **pytest --cov** with Postgres(pgvector)/Redis services, **fail under 80%**
4. **Docker build** of the backend image

## 📈 Observability

- **Metrics** — `http_requests_total`, `http_request_duration_seconds`, `pipeline_events_total{stage,outcome}`, `pipeline_stage_duration_seconds`, `llm_calls_total`, `rag_queries_total`
- **Health** — `/health/live`, `/health/ready` (checks DB `SELECT 1`, Redis `PING`, S3 `HeadBucket`; 503 on degraded)
- **Logs** — one structured JSON line per request (method/path/status/latency/request-id) and per pipeline event; audit actions persisted in `audit_logs` and browsable in the admin panel

---

## 🗺️ Roadmap

- React/Next.js frontend (dashboard charts, admin UI, chat interface) — the API is ready for it
- Speaker diarization (pyannote) & per-speaker sentiment
- Webhook notifications on `finished`
- Rate limiting middleware (Redis token bucket)
- Helm chart for Kubernetes

---

## License

MIT
