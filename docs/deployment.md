# Production & Free-Tier Deployment Guide

ResearchPilot supports two deployment paths:
1. **Docker Compose** (PostgreSQL 16 + pgvector + Redis + Celery Worker + FastAPI + Next.js)
2. **Free-Tier Split Cloud Deployment** (Vercel Frontend + Render Docker Backend + PostgreSQL/pgvector)

---

## Option 1: Full-Stack Docker Compose (Recommended for Self-Hosting)

Includes asynchronous **Celery + Redis** document workers and automatic Alembic database migrations (`001_initial_schema` + `002_pgvector_fts_indexes` creating pgvector HNSW and PostgreSQL GIN FTS indexes).

```bash
docker-compose up --build -d
```

Verify live services:
- Frontend Web App: `http://localhost:3000`
- FastAPI Swagger Docs: `http://localhost:8000/docs`
- Health Probe: `http://localhost:8000/health/ready`

---

## Option 2: Free Cloud Deployment (Vercel + Render)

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
