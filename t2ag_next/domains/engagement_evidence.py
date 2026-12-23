"""Compute counts and review scope from already permitted, verified facts.

These helpers neither verify source meaning nor grant access or adoption.
"""
from collections.abc import Iterable, Mapping, Set
from typing import Literal, TypedDict


class SourceRecord(TypedDict, total=False):
    origin: str | None
    reader: str | None
    firsthand: bool | None
    prior_exposure: bool | None


class SourceCount(TypedDict):
    count: int
    uncertain: bool


BasisEdge = tuple[str, Literal["needs", "via", "trial"], str]


class BasisReview(TypedDict):
    effective: list[BasisEdge]
    pending: list[str]


def independent_sources(records: Iterable[SourceRecord]) -> SourceCount:
    """Count distinct original utterances from distinct unexposed direct readers.

    A narrow quotation says nothing about delivery of the whole work, and this
    count says nothing about its effect. Unknown facts do not add a reader.
    """
    origins: dict[str, set[str]] = {}
    eligible: set[str] = set()
    uncertain = False
    for row in records:
        origin, reader = row.get("origin"), row.get("reader")
        firsthand, exposure = row.get("firsthand"), row.get("prior_exposure")
        if (not isinstance(origin, str) or not origin.strip()
                or not isinstance(reader, str) or not reader.strip()
                or type(firsthand) is not bool or type(exposure) is not bool):
            uncertain = True
            continue
        if firsthand:
            origins.setdefault(origin, set()).add(reader)
            if not exposure:
                eligible.add(origin)

    readers: set[str] = set()
    for origin, speakers in origins.items():
        if len(speakers) != 1:
            uncertain = True
        elif origin in eligible:
            readers.update(speakers)
    return {"count": len(readers), "uncertain": uncertain}


def review_basis(previous: list[BasisEdge], proposed: list[BasisEdge], *,
                 released: Mapping[BasisEdge, str], changed: Set[str]) -> BasisReview:
    """Retain omitted links and propagate review only along necessary support.

    Nodes are already version-distinct identifiers. A nonempty release receipt
    is supplied by the trusted caller, never inferred from an omitted edge.
    Previous order is retained, new edges follow proposed order, and changed
    nodes start in sorted order. Inputs are not modified.
    """
    proposed_set = set(proposed)
    withdrawn = {edge for edge, receipt in released.items()
                 if isinstance(receipt, str) and receipt.strip()}
    effective: list[BasisEdge] = []
    seen_edges: set[BasisEdge] = set()
    omitted: list[str] = []
    for edge in previous:
        if edge in withdrawn:
            continue
        if edge not in seen_edges:
            effective.append(edge)
            seen_edges.add(edge)
        if edge[1] == "needs" and edge not in proposed_set:
            omitted.append(edge[0])
    for edge in proposed:
        if edge not in seen_edges:
            effective.append(edge)
            seen_edges.add(edge)

    pending: list[str] = []
    seen_nodes: set[str] = set()
    for node in [*sorted(changed), *omitted]:
        if node not in seen_nodes:
            pending.append(node)
            seen_nodes.add(node)
    dependents: dict[str, list[str]] = {}
    for judgment, relation, source in effective:
        if relation == "needs":
            dependents.setdefault(source, []).append(judgment)
    for source in pending:
        for judgment in dependents.get(source, ()):
            if judgment not in seen_nodes:
                pending.append(judgment)
                seen_nodes.add(judgment)
    return {"effective": effective, "pending": pending}
