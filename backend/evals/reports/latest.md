# AutoShield AI: evaluation report

- **Run:** 2026-12-11 14:47 UTC · app 0.1.0 · mode: LangSmith experiments
- **Models:** router `gpt-4o-mini` · agents `gpt-4o` (policy Q&A uses the router model) · embeddings `text-embedding-3-small` · judge `gpt-4o`
- **Stubbed:** GPT-4o Vision (canned damage assessments) and claim insertion; everything else is live (OpenAI, pgvector, Postgres policies, premium/payout engines).

## Summary

| Suite | Cases | Metric | Score | Threshold | Status |
|---|---|---|---|---|---|
| Supervisor routing | 42 | accuracy | 1.00 | ≥ 0.90 | ✅ |
| Tool selection (trajectory) | 18 | trajectory | 1.00 | ≥ 0.85 | ✅ |
|  |  | agent | 1.00 | ≥ 0.90 | ✅ |
|  |  | claim_id_grounded | 1.00 | ≥ 1.00 | ✅ |
| Retrieval (pgvector) | 28 | hit@1 | 0.96 | — |  |
|  |  | hit@3 | 1.00 | — |  |
|  |  | hit@5 | 1.00 | ≥ 0.85 | ✅ |
|  |  | mrr | 0.98 | ≥ 0.70 | ✅ |
| RAG answers (Q&A agent, LLM judge) | 28 | faithfulness | 1.00 | ≥ 0.85 | ✅ |
|  |  | correctness | 1.00 | ≥ 0.80 | ✅ |
|  |  | cites_sources | 1.00 | ≥ 0.80 | ✅ |
| Quote accuracy vs premium engine | 10 | quote_correct | 1.00 | ≥ 0.90 | ✅ |
|  |  | totals_in_reply | 1.00 | ≥ 0.90 | ✅ |
|  |  | no_invented_numbers | 1.00 | ≥ 0.90 | ✅ |

## Supervisor routing

**Confusion matrix** (rows: expected, columns: routed to)

| expected \ routed | quote | claims | policy_qa | error | recall |
|---|---|---|---|---|---|
| **quote** | 14 | 0 | 0 | 0 | 1.00 |
| **claims** | 0 | 12 | 0 | 0 | 1.00 |
| **policy_qa** | 0 | 0 | 16 | 0 | 1.00 |

No failed cases.

## Tool selection (trajectory)

No failed cases.

## Retrieval (pgvector)

No failed cases.

## RAG answers (Q&A agent, LLM judge)

No failed cases.

## Quote accuracy vs premium engine

No failed cases.
