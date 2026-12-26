"""The saved flow charts as Eternia reads them back: one chart, the charts holding an agent, and
which chart set each steering edge.

``flow_graph.FlowGraphStore`` keeps each owner agent's chart verbatim; ``runtime.flow.apply`` writes
it. These are its reads (rows ``RT-PKG-ETERNIA-READS-A-SAVED-FLOW-CHART-BACK-WITH-ONE-CALL`` and
``RT-PKG-ETERNIA-READS-WHICH-AGENT-STEERS-WHICH-WITH-ONE-CALL``), so Eternia opens a chart as Hermes
saved it instead of from a copy kept on one device.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.flow_charts.flow_graph import FlowGraphDocError, FlowGraphStore, bound_agent_ids_of_stored, chart_access, chart_refusal, owner_instance_id_of, owner_scoped_children, parse_flow_graph_doc
from agent_runtime.workspace_access import Access, WorkspaceAccessUnknown

__layer__ = "stores"

__all__ = [
    "UNSCOPED_RECENT_FLOW_CHARTS",
    "flow_chart_access",
    "flow_chart_edge_origins",
    "read_flow_chart",
    "read_flow_chart_list",
]

#: How many charts an unscoped ``runtime.flow.list`` answers (a list call is lean and scoped).
UNSCOPED_RECENT_FLOW_CHARTS = 5


def _stored_charts(store: FlowGraphStore) -> list[dict[str, Any]]:
    return [stored for graph_id in store.list_ids() if (stored := store.get(graph_id)) is not None]


def flow_chart_access(graph_id: str, reader=None, *, store, stored: Any = False, check=None) -> Access:
    """The rule's answer for reading one chart: over its owner and every agent its nodes bind (``stored``: the
    chart as already read, ``None`` when none is stored; omitted, it is read). ``store`` is the agents' instance
    store the caller hands in, as every read here takes it. ``check``: the reader's check already begun."""

    if stored is False:
        stored = FlowGraphStore().get(graph_id)
    owner = owner_instance_id_of(stored["graph_id"] if stored else graph_id)
    return chart_access(reader, {owner} | bound_agent_ids_of_stored(stored), store=store, check=check)


def read_flow_chart(graph_id: str, *, store, reader=None) -> dict[str, Any]:
    """One saved chart: ``{found: true, graph_id, owner_instance_id, revision, doc, updated_at}``, the document as it
    was applied; ``{found: false, graph_id}`` when none is stored under *graph_id*."""

    stored = FlowGraphStore().get(graph_id)
    if (refused := chart_refusal(flow_chart_access(graph_id, reader, store=store, stored=stored))) is not None:
        return refused
    if stored is None:
        return {"found": False, "graph_id": graph_id}
    stored_id = str(stored.get("graph_id") or graph_id)
    return {
        "found": True,
        "revision": stored["revision"],
        "graph_id": stored_id,
        "owner_instance_id": owner_instance_id_of(stored_id),
        "doc": stored.get("doc"),
        "updated_at": stored.get("updated_at"),
    }


def read_flow_chart_list(*, store, instance_id: str | None = None, reader=None) -> list[dict[str, Any]]:
    """Lean chart rows ``{graph_id, owner_instance_id, revision, updated_at}``, newest first. With *instance_id*: every
    chart that binds that agent to a node or is that agent's own; without: the
    :data:`UNSCOPED_RECENT_FLOW_CHARTS` most recently saved."""

    rows = []
    for stored in _stored_charts(FlowGraphStore()):
        graph_id = str(stored.get("graph_id") or "")
        owner = owner_instance_id_of(graph_id)
        # MUTATION: drop this filter and test_a_scoped_chart_list_names_only_charts_holding_the_agent reddens.
        bound = bound_agent_ids_of_stored(stored)
        if instance_id is not None and instance_id != owner and instance_id not in bound:
            continue
        answer = chart_access(reader, {owner} | bound, store=store)
        if answer is Access.UNKNOWN:
            # Never a short list that says nothing: the caller answers membership_unavailable.
            raise WorkspaceAccessUnknown(graph_id)
        if answer is not Access.ALLOWED:
            continue
        rows.append({"graph_id": graph_id, "owner_instance_id": owner, "updated_at": stored.get("updated_at"),
                     "revision": stored["revision"]})
    rows.sort(key=lambda row: (str(row["updated_at"] or ""), row["graph_id"]), reverse=True)
    return rows if instance_id is not None else rows[:UNSCOPED_RECENT_FLOW_CHARTS]


def flow_chart_edge_origins() -> dict[tuple[str, str], str]:
    """``(parent, child) -> graph_id`` for every steering edge a saved chart draws: a chart asserts only its
    owner's edges (``flow_graph.owner_scoped_children``), so the edge ``owner -> child`` is that chart's."""

    origins: dict[tuple[str, str], str] = {}
    for stored in _stored_charts(FlowGraphStore()):
        try:
            doc = parse_flow_graph_doc(stored.get("doc"))
        except FlowGraphDocError:
            continue
        owner = owner_instance_id_of(doc.graph_id)
        for child, owner_steers in owner_scoped_children(doc, owner).items():
            if owner_steers:
                origins[(owner, child)] = doc.graph_id
    return origins
