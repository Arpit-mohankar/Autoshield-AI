"""Pure scoring functions used by the eval suites (no LLM, no I/O; unit-tested)."""

import re
from collections.abc import Iterable, Sequence

# ── Retrieval ────────────────────────────────────────────────────────────────


def is_relevant(hit: dict, expected: Iterable[dict]) -> bool:
    """A hit is relevant if it comes from an expected file and its heading path contains
    the expected section name (case-insensitive). Heading paths look like
    'No Claim Bonus (NCB) > NCB slabs: how the discount grows each claim-free year'."""
    section = hit["section"].lower()
    return any(hit["source"] == e["source"] and e["section"].lower() in section for e in expected)


def first_relevant_rank(hits: Sequence[dict], expected: Sequence[dict]) -> int | None:
    """1-based rank of the first relevant hit, or None if none is relevant."""
    for rank, hit in enumerate(hits, 1):
        if is_relevant(hit, expected):
            return rank
    return None


def hit_at_k(rank: int | None, k: int) -> float:
    return 1.0 if rank is not None and rank <= k else 0.0


def reciprocal_rank(rank: int | None) -> float:
    return 1.0 / rank if rank else 0.0


# ── Tool trajectories ────────────────────────────────────────────────────────

Step = str | list[str]  # a tool name, or a group of tools that may run in any order


def trajectory_matches(actual: Sequence[str], expected: Sequence[Step], mode: str) -> bool:
    """Compare the tools an agent called with the expected trajectory.

    mode "exact":    actual is exactly the expected steps (groups in any order), nothing else.
    mode "in_order": the expected steps appear in this order; extra calls (a retry, a second
                     search) are allowed in between.
    """
    if mode == "exact":
        i = 0
        for step in expected:
            group = [step] if isinstance(step, str) else step
            if sorted(actual[i : i + len(group)]) != sorted(group):
                return False
            i += len(group)
        return i == len(actual)

    if mode == "in_order":
        start = 0
        for step in expected:
            group = [step] if isinstance(step, str) else step
            positions = []
            for name in group:
                try:
                    positions.append(actual.index(name, start))
                except ValueError:
                    return False
            start = max(positions) + 1
        return True

    raise ValueError(f"unknown trajectory match mode: {mode}")


# ── Numbers in replies ───────────────────────────────────────────────────────

_NUMBER_RE = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")


def extract_amounts(text: str, minimum: int = 1000) -> set[int]:
    """Whole numbers >= minimum written in the text, in Indian or Western digit grouping
    ('Rs 5,20,000', '18,757', '7897'). Small numbers (ages, percentages) are ignored."""
    amounts = set()
    for match in _NUMBER_RE.findall(text):
        value = float(match.replace(",", ""))
        if value >= minimum and value.is_integer():
            amounts.add(int(value))
    return amounts


def quote_figures(quote: dict) -> set[int]:
    """Every integer the premium engine put in a quote (IDV, OD, NCB, TP, GST, totals...)."""
    figures = {quote["idv"], quote["engine_cc"], quote["ex_showroom_price"]}
    for plan in quote["plans"]:
        figures |= {v for v in plan.values() if isinstance(v, int) and not isinstance(v, bool)}
    return figures


# ── Citations and claim IDs ──────────────────────────────────────────────────

_SOURCE_RE = re.compile(r"(?<![A-Za-z0-9.])[a-z][a-z0-9_]*\.md(?![A-Za-z0-9])")  # "idv.md_" too
_CLAIM_ID_RE = re.compile(r"\bCLM-\d{4}-\d+\b")


def cited_sources(text: str) -> set[str]:
    return set(_SOURCE_RE.findall(text))


def claim_ids(text: str) -> set[str]:
    return set(_CLAIM_ID_RE.findall(text))


# ── Classification ───────────────────────────────────────────────────────────


def confusion_matrix(
    pairs: Iterable[tuple[str, str]], labels: Sequence[str]
) -> dict[str, dict[str, int]]:
    """{expected: {predicted: count}}; predictions outside `labels` count as 'error'."""
    matrix = {e: dict.fromkeys([*labels, "error"], 0) for e in labels}
    for expected, predicted in pairs:
        matrix[expected][predicted if predicted in labels else "error"] += 1
    return matrix
