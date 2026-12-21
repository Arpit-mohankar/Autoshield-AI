"""Keep the eval datasets consistent with the code they test: if a KB heading, tool name,
catalog model or intent is renamed, these fail instead of the eval silently scoring 0."""

from pathlib import Path

import pytest

from app.rag.chunking import chunk_markdown
from app.services.vehicle_catalog import lookup_vehicle
from app.tools.claims_tools import CLAIMS_TOOLS
from app.tools.quote_tools import QUOTE_TOOLS
from app.tools.rag_tools import RAG_TOOLS
from app.workflows.graph import INTENT_TO_AGENT
from evals.harness import VISION_FIXTURES
from evals.run_evals import load_dataset
from evals.suites import SUITES, expected_quote

KB_DIR = Path(__file__).parents[1] / "data" / "knowledge_base"
TOOL_NAMES = {t.name for t in [*QUOTE_TOOLS, *CLAIMS_TOOLS, *RAG_TOOLS]}


@pytest.mark.parametrize("dataset", sorted({s.dataset for s in SUITES.values()}))
def test_case_ids_are_unique(dataset):
    ids = [c["id"] for c in load_dataset(dataset)]
    assert ids and len(ids) == len(set(ids))


def test_routing_labels_are_valid_intents():
    cases = load_dataset("routing")
    assert {c["outputs"]["intent"] for c in cases} == set(INTENT_TO_AGENT)
    for c in cases:
        for m in c["inputs"].get("history", []):
            assert m["role"] in {"user", "assistant"}


def test_tool_selection_names_agents_and_fixtures_exist():
    for c in load_dataset("tool_selection"):
        ref = c["outputs"]
        named = {t for step in ref["tools"] for t in ([step] if isinstance(step, str) else step)}
        assert named | set(ref.get("forbidden", [])) <= TOOL_NAMES, c["id"]
        assert ref["agent"] in INTENT_TO_AGENT.values(), c["id"]
        assert ref["match"] in {"exact", "in_order"}, c["id"]
        for turn in c["inputs"]["turns"]:
            assert turn.get("image") in {None, *VISION_FIXTURES}, c["id"]


def test_policy_qa_expected_sections_exist_in_the_kb():
    sections = {
        (path.name, chunk.section.lower())
        for path in KB_DIR.glob("*.md")
        for chunk in chunk_markdown(path.read_text(), path.name)
    }
    for c in load_dataset("policy_qa"):
        assert c["outputs"]["reference"], c["id"]
        for expected in c["outputs"]["sources"]:
            want = (expected["source"], expected["section"].lower())
            assert any(src == want[0] and want[1] in sec for src, sec in sections), (c["id"], want)


def test_quote_cases_resolve_in_catalog_and_engine():
    for c in load_dataset("quotes"):
        assert lookup_vehicle(c["outputs"]["vehicle"]) is not None, c["id"]
        assert expected_quote(c["outputs"])["plans"], c["id"]
