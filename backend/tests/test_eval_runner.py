"""The eval runner keeps local runs out of LangSmith (no network: tracing state is inspected
inside the target and evaluator)."""

from langsmith import tracing_context
from langsmith.utils import tracing_is_enabled

from evals.run_evals import _make_evaluator, _make_target
from evals.suites import Score, Suite

seen: dict[str, bool] = {}


async def _target(env, inputs):
    seen["target"] = tracing_is_enabled()
    return {"ok": True}


async def _score(inputs, outputs, reference):
    seen["evaluator"] = tracing_is_enabled()
    return [Score("accuracy", 1.0)]


SUITE = Suite("probe", "routing", "Probe", _target, _score, {"accuracy": None})


async def _run(local: bool) -> dict[str, bool]:
    seen.clear()
    # aevaluate wraps each target/evaluator call in its own tracing context like this one,
    # which overrides any context set around the whole run.
    with tracing_context(enabled=True):
        outputs = await _make_target(SUITE, env=None, local=local)({})
        await _make_evaluator(SUITE, local=local)({}, outputs, {})
    return dict(seen)


async def test_local_runs_disable_tracing_inside_target_and_evaluator():
    assert await _run(local=True) == {"target": False, "evaluator": False}


async def test_upload_runs_keep_tracing():
    assert await _run(local=False) == {"target": True, "evaluator": True}
