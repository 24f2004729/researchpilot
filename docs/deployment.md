# Production & Free-Tier Deployment Guide

ResearchPilot supports three deployment paths:
1. **Unified Vercel Services (`vercel.json`)** (Next.js 14 Frontend + Python 3.12 FastAPI Backend in a single deployment)
2. **Docker Compose** (PostgreSQL 16 + pgvector + Redis + Celery Worker + FastAPI + Next.js)
3. **Free-Tier Split Cloud Deployment** (Vercel Frontend + Render Docker Backend + PostgreSQL/pgvector)

---

## Option 1: Unified Vercel Services Deployment (`vercel.json`)

The root [`vercel.json`](../vercel.json) configures Vercel Services (`framework: "services"`) with two coordinated runtimes:
- **`frontend`** (`apps/web`, Next.js `15.5.29`) serving `/`, `/login`, `/dashboard`, and `/workspaces/[workspaceId]`.
- **`backend`** (`services/api/main.py`, Python `3.12` FastAPI) serving `/api/v1/*` and `/health/*` (`/docs`, `/redoc`, and `/openapi.json` are disabled in production by default).

### Verified Live Deployment Status
- **Production Alias**: `https://researchpilot-eosin.vercel.app` (Vercel Hobby `$0` free plan; deployment `dpl_8M7pNLUn2CjS3j54KiwgsXx7Ru3M`, protected by Vercel Authentication / SSO Deployment Protection)
- **Zero-Cost (`$0`) Runtime Stack**: Runs with `LLM_PROVIDER="mock"`, `EMBEDDING_PROVIDER="local"` (CPU inference), `RATE_LIMIT_ENABLED="true"`, and serverless `/tmp` fallback (no paid add-ons or third-party AI API charges).
- **Verified Endpoints**:
  - `/` (`200 OK`, Next.js `15.5.29` prerendered shell with CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `Permissions-Policy`)
  - `/login` (`200 OK`, Next.js authentication page with CSP & security headers)
  - `/health/live` (`200 OK`, `{"status":"ok","service":"researchpilot-api"}`)
  - `/health/ready` (`200 OK`, `{"status":"ready","database":"connected","storage":"available"}`)
  - `/docs` & `/openapi.json` (`404 Not Found`, hidden in `ENVIRONMENT=production` unless `ENABLE_API_DOCS=true`)
  - `/api/v1/workspaces` (`401 Unauthorized` JSON error with `request_id`, `Cache-Control: no-store`, security headers, and `X-RateLimit-*` headers, confirming FastAPI routing and auth enforcement without Next.js rewrite conflicts)

### Required Vercel Environment Variables
Configured for `production` and `preview`:
- `AUTH_SECRET` (encrypted secret; must be non-default and at least 32 characters when `ENVIRONMENT="production"`)
- `NEXT_PUBLIC_API_URL="/api/v1"`
- `LLM_PROVIDER="mock"` (or `"openai"` / `"gemini"` with `LLM_API_KEY`)
- `EMBEDDING_PROVIDER="local"`
- `USE_RERANKER="true"`
- `RATE_LIMIT_ENABLED="true"`
- `ENVIRONMENT="production"`
- `VERCEL_SUPPORT_LARGE_FUNCTIONS="1"` (needed for the ~369.88 MB Python RAG dependency bundle)
- **Optional Access Hardening** (recommended before opening access beyond Vercel SSO):
  - `ALLOW_PUBLIC_REGISTRATION="false"` or `REGISTRATION_INVITE_CODE="<secret>"` to prevent open self-signup
  - `CORS_ORIGIN_REGEX` / `ALLOWED_ORIGINS` restricted strictly to deployed frontend origin(s)

> [!WARNING]
> **Ephemeral `/tmp` Persistence Caveat on Serverless**: Without `DATABASE_URL` and object storage configured, `services/api/src/config.py` automatically falls back under `VERCEL=1` to SQLite (`/tmp/researchpilot.db`) and `/tmp/researchpilot_storage`. Serverless `/tmp` storage is ephemeral across cold starts and separate function invocations. For durable multi-instance persistence in production on Vercel, configure `DATABASE_URL` (e.g., Neon/PostgreSQL with `pgvector`, running `alembic upgrade head`) and S3-compatible private object storage (`OBJECT_STORAGE_ENDPOINT`, `OBJECT_STORAGE_BUCKET`, `OBJECT_STORAGE_ACCESS_KEY`, `OBJECT_STORAGE_SECRET_KEY`).

---

## Option 2: Full-Stack Docker Compose (Recommended for Self-Hosting)

Includes asynchronous **Celery + Redis** document workers and automatic Alembic database migrations (`001_initial_schema` + `002_pgvector_fts_indexes` creating pgvector HNSW and PostgreSQL GIN FTS indexes).

```bash
docker-compose up --build -d
```

Verify live services:
- Frontend Web App: `http://localhost:3000`
- FastAPI Swagger Docs: `http://localhost:8000/docs`
- Health Probe: `http://localhost:8000/health/ready`

---

## Option 3: Free Cloud Split Deployment (Vercel Frontend + Render Backend)

### Step A: Backend API + PostgreSQL (`render.yaml`)
1. Push your fork to GitHub.
2. Open Render Dashboard -> **New +** -> **Blueprint** -> connect the repository (`render.yaml` is automatically detected).
3. Wait for `researchpilot-db` and `researchpilot-api` to reach healthy state (`/health/live`).
4. Run migrations against your Render database once:
   ```bash
   DATABASE_URL="<YOUR_RENDER_POSTGRES_URL>" alembic upgrade head
   ```
5. Note your backend URL, e.g., `https://researchpilot-api.onrender.com`.

> [!TIP]
> To enable live LLM synthesis at zero cost, set `LLM_PROVIDER=gemini` with an AI Studio API key (`LLM_API_KEY`) or `LLM_PROVIDER=openai` with `LLM_BASE_URL` pointing to an OpenAI-compatible inference server.

### Step B: Frontend Web App (`apps/web/vercel.json`)
1. Import repository into Vercel, setting **Root Directory** to `apps/web`.
2. Add environment variables in Vercel Project Settings:
   - `NEXT_PUBLIC_API_URL`: `https://researchpilot-api.onrender.com/api/v1`
   - `BACKEND_API_URL`: `https://researchpilot-api.onrender.com`
3. Deploy — then add your `https://<your-app>.vercel.app` URL to `ALLOWED_ORIGINS` in the Render backend environment.
