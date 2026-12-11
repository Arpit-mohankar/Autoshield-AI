"""Unit tests for the eval scoring functions (no LLM, no database)."""

import pytest

from evals import metrics

# Short names keep the cases readable on one line each.
VL, LZ, CP = "vehicle_lookup", "location_zone", "calculate_premium"
VP, AD, KB = "verify_policy", "analyze_damage_image", "policy_kb_search"


@pytest.mark.parametrize(
    ("actual", "expected", "mode", "ok"),
    [
        ([VL, CP], [VL, CP], "exact", True),
        ([CP], [VL, CP], "exact", False),
        ([VL, CP, CP], [VL, CP], "exact", False),
        # a group may run in either order (parallel tool calls)
        ([LZ, VL, CP], [[VL, LZ], CP], "exact", True),
        ([VL, CP, LZ], [[VL, LZ], CP], "exact", False),
        ([], [], "exact", True),
        ([KB], [], "exact", False),
        # in_order allows extra calls in between, but not a different order
        ([KB, KB], [KB], "in_order", True),
        ([VP, VP, AD], [VP, AD], "in_order", True),
        ([AD, VP], [VP, AD], "in_order", False),
        ([VL], [], "in_order", True),
        ([LZ, VL, CP], [[VL, LZ], CP], "in_order", True),
    ],
)
def test_trajectory_matches(actual, expected, mode, ok):
    assert metrics.trajectory_matches(actual, expected, mode) is ok


def test_trajectory_unknown_mode():
    with pytest.raises(ValueError):
        metrics.trajectory_matches([], [], "fuzzy")


def test_retrieval_rank_and_scores():
    hits = [
        {"source": "idv.md", "section": "Insured Declared Value (IDV) > What IDV means"},
        {"source": "ncb.md", "section": "No Claim Bonus (NCB) > NCB slabs: how it grows"},
    ]
    expected = [{"source": "ncb.md", "section": "ncb slabs"}]
    rank = metrics.first_relevant_rank(hits, expected)
    assert rank == 2
    assert metrics.hit_at_k(rank, 1) == 0.0 and metrics.hit_at_k(rank, 3) == 1.0
    assert metrics.reciprocal_rank(rank) == 0.5
    # same section name in a different file does not count
    assert metrics.first_relevant_rank(hits, [{"source": "add_ons.md", "section": "NCB"}]) is None
    assert metrics.reciprocal_rank(None) == 0.0 and metrics.hit_at_k(None, 5) == 0.0


def test_extract_amounts_handles_indian_grouping_and_ignores_small_numbers():
    text = (
        "IDV Rs 5,20,000 (20% depreciation), Comprehensive **Rs 18,757**, TP 3416. Age 2.5 years."
    )
    assert metrics.extract_amounts(text) == {520000, 18757, 3416}
    assert metrics.extract_amounts("Rs 1,234.50 and v1.2") == set()


def test_quote_figures_include_every_engine_number():
    quote = {
        "idv": 520000,
        "engine_cc": 1197,
        "ex_showroom_price": 650000,
        "plans": [
            {
                "name": "TP",
                "idv": 0,
                "third_party": 3416,
                "gst": 614,
                "total": 4030,
                "available": True,
            }
        ],
    }
    assert {520000, 1197, 650000, 3416, 614, 4030} <= metrics.quote_figures(quote)
    assert 1 not in metrics.quote_figures(quote)  # "available": True is not the figure 1


def test_citations_and_claim_ids():
    reply = "Your claim CLM-2026-900001 is submitted. _Sources: ncb.md (NCB slabs), idv.md_"
    assert metrics.cited_sources(reply) == {"ncb.md", "idv.md"}
    assert metrics.claim_ids(reply) == {"CLM-2026-900001"}


def test_confusion_matrix_counts_unknown_predictions_as_error():
    pairs = [("quote", "quote"), ("quote", "claims"), ("claims", "claims"), ("policy_qa", "oops")]
    m = metrics.confusion_matrix(pairs, ["quote", "claims", "policy_qa"])
    assert m["quote"] == {"quote": 1, "claims": 1, "policy_qa": 0, "error": 0}
    assert m["policy_qa"]["error"] == 1
