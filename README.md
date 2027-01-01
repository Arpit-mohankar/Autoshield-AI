# AutoShield AI

**A multi-agent car insurance assistant for India.** It gives premium quotes, files damage claims from a photo, and answers policy questions from IRDAI-based documents. A LangGraph supervisor sends each message to one of three specialist agents. The agents call deterministic Python services for every rupee amount, so the LLM never does the maths.

**Live demo: [autoshield.duckdns.org](https://autoshield.duckdns.org)** (rate-limited; please be gentle with the OpenAI credit)

[![Deploy](https://github.com/Arpit-mohankar/Autoshield-AI/actions/workflows/deploy.yml/badge.svg)](https://github.com/Arpit-mohankar/Autoshield-AI/actions/workflows/deploy.yml)

## What it does

| Flow | Agent | Tools | Try asking |
|---|---|---|---|
| **Quote** | `quote_agent` | `vehicle_lookup` → `location_zone` → `calculate_premium` (or `third_party_premium`) | *"Quote for a 2022 Maruti Swift in Pune"* |
| **Claim from a photo** | `claims_agent` | `verify_policy` → `analyze_damage_image` (GPT-4o Vision) → `estimate_payout` → `file_claim` | *"File a claim on POL-2026-12345"* + a photo of a dent |
| **Policy Q&A** | `policy_qa_agent` | `policy_kb_search` (RAG over pgvector) | *"Does my policy POL-2026-67890 cover flood damage to the engine?"* |

Demo policies: `POL-2026-12345` (Swift, active), `POL-2026-67890` (Creta, zero depreciation), `POL-2026-22222` (third-party only), `POL-2025-11111` (lapsed).

Quotes and claims appear as cards in the chat (premium breakdown per plan, part-by-part payout with depreciation and deductible). The cards are built from the tools' structured output, not from the LLM's text. Conversations persist per thread, and every answer has thumbs up/down feedback, which is stored on its LangSmith trace.

## Architecture

### System overview

```mermaid
flowchart TB
    user([Customer's browser])

    subgraph ec2 [AWS EC2 t4g.small, Mumbai]
        nginx[Host Nginx<br/>HTTPS, security headers]
        subgraph compose [Docker Compose]
            web[web<br/>React 19 chat UI]
            subgraph app [app: FastAPI]
                api[API<br/>chat, reset, feedback<br/>rate limit, request IDs]
                graph_[LangGraph<br/>supervisor + 3 specialist agents]
                tools[Agent tools]
                engines[Pure-Python engines<br/>premium, payout, vehicle, location]
                rag[RAG retriever]
            end
            db[(Postgres 16 + pgvector<br/>policies, claims,<br/>knowledge base, checkpoints)]
            uploads[(uploads volume<br/>damage photos)]
        end
    end

    openai[OpenAI<br/>GPT-4o, GPT-4o-mini,<br/>Vision, embeddings]
    langsmith[LangSmith<br/>traces and feedback]

    user -->|HTTPS| nginx
    nginx -->|/| web
    nginx -->|/api| api
    api --> graph_
    api -->|damage photo| uploads
    graph_ --> tools
    graph_ -->|conversation state| db
    graph_ -->|route and reply| openai
    tools -->|every rupee amount| engines
    tools -->|policy questions| rag
    tools -->|policies, claims| db
    tools --> uploads
    tools -->|damage analysis| openai
    rag -->|vector search| db
    rag -->|embed query| openai
    api -.->|one trace per turn| langsmith
```

### Agent graph

The supervisor picks one specialist per message, and that agent calls its own tools in a loop until it can answer. A message with a new photo goes straight to the claims agent, with no LLM call. This view is simplified; the one generated from the code is in [`docs/graph.md`](docs/graph.md).

```mermaid
flowchart TD
    start([start]) --> supervisor{supervisor<br/>GPT-4o-mini}
    supervisor -->|quote| quote_agent[quote_agent<br/>GPT-4o]
    supervisor -->|claims| claims_agent[claims_agent<br/>GPT-4o]
    supervisor -->|policy_qa| policy_qa_agent[policy_qa_agent<br/>GPT-4o-mini]
    quote_agent <-->|tools| quote_tools[vehicle_lookup<br/>location_zone<br/>calculate_premium<br/>third_party_premium]
    claims_agent <-->|tools| claims_tools[verify_policy<br/>analyze_damage_image<br/>estimate_payout<br/>file_claim]
    policy_qa_agent <-->|tools| qa_tools[policy_kb_search]
    quote_agent --> finish([reply])
    claims_agent --> finish
    policy_qa_agent --> finish
```

### Deployment pipeline

```mermaid
flowchart LR
    push[Push to main] --> ci[CI<br/>lint, types, tests]
    ci --> build[Build arm64 images]
    build --> ghcr[(GHCR)]
    build --> deploy[Deploy to EC2<br/>over SSH]
    ghcr -.->|pull images| deploy
    deploy --> health{New commit<br/>healthy?}
    health -->|yes| live([Live])
    health -->|no| rollback[Roll back to<br/>previous images]
```

### Design decisions

- **The LLM never computes money.** Premiums and payouts come from pure-Python engines in [`backend/app/services`](backend/app/services), which use `Decimal` and simplified IRDAI rules: IDV depreciation by age, OD rate by engine cc, city zone loading, NCB, fixed third-party rates, 18% GST, and parts depreciation by material on claims. Each engine is unit-tested on its own.
- **Tools pass data through graph state, not through LLM arguments.** For example, `estimate_payout` reads the vision result that `analyze_damage_image` stored with `Command(update=...)`, so the model can't change the numbers between steps.
- **A supervisor router, then specialists.** A cheap `gpt-4o-mini` router classifies intent with structured output. The quote and claims agents run on `gpt-4o`; policy Q&A runs on `gpt-4o-mini`, which still scores 1.00 on the RAG evals at a fraction of the cost. Each agent only sees its own tools.
- **RAG on Postgres, not a separate vector store.** The knowledge base, policies, claims and LangGraph checkpoints all live in one Postgres with pgvector: one database to run and back up. Chunks are split by section (heading-aware) and carry their source, so answers can cite it.
- **Production basics:** per-IP rate limiting (20/min), OpenAI retries with backoff and timeouts, request IDs, structured JSON logs, friendly JSON errors, an upload size limit, and non-root containers.

## Evaluation

The eval suite ([`backend/evals`](backend/evals)) runs real OpenAI calls against labelled datasets and fails on regressions. Results from the last full run (2026-12-11):

| Suite | Cases | Metric | Score | Threshold |
|---|---|---|---|---|
| Supervisor routing | 42 | accuracy | **1.00** | ≥ 0.90 |
| Tool selection | 18 | trajectory · agent · claim id grounded | **1.00** · **1.00** · **1.00** | 0.85 · 0.90 · 1.00 |
| Retrieval (pgvector) | 28 | hit@5 · MRR | **1.00** · **0.98** | 0.85 · 0.70 |
| RAG answers (LLM judge) | 28 | faithfulness · correctness · cites sources | **1.00** · **1.00** · **1.00** | 0.85 · 0.80 · 0.80 |
| Quote accuracy | 10 | matches engine · totals in reply · no invented numbers | **1.00** · **1.00** · **1.00** | 0.90 each |

Full report with the routing confusion matrix: [`backend/evals/reports/latest.md`](backend/evals/reports/latest.md). Run it from GitHub (**Actions → Evals**) or locally with `python -m evals.run_evals`; `--upload` records a LangSmith experiment.

## Observability

Each chat turn is one LangSmith trace (`autoshield_turn`) tagged with the intent and agent, with token counts and the tools used. User feedback is attached to the trace.

## Deployment

- **Hosting:** one AWS EC2 `t4g.small` (ARM, 2 GB RAM) in Mumbai, running Docker Compose behind the host's Nginx. The whole stack uses about 300 MB of RAM. Guide: [`docs/aws-setup.md`](docs/aws-setup.md).
- **CI/CD** with GitHub Actions ([`docs/ci-cd.md`](docs/ci-cd.md)):
  - Every pull request runs ruff, pytest against a throwaway Postgres with pgvector, oxlint, `tsc`, Vitest and shellcheck.
  - Every merge into `main` builds arm64 images on a native ARM runner and pushes them to GHCR, then deploys over SSH. The deploy key is restricted to a single deploy command.
  - Each deploy waits until `/health` reports the new commit and rolls back automatically if it doesn't. From merge to live takes about 2 minutes.
- **HTTPS:** a Let's Encrypt certificate that renews automatically, HTTP/2, TLS 1.2+, HSTS, and a strict Content-Security-Policy.

| Monthly cost | |
|---|---|
| EC2 t4g.small + 30 GB disk + Elastic IP | ~$14.50, covered by AWS Free plan credits |
| Domain (DuckDNS) and certificate (Let's Encrypt) | free |
| OpenAI | ~$0.01 per quote turn (~3,500 tokens); ~$0.55 per full eval run |

## Run it locally

Needs Docker and an OpenAI API key.

```bash
cp backend/.env.example backend/.env        # set OPENAI_API_KEY (and LANGSMITH_* for tracing)
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.dev.yml --env-file backend/.env up -d --build
cd frontend && npm install && npm run dev   # http://localhost:5173
```

On first start, the app creates the schema, seeds the demo policies and loads the knowledge base. You can also chat from a terminal: `docker compose ... exec app python -m scripts.chat -t demo "Quote for a 2022 Swift in Pune"`.

## Tests

```bash
cd backend && uv run ruff check . && uv run pytest     # 128 tests
cd frontend && npm run lint && npm run typecheck && npm test
```

The graph and API tests use a scripted fake LLM, so they need no API key. The repository tests run against a real Postgres when `TEST_DATABASE_URL` is set, as CI does.

## Tech stack

| Layer | |
|---|---|
| Agents | LangGraph (supervisor router + tool-calling specialists), LangChain tools, OpenAI GPT-4o, GPT-4o-mini, GPT-4o Vision |
| RAG | Postgres 16 + pgvector, `text-embedding-3-small`, heading-aware chunking |
| Backend | Python 3.12, FastAPI, psycopg 3, structlog, slowapi, tenacity, uv |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, Vitest, oxlint |
| Quality | pytest, ruff, an eval suite with LLM-as-judge, LangSmith tracing and experiments |
| Infrastructure | Docker Compose, Nginx, AWS EC2 (Graviton), GitHub Actions, GHCR, Let's Encrypt |

## Project layout

```
backend/
  app/services/   premium, payout, vehicle and location engines (pure Python, no LLM)
  app/tools/      LangChain tools the agents call
  app/agents/     supervisor, specialists, prompts
  app/workflows/  graph state, graph, turn runner
  app/rag/        chunking, ingestion, retrieval
  app/api/        FastAPI routes, middleware, rate limit
  data/knowledge_base/   IRDAI-based policy documents (markdown)
  evals/          datasets, suites, runner, reports
frontend/src/     chat UI, quote and claim cards
deploy/           compose files, host Nginx, systemd unit, setup and deploy scripts
.github/workflows CI, deploy, evals
```

---

*A portfolio project. The premium and payout rules are simplified from IRDAI regulations for demonstration; this is not real insurance advice.*
