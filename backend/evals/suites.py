"""The five eval suites: what each one runs (target), how it scores a case, and the
minimum average score for each metric (a regression below it fails the run)."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from langchain_core.messages import AIMessage, HumanMessage

from app.agents.supervisor import supervisor_node
from app.rag.retriever import retrieve
from app.services.premium_calc import calculate_premium
from app.services.vehicle_catalog import lookup_vehicle
from evals import metrics
from evals.harness import EvalEnv, run_conversation
from evals.judge import judge_answer


@dataclass(frozen=True)
class Score:
    key: str
    value: float
    comment: str = ""


Target = Callable[[EvalEnv, dict], Awaitable[dict]]
Scorer = Callable[[dict, dict, dict], Awaitable[list[Score]]]


@dataclass(frozen=True)
class Suite:
    name: str
    dataset: str  # file name (without .jsonl) in evals/datasets/
    title: str
    target: Target
    score: Scorer
    # metric key -> minimum average score, or None to report without a threshold
    metrics: dict[str, float | None] = field(default_factory=dict)


def _score(key: str, ok: bool, comment: str = "") -> Score:
    return Score(key, 1.0 if ok else 0.0, "" if ok else comment)


# ── Routing: supervisor intent classification ────────────────────────────────


async def routing_target(env: EvalEnv, inputs: dict) -> dict:
    messages = [
        HumanMessage(m["content"])
        if m["role"] == "user"
        else AIMessage(m["content"], name=m.get("name"))
        for m in inputs.get("history", [])
    ]
    state = {"messages": [*messages, HumanMessage(inputs["message"])]}
    if inputs.get("last_agent"):
        state["last_agent"] = inputs["last_agent"]
    update = await supervisor_node(state)
    return {"intent": update["intent"]}


async def routing_score(inputs: dict, outputs: dict, ref: dict) -> list[Score]:
    got, want = outputs["intent"], ref["intent"]
    return [_score("accuracy", got == want, f"expected {want}, got {got}")]


# ── Tool selection: the right tools, in the right order, by the right agent ──


async def conversation_target(env: EvalEnv, inputs: dict) -> dict:
    turns = [t if isinstance(t, dict) else {"message": t} for t in inputs["turns"]]
    return await run_conversation(env, turns)


async def tool_selection_score(inputs: dict, outputs: dict, ref: dict) -> list[Score]:
    tools = outputs["tools"]
    forbidden_used = sorted(set(tools) & set(ref.get("forbidden", [])))
    trajectory_ok = (
        metrics.trajectory_matches(tools, ref["tools"], ref["match"]) and not forbidden_used
    )
    trajectory_comment = f"called {tools}, expected {ref['tools']} ({ref['match']})"
    if forbidden_used:
        trajectory_comment += f"; forbidden tools used: {forbidden_used}"

    # The reply may only mention a claim ID that file_claim actually returned this turn.
    mentioned = metrics.claim_ids(outputs["reply"])
    invented = mentioned - {outputs.get("claim_id")}
    return [
        _score("trajectory", trajectory_ok, trajectory_comment),
        _score("agent", outputs["agent"] == ref["agent"], f"answered by {outputs['agent']}"),
        _score("claim_id_grounded", not invented, f"reply mentions unknown claim IDs {invented}"),
    ]


# ── Quote accuracy: the agent's quote equals the premium engine's ────────────

QUOTE_FIELDS = ("vehicle", "engine_cc", "ex_showroom_price", "age_years", "idv", "zone")


def expected_quote(ref: dict) -> dict:
    vehicle = lookup_vehicle(ref["vehicle"])
    assert vehicle is not None, f"dataset error: {ref['vehicle']} is not in the catalog"
    return calculate_premium(
        vehicle=vehicle.name,
        ex_showroom_price=vehicle.ex_showroom_price,
        engine_cc=vehicle.engine_cc,
        age_years=ref["age_years"],
        claim_free_years=ref["claim_free_years"],
        zone=ref["zone"],
    ).to_dict()


async def quote_score(inputs: dict, outputs: dict, ref: dict) -> list[Score]:
    quote = outputs.get("quote")
    if quote is None:
        comment = f"no quote produced (tools: {outputs['tools']})"
        return [
            Score(k, 0.0, comment)
            for k in ("quote_correct", "totals_in_reply", "no_invented_numbers")
        ]

    # 1. Did the agent pass the right inputs (car, age, NCB, zone) to the engine?
    want = expected_quote(ref)
    diffs = [
        f"{f}: got {quote[f]}, expected {want[f]}" for f in QUOTE_FIELDS if quote[f] != want[f]
    ]
    if quote["ncb_percent"] != want["ncb_percent"]:
        diffs.append(f"ncb_percent: got {quote['ncb_percent']}, expected {want['ncb_percent']}")
    if not diffs and quote["plans"] != want["plans"]:
        diffs.append("plan figures differ")

    # 2. Does the reply report the engine's totals, and only figures the engine produced?
    reply_amounts = metrics.extract_amounts(outputs["reply"])
    totals = {p["total"] for p in quote["plans"] if p["available"]}
    missing_totals = sorted(totals - reply_amounts)
    user_numbers = set().union(*(metrics.extract_amounts(t) for t in inputs["turns"]))
    invented = sorted(reply_amounts - metrics.quote_figures(quote) - user_numbers)

    return [
        _score("quote_correct", not diffs, "; ".join(diffs)),
        _score(
            "totals_in_reply", not missing_totals, f"totals missing from reply: {missing_totals}"
        ),
        _score("no_invented_numbers", not invented, f"amounts not from the engine: {invented}"),
    ]


# ── Retrieval: pgvector search ranks the right KB section ────────────────────

RETRIEVAL_K = 5


async def retrieval_target(env: EvalEnv, inputs: dict) -> dict:
    hits = await retrieve(env.pool, inputs["question"], k=RETRIEVAL_K, min_similarity=0.0)
    return {
        "hits": [
            {"source": h.source, "section": h.section, "similarity": h.similarity} for h in hits
        ]
    }


async def retrieval_score(inputs: dict, outputs: dict, ref: dict) -> list[Score]:
    if not ref["sources"]:
        return []  # out-of-scope question: nothing to retrieve, judged in the RAG suite
    rank = metrics.first_relevant_rank(outputs["hits"], ref["sources"])
    top = [f"{h['source']} > {h['section'].split(' > ')[-1]}" for h in outputs["hits"][:3]]
    comment = f"first relevant rank: {rank}; top 3: {top}"
    return [
        Score("hit@1", metrics.hit_at_k(rank, 1), comment),
        Score("hit@3", metrics.hit_at_k(rank, 3), comment),
        Score("hit@5", metrics.hit_at_k(rank, 5), comment),
        Score("mrr", metrics.reciprocal_rank(rank), comment),
    ]


# ── RAG answers: grounded, correct and cited ─────────────────────────────────
# Runs the policy Q&A agent directly: routing has its own suite, and a question routed
# elsewhere would otherwise score as a bad answer.


async def rag_target(env: EvalEnv, inputs: dict) -> dict:
    return await run_conversation(env, [{"message": inputs["question"]}], graph=env.qa_graph)


async def rag_score(inputs: dict, outputs: dict, ref: dict) -> list[Score]:
    verdict = await judge_answer(
        inputs["question"], outputs["reply"], outputs["contexts"], ref["reference"]
    )
    judge_comment = verdict.reasoning
    if verdict.unsupported_claims:
        judge_comment += f" Unsupported: {verdict.unsupported_claims}"
    scores = [
        _score("faithfulness", verdict.faithful, judge_comment),
        _score("correctness", verdict.correct, judge_comment),
    ]
    if ref["sources"]:
        retrieved = metrics.cited_sources(" ".join(outputs["contexts"]))
        cited = metrics.cited_sources(outputs["reply"])
        scores.append(
            _score(
                "cites_sources",
                bool(cited) and cited <= retrieved,
                f"cited {sorted(cited)}, retrieved {sorted(retrieved)}",
            )
        )
    return scores


# ── Registry ─────────────────────────────────────────────────────────────────

SUITES: dict[str, Suite] = {
    s.name: s
    for s in [
        Suite(
            "routing",
            "routing",
            "Supervisor routing",
            routing_target,
            routing_score,
            {"accuracy": 0.90},
        ),
        Suite(
            "tool_selection",
            "tool_selection",
            "Tool selection (trajectory)",
            conversation_target,
            tool_selection_score,
            {"trajectory": 0.85, "agent": 0.90, "claim_id_grounded": 1.0},
        ),
        Suite(
            "retrieval",
            "policy_qa",
            "Retrieval (pgvector)",
            retrieval_target,
            retrieval_score,
            {"hit@1": None, "hit@3": None, "hit@5": 0.85, "mrr": 0.70},
        ),
        Suite(
            "rag",
            "policy_qa",
            "RAG answers (Q&A agent, LLM judge)",
            rag_target,
            rag_score,
            {"faithfulness": 0.85, "correctness": 0.80, "cites_sources": 0.80},
        ),
        Suite(
            "quotes",
            "quotes",
            "Quote accuracy vs premium engine",
            conversation_target,
            quote_score,
            {"quote_correct": 0.90, "totals_in_reply": 0.90, "no_invented_numbers": 0.90},
        ),
    ]
}
