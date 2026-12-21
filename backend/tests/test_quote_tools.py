"""Quote tools that need no graph state (called directly, no LLM)."""

import json

from app.tools.quote_tools import third_party_premium


def test_third_party_premium_uses_irdai_slab_and_gst():
    result = json.loads(third_party_premium.invoke({"engine_cc": 1197}))
    assert result["third_party_premium"] == 3416
    assert result["gst"] == 614  # 18% truncated to the rupee, as in full quotes
    assert result["total"] == 4030


def test_third_party_premium_slab_boundaries():
    totals = {
        cc: json.loads(third_party_premium.invoke({"engine_cc": cc}))["third_party_premium"]
        for cc in (998, 1000, 1001, 1500, 1501)
    }
    assert totals == {998: 2094, 1000: 2094, 1001: 3416, 1500: 3416, 1501: 7897}


def test_third_party_premium_rejects_invalid_cc():
    assert third_party_premium.invoke({"engine_cc": 0}).startswith("ERROR")
