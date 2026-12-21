"""Run the AutoShield eval suites and write a markdown report.

    python -m evals.run_evals                         # all suites, results kept local
    python -m evals.run_evals -s routing -s quotes    # some suites
    python -m evals.run_evals --limit 3               # smoke test: first 3 cases per suite
    python -m evals.run_evals --upload                # sync datasets to LangSmith and record
                                                      # each suite as a LangSmith experiment

Every suite goes through langsmith.aevaluate(). Locally (default) nothing is sent to
LangSmith: tracing is switched off inside every case and score (see _untraced). With
--upload, the JSONL datasets are synced to LangSmith datasets (autoshield-<name>) and each
run is an experiment there, with a trace per case, so runs can be compared over time.

Exit code 1 if any metric falls below its threshold (see evals/suites.py).
Needs the dev stack (Postgres with the KB ingested and demo policies seeded) and an
OpenAI key. Run inside the app container, or from backend/ with DATABASE_URL pointing at
localhost.
"""

import argparse
import asyncio
import json
import sys
import time
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from langsmith import Client, aevaluate, tracing_context
from langsmith.schemas import Example

from app.config import get_settings
from app.logging_setup import configure_logging
from evals.harness import EvalEnv, eval_env
from evals.report import write_report
from evals.suites import SUITES, Suite

EVALS_DIR = Path(__file__).parent
DATASETS_DIR = EVALS_DIR / "datasets"
DEFAULT_REPORT = EVALS_DIR / "reports" / "latest.md"


@dataclass
class CaseResult:
    case_id: str
    inputs: dict
    reference: dict
    outputs: dict
    scores: dict[str, float]
    comments: dict[str, str]


@dataclass
class MetricResult:
    key: str
    score: float | None  # None when no case produced this metric
    threshold: float | None

    @property
    def passed(self) -> bool:
        return self.threshold is None or (self.score is not None and self.score >= self.threshold)


@dataclass
class SuiteResult:
    name: str
    title: str
    seconds: float
    cases: list[CaseResult]
    metrics: list[MetricResult] = field(default_factory=list)
    experiment_url: str | None = None

    @property
    def passed(self) -> bool:
        return all(m.passed for m in self.metrics)


# ── Datasets ─────────────────────────────────────────────────────────────────


def load_dataset(name: str) -> list[dict]:
    path = DATASETS_DIR / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def example_id(dataset: str, case_id: str) -> UUID:
    """Stable example IDs, so re-syncing a dataset updates examples instead of duplicating."""
    return uuid5(NAMESPACE_URL, f"autoshield-evals/{dataset}/{case_id}")


def langsmith_dataset_name(dataset: str) -> str:
    return f"autoshield-{dataset.replace('_', '-')}"


def sync_dataset(client: Client, dataset: str, cases: list[dict]) -> UUID:
    """Make the LangSmith dataset match the JSONL file: create, update and delete examples."""
    name = langsmith_dataset_name(dataset)
    if client.has_dataset(dataset_name=name):
        ds = client.read_dataset(dataset_name=name)
    else:
        ds = client.create_dataset(name, description=f"AutoShield evals: {dataset}.jsonl")

    existing = {ex.id: ex for ex in client.list_examples(dataset_id=ds.id)}
    wanted = {
        example_id(dataset, c["id"]): {
            "id": example_id(dataset, c["id"]),
            "inputs": c["inputs"],
            "outputs": c["outputs"],
            "metadata": {"case_id": c["id"]},
        }
        for c in cases
    }
    to_create = [ex for eid, ex in wanted.items() if eid not in existing]
    to_update = [
        ex
        for eid, ex in wanted.items()
        if eid in existing
        and (existing[eid].inputs, existing[eid].outputs) != (ex["inputs"], ex["outputs"])
    ]
    to_delete = [eid for eid in existing if eid not in wanted]
    if to_create:
        client.create_examples(dataset_id=ds.id, examples=to_create)
    if to_update:
        client.update_examples(dataset_id=ds.id, updates=to_update)
    if to_delete:
        client.delete_examples(to_delete)
    print(
        f"  dataset {name}: {len(to_create)} added, {len(to_update)} updated, "
        f"{len(to_delete)} removed"
    )
    return ds.id


def local_examples(dataset: str, cases: list[dict]) -> list[Example]:
    dataset_id = uuid5(NAMESPACE_URL, f"autoshield-evals/{dataset}")
    return [
        Example(
            id=example_id(dataset, c["id"]),
            dataset_id=dataset_id,
            inputs=c["inputs"],
            outputs=c["outputs"],
            metadata={"case_id": c["id"]},
        )
        for c in cases
    ]


# ── Running a suite ──────────────────────────────────────────────────────────


def _untraced(local: bool):
    """Tracing off for one case or score in local runs.

    It has to be set here, inside the call: aevaluate opens its own tracing context around
    each target and evaluator, which overrides one set around the whole run, and LangChain
    then posts the graph's child runs (to an auto-created experiment project) because the
    app enables LANGSMITH_TRACING.
    """
    return tracing_context(enabled=False) if local else nullcontext()


