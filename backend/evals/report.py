"""Markdown report for an eval run: summary table, routing confusion matrix, failed cases."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from evals.metrics import confusion_matrix

if TYPE_CHECKING:
    from evals.run_evals import CaseResult, SuiteResult

INTENTS = ["quote", "claims", "policy_qa"]


def _fmt(score: float | None) -> str:
    return "n/a" if score is None else f"{score:.2f}"


def _case_input(case: CaseResult) -> str:
    i = case.inputs
    if "message" in i:
        text = i["message"]
    elif "question" in i:
        text = i["question"]
    else:
        turns = [t["message"] if isinstance(t, dict) else t for t in i["turns"]]
        text = " ⟶ ".join(t or "(photo only)" for t in turns)
    return text.replace("|", "\\|").replace("\n", " ")


def _cell(text: str, limit: int = 300) -> str:
    text = text.replace("|", "\\|").replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _routing_section(result: SuiteResult) -> list[str]:
    pairs = [(c.reference["intent"], c.outputs.get("intent", "error")) for c in result.cases]
    matrix = confusion_matrix(pairs, INTENTS)
    lines = [
        "**Confusion matrix** (rows: expected, columns: routed to)",
        "",
        "| expected \\ routed | " + " | ".join([*INTENTS, "error"]) + " | recall |",
        "|---|" + "---|" * (len(INTENTS) + 2),
    ]
    for expected in INTENTS:
        row = matrix[expected]
        total = sum(row.values())
        recall = row[expected] / total if total else None
        cells = " | ".join(str(row[p]) for p in [*INTENTS, "error"])
        lines.append(f"| **{expected}** | {cells} | {_fmt(recall)} |")
    return [*lines, ""]


def write_report(path: Path, results: list[SuiteResult], run: dict) -> None:
    lines = [
        "# AutoShield AI: evaluation report",
        "",
        f"- **Run:** {run['date']} · app {run['app_version']} · mode: {run['mode']}"
        + (f" · first {run['limit']} cases per suite" if run.get("limit") else ""),
        f"- **Models:** router `{run['router_model']}` · agents `{run['agent_model']}` "
        f"(policy Q&A uses the router model) · embeddings `{run['embedding_model']}` · "
        f"judge `{run['judge_model']}`",
        "- **Stubbed:** GPT-4o Vision (canned damage assessments) and claim insertion; "
        "everything else is live (OpenAI, pgvector, Postgres policies, premium/payout engines).",
        "",
        "## Summary",
        "",
        "| Suite | Cases | Metric | Score | Threshold | Status |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        for i, m in enumerate(r.metrics):
            suite_cells = f"{r.title} | {len(r.cases)}" if i == 0 else " | "
            threshold = "—" if m.threshold is None else f"≥ {m.threshold:.2f}"
            status = "" if m.threshold is None else ("✅" if m.passed else "❌")
            lines.append(f"| {suite_cells} | {m.key} | {_fmt(m.score)} | {threshold} | {status} |")
    lines.append("")

    for r in results:
        lines += [f"## {r.title}", ""]
        if r.name == "routing":
            lines += _routing_section(r)

        if r.name == "retrieval":  # rank 2 is not a failure: list only misses in the top 5
            failures = [
                (c, "hit@5", c.comments.get("hit@5", ""))
                for c in r.cases
                if c.scores.get("hit@5") == 0.0
            ]
        else:
            failures = [
                (c, key, c.comments.get(key, ""))
                for c in r.cases
                for key, score in c.scores.items()
                if score < 1.0
            ]
        if not failures:
            lines += ["No failed cases.", ""]
            continue
        lines += ["| Case | Input | Metric | Why |", "|---|---|---|---|"]
        for case, key, comment in failures:
            lines.append(
                f"| `{case.case_id}` | {_cell(_case_input(case), 120)} | {key} | {_cell(comment)} |"
            )
        lines.append("")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))
