-- AutoShield AI schema. Idempotent: safe to run on every startup.
-- LangGraph checkpoint tables are created separately by AsyncPostgresSaver.setup().

CREATE EXTENSION IF NOT EXISTS vector;

-- Knowledge base chunks for the Policy Q&A agent (RAG).
CREATE TABLE IF NOT EXISTS kb_chunks (
    id           BIGSERIAL PRIMARY KEY,
    source       TEXT        NOT NULL,          -- file name, e.g. ncb.md
    section      TEXT        NOT NULL,          -- heading path, e.g. "No Claim Bonus > Transfer"
    content      TEXT        NOT NULL,
    content_hash TEXT        NOT NULL UNIQUE,   -- sha256 of source+section+content: idempotent ingest
    metadata     JSONB       NOT NULL DEFAULT '{}'::jsonb,
    embedding    vector(1536) NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- HNSW index for fast approximate cosine-distance search (<=>).
CREATE INDEX IF NOT EXISTS kb_chunks_embedding_hnsw
    ON kb_chunks USING hnsw (embedding vector_cosine_ops);

-- Demo policies the Claims agent verifies against.
CREATE TABLE IF NOT EXISTS policies (
    policy_no      TEXT PRIMARY KEY,                 -- e.g. POL-2026-12345
    holder_name    TEXT        NOT NULL,
    vehicle_make   TEXT        NOT NULL,
    vehicle_model  TEXT        NOT NULL,
    registration   TEXT        NOT NULL,
    engine_cc      INTEGER     NOT NULL,
    vehicle_age_years NUMERIC(4,1) NOT NULL,
    idv            INTEGER     NOT NULL,
    plan           TEXT        NOT NULL CHECK (plan IN ('third_party', 'comprehensive')),
    zero_dep       BOOLEAN     NOT NULL DEFAULT FALSE,
    ncb_percent    INTEGER     NOT NULL DEFAULT 0,
    start_date     DATE        NOT NULL,
    end_date       DATE        NOT NULL,
    status         TEXT        NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'lapsed', 'cancelled'))
);

-- Claims filed through the assistant (FNOL: first notice of loss).
CREATE TABLE IF NOT EXISTS claims (
    claim_id        TEXT PRIMARY KEY,                -- e.g. CLM-2026-000123
    policy_no       TEXT        NOT NULL REFERENCES policies(policy_no),
    thread_id       TEXT,
    description     TEXT        NOT NULL,
    damage          JSONB       NOT NULL,            -- vision analysis output
    repair_estimate INTEGER     NOT NULL,
    payout          INTEGER     NOT NULL,
    breakdown       JSONB       NOT NULL,            -- depreciation, deductible, caps
    status          TEXT        NOT NULL DEFAULT 'submitted',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE SEQUENCE IF NOT EXISTS claim_seq START 1;