def _make_target(suite: Suite, env: EvalEnv, *, local: bool):
    async def target(inputs: dict) -> dict:
        try:
            with _untraced(local):
                return await suite.target(env, inputs)
        except Exception as exc:  # one failing case must not stop the suite
            return {"error": f"{type(exc).__name__}: {exc}"}

    target.__name__ = f"{suite.name}_target"
    return target


def _make_evaluator(suite: Suite, *, local: bool):
    async def evaluator(inputs: dict, outputs: dict, reference_outputs: dict) -> dict:
        if outputs.get("error"):
            scores = [(k, 0.0, outputs["error"]) for k in suite.metrics]
        else:
            with _untraced(local):  # the RAG judge makes LLM calls
                found = await suite.score(inputs, outputs, reference_outputs)
            scores = [(s.key, s.value, s.comment) for s in found]
        return {"results": [{"key": k, "score": v, "comment": c} for k, v, c in scores]}

    evaluator.__name__ = f"{suite.name}_evaluator"
    return evaluator


async def run_suite(
    suite: Suite, env: EvalEnv, *, client: Client | None, concurrency: int, limit: int | None
) -> SuiteResult:
    cases = load_dataset(suite.dataset)
    selected = cases[:limit] if limit else cases
    s = get_settings()
    metadata = {
        "suite": suite.name,
        "app_version": s.app_version,
        "router_model": s.openai_router_model,
        "agent_model": s.openai_agent_model,
        "embedding_model": s.openai_embedding_model,
    }

    if client:
        sync_dataset(client, suite.dataset, cases)
        ids = {example_id(suite.dataset, c["id"]) for c in selected}
        data = [
            ex
            for ex in client.list_examples(dataset_name=langsmith_dataset_name(suite.dataset))
            if ex.id in ids
        ]
    else:
        data = local_examples(suite.dataset, selected)

    started = time.monotonic()
    local = client is None
    results = await aevaluate(
        _make_target(suite, env, local=local),
        data=data,
        evaluators=[_make_evaluator(suite, local=local)],
        experiment_prefix=suite.name,
        metadata=metadata,
        max_concurrency=concurrency,
        upload_results=not local,
        client=client,
    )
    cases_out = []
    async for row in results:
        evals = row["evaluation_results"]["results"]
        cases_out.append(
            CaseResult(
                case_id=row["example"].metadata["case_id"],
                inputs=row["example"].inputs,
                reference=row["example"].outputs,
                outputs=row["run"].outputs or {},
                scores={e.key: e.score for e in evals},
                comments={e.key: e.comment for e in evals if e.comment},
            )
        )
    order = {c["id"]: i for i, c in enumerate(cases)}
    cases_out.sort(key=lambda c: order[c.case_id])

    result = SuiteResult(
        suite.name,
        suite.title,
        time.monotonic() - started,
        cases_out,
        experiment_url=results.url if client else None,
    )
    for key, threshold in suite.metrics.items():
        values = [c.scores[key] for c in cases_out if key in c.scores]
        score = sum(values) / len(values) if values else None
        result.metrics.append(MetricResult(key, score, threshold))
    return result


async def main(args: argparse.Namespace) -> int:
    s = get_settings()
    configure_logging("WARNING", json_logs=False)  # keep the console for results
    client = Client() if args.upload else None
    names = args.suite or list(SUITES)
    results: list[SuiteResult] = []

    async with eval_env() as env:
        for name in names:
            print(f"▶ {name} …", flush=True)
            result = await run_suite(
                SUITES[name], env, client=client, concurrency=args.concurrency, limit=args.limit
            )
            results.append(result)
            summary = ", ".join(
                f"{m.key} {m.score:.2f}" if m.score is not None else f"{m.key} n/a"
                for m in result.metrics
            )
            status = "PASS" if result.passed else "FAIL"
            print(f"  {status}  {len(result.cases)} cases in {result.seconds:.0f}s: {summary}")

    run_info = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "app_version": s.app_version,
        "router_model": s.openai_router_model,
        "agent_model": s.openai_agent_model,
        "embedding_model": s.openai_embedding_model,
        "judge_model": s.openai_agent_model,
        "mode": "LangSmith experiments" if args.upload else "local",
        "limit": args.limit,
    }
    report = Path(args.report)
    write_report(report, results, run_info)
    report.with_suffix(".json").write_text(
        json.dumps({"run": run_info, "suites": [asdict(r) for r in results]}, indent=2, default=str)
    )
    print(f"\nReport: {report}")

    failed = [m.key for r in results for m in r.metrics if not m.passed]
    if failed:
        print(f"FAILED thresholds: {', '.join(failed)}")
        return 1
    print("All thresholds met.")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("-s", "--suite", action="append", choices=list(SUITES), help="repeatable")
    p.add_argument("--upload", action="store_true", help="sync datasets + experiments to LangSmith")
    p.add_argument("--limit", type=int, help="only the first N cases of each suite")
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--report", default=str(DEFAULT_REPORT))
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args())))
