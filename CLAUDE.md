# AutoShield AI

Multi-agent car insurance assistant: LangGraph supervisor routes to Quote / Claims (GPT-4o Vision) / Policy Q&A (RAG over pgvector) agents. FastAPI backend, React frontend, Postgres + pgvector, deployed to AWS EC2 (t4g.small, Mumbai; guide in `docs/aws-setup.md`).

## Layout
- `backend/app/`: `services/` (pure-Python premium, payout and vehicle logic, no LLM), `tools/` (LangChain tools), `agents/` (supervisor, specialists, prompts), `workflows/` (state, graph, runner), `rag/`, `db/`, `api/`
- `backend/data/knowledge_base/`: IRDAI summaries (markdown) ingested into pgvector
- `frontend/`: Vite + React 19 + TypeScript + Tailwind 4
- `deploy/`: docker compose (prod + dev override), host Nginx (`nginx/`: HTTP site, HTTPS template, shared headers/routes snippet), `scripts/setup_ec2.sh` (server setup; `DOMAIN=` gets a Let's Encrypt cert), `scripts/deploy.sh`
- `.github/workflows/`: `ci.yml` (PRs), `deploy.yml` (push to main: CI → arm64 images to GHCR → `deploy/scripts/deploy.sh` on EC2 via a forced-command SSH key → smoke test), `evals.yml` (manual, costs OpenAI credit). Guide: `docs/ci-cd.md`

## Run locally
```bash
# backend + Postgres (needs backend/.env, copied from backend/.env.example)
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.dev.yml --env-file backend/.env up -d --build
# after editing backend/.env: `up -d --force-recreate app` (a restart does NOT reload .env)

cd frontend && npm run dev           # http://localhost:5173 (proxies /api to :8000)
```
CLI against the graph: `docker compose ... exec app python -m scripts.chat -t <thread> "message" [--image /path]`
Other scripts: `scripts.ingest_kb [--dry-run]`, `scripts.search_kb "q"`, `scripts.seed_policies`, `scripts.draw_graph`.

Evals (real OpenAI calls, ~2 min): `docker compose ... exec app python -m evals.run_evals [-s routing] [--limit 3] [--upload]`. Datasets in `backend/evals/datasets/*.jsonl`, thresholds in `evals/suites.py`, report in `evals/reports/latest.md`; exits 1 on a regression. `--upload` syncs datasets and records LangSmith experiments.

## Test
```bash
cd backend && uv run ruff check . && uv run ruff format --check . && uv run pytest
# Postgres integration tests: set TEST_DATABASE_URL=postgresql://autoshield:<pw>@localhost:5432/autoshield_test
cd frontend && npm run lint && npm run typecheck && npm test
```
Graph and API tests use the scripted fake LLM in `backend/tests/fakes.py`: no OpenAI key needed.

## Rules
- The LLM never computes money: premiums and payouts come from `app/services/*`. Tools pass data to each other through graph state (`Command(update=...)`), not through LLM arguments.
- The UI renders quote and claim cards from structured tool output, not from the LLM's text.
- Tracing: each turn is one LangSmith trace `autoshield_turn` (tags `intent:*`, `agent:*`; metadata thread_id/env/version/tools/tokens). `/api/chat` returns its `run_id`; `POST /api/feedback` stores thumbs up/down on it.
- Demo policies: POL-2026-12345 (Swift, active), POL-2026-67890 (Creta, zero-dep), POL-2026-22222 (third-party only), POL-2025-11111 (lapsed).
