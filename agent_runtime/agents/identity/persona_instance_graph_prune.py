"""The reconciler's phase 5: owner-less flow graphs are archived.

A runtime flow graph IS one instance's blueprint (``runtime:<owner>``), so a
graph whose owner no longer resolves is an operator canvas addressed to an
agent the reconciler archived. :func:`prune_owner_less_flow_graphs` archives
those (never deletes), settles the steering the reaped map asserted, emits
``flow_graph.pruned`` per graph, and writes nothing on a dry run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from hermes_time import now

from agent_runtime.flow_charts import (
    GRAPH_HELD_REASON_OWNER_ALIASED,
    FlowGraphStore,
    bound_agent_ids_of_stored,
    classify_graph_owner_liveness,
    flow_inventory_failure,
    reconcile_departed_agents,
)
from agent_runtime.vocabulary import Event
from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore

__layer__ = "stores"


@dataclass
class _GraphPrune:
    """What phase 5 found and did; ``archive_dir`` is where reaped graphs go."""

    archive_dir: Any
    held: list[dict[str, Any]]
    pruned: list[dict[str, Any]]
    departed_steering: list[dict[str, Any]]

    def report(self, apply: bool) -> dict[str, Any]:
        return {
            "pruned": self.pruned,
            "held": self.held,
            "departed_steering": self.departed_steering,
            "archive_dir": str(self.archive_dir) if apply and self.pruned else None,
        }


def _settle_departed(store: PersonaInstanceStore, graph_id: str, owner: str, drawn: set[str]) -> list[dict[str, Any]]:
    """The owner-scoped steering settlement for one reaped map's drawn children."""
    if not drawn:
        return []
    return [
        {**item, "graph_id": graph_id}
        for item in reconcile_departed_agents(departed=drawn, owner_id=owner, store=store)
    ]


def _emit_graph_pruned(store: PersonaInstanceStore, entry: dict[str, Any]) -> None:
    store.event_log.append(
        Event(
            ts=now(),
            type="flow_graph.pruned",
            task_id=None,
            run_id=None,
            persona_id=None,
            payload={
                "graph_id": entry["graph_id"],
                "owner_instance_id": entry["owner_instance_id"],
                "reason": entry["reason"],
                "drawn_agent_count": entry["drawn_agent_count"],
                "archived_to": entry["archived_to"],
            },
        )
    )


def _reap_graph(store: PersonaInstanceStore, graph_store: FlowGraphStore, outcome: _GraphPrune,
                candidate: dict[str, Any], apply: bool) -> None:
    """One stale candidate: held when its owner still resolves, else reaped (settle, archive, emit)."""
    if reason := flow_inventory_failure(store):
        outcome.held.append({**candidate, "reason": reason})
        return
    owner = candidate["owner_instance_id"]
    # Recheck aliases under the writer. A transient read failure cannot prove retirement.
    try:
        store.get(owner)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        outcome.held.append({**candidate, "reason": "owner_unavailable"})
        return
    else:
        outcome.held.append({**candidate, "reason": GRAPH_HELD_REASON_OWNER_ALIASED})
        return
    graph_id = candidate["graph_id"]
    drawn = bound_agent_ids_of_stored(graph_store.get(graph_id)) - {owner}
    entry = {**candidate, "drawn_agent_count": len(drawn)}
    outcome.pruned.append(entry)
    if not apply:
        return
    outcome.departed_steering.extend(_settle_departed(store, graph_id, owner, drawn))
    archived = graph_store.archive_locked(graph_id, outcome.archive_dir)
    entry["archived_to"] = str(archived) if archived is not None else None
    _emit_graph_pruned(store, entry)


def prune_owner_less_flow_graphs(
    *,
    store: PersonaInstanceStore,
    live_instance_ids: set[str],
    apply: bool,
) -> dict[str, Any]:
    """Phase 5 body: archive every stored flow graph whose OWNER instance no
    longer resolves, and settle the steering the reaped map asserted.

    Owner liveness is the whole rule — never emptiness. The launcher creates a
    single self-node, zero-edge canvas on demand (``requested_by: launcher``)
    the moment an operator opens an agent's graph; that doc is intended, and a
    "looks empty" heuristic would delete a live agent's canvas between the open
    and the first drawn edge. So a graph whose owner resolves is held however
    empty, and a graph whose owner does not is reaped however richly drawn.

    Departure settlement: a reaped map's owner is gone, so the children it drew
    keep an inbound edge from a departed parent. Those are handed to the
    owner-scoped [reconcile_departed_agents], which strips ONLY that owner and
    preserves every other parent. Phase 3's liveness repair normally got there
    first (a departed owner is not a live parent), so these entries usually
    report ``changed: False`` — that is the phases agreeing, and the entries are
    accounted rather than dropped so a disagreement would be visible.
    """

    graph_store = FlowGraphStore()
    classified = classify_graph_owner_liveness(graph_store.list_ids(), live_instance_ids=live_instance_ids)
    outcome = _GraphPrune(
        archive_dir=graph_store.stale_dir() / now().strftime("%Y%m%dT%H%M%SZ_graph_prune"),
        held=list(classified["held"]),
        pruned=[],
        departed_steering=[],
    )
    for candidate in classified["stale"]:
        with graph_store.locked(candidate["graph_id"]):
            if graph_store.current(candidate["graph_id"]) is not None:
                _reap_graph(store, graph_store, outcome, candidate, apply)
    return outcome.report(apply)


__all__ = ["prune_owner_less_flow_graphs"]
