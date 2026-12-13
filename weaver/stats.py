"""Stats over the plan (A5-8): how many nodes there are of each status, kind, dimension
code and group.

A pure function of a loaded ``Plan``. Every controlled vocabulary appears in full and in
its own order, zeros included, so the stats of two plans line up key for key. Nothing is
dropped: each table sums to ``total``. A dimension assessed as ``?`` (unknowable) is its
own bucket; a missing one counts under ``UNASSESSED``. Groups are listed in the order
they first appear in the plan, the ungrouped under ``""``.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from .model import DIMENSIONS, KINDS, STATUSES, UNASSESSED, Plan


@dataclass(frozen=True)
class PlanStats:
    total: int
    status: dict[str, int]
    kind: dict[str, int]
    dimensions: dict[str, dict[str, int]]  # dimension name -> code -> count
    group: dict[str, int]


def plan_stats(plan: Plan) -> PlanStats:
    nodes = plan.nodes
    return PlanStats(
        total=len(nodes),
        status=_tally((n.status for n in nodes), STATUSES),
        kind=_tally((n.kind for n in nodes), KINDS),
        dimensions={name: _tally((getattr(n, name) or UNASSESSED for n in nodes),
                                 (*codes, UNASSESSED))
                    for name, codes in DIMENSIONS.items()},
        group=_tally((n.group for n in nodes), ()),
    )


def _tally(values: Iterable[str], vocabulary: Iterable[str]) -> dict[str, int]:
    """Counts per value: the vocabulary first, in its order and zeros included, then any
    other value in order of first appearance."""
    counts = Counter(values)  # a Counter keeps first-appearance order
    table = {key: counts.pop(key, 0) for key in vocabulary}
    table.update(counts)
    return table
