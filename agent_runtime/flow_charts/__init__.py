"""The agent flow charts you draw: the stored documents, ingested whole, and their reads.

The door of the fork feature ``flow-charts``, ordered below ``agents`` (an ingest steers agents through the instance
store its caller hands in): upstream code, the serve's RPC methods and every other fork feature import only the names
in ``__all__``; the modules here import one another, never this door. Its modules:

- ``flow_graph``: the authored agent map, ingested whole: the stored document, the owner's steering edges it asserts,
  and who may read or write a chart.
- ``flow_graph_reads``: the saved charts as Eternia reads them back: one chart, the charts holding an agent, and which
  chart drew each steering edge.

The surface is served lazily (PEP 562, ``lazy_door``): nothing loads until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "FlowGraphDocError": "agent_runtime.flow_charts.flow_graph",
    "FlowGraphStore": "agent_runtime.flow_charts.flow_graph",
    "GRAPH_HELD_REASON_OWNER_ALIASED": "agent_runtime.flow_charts.flow_graph",
    "bound_agent_ids_of_stored": "agent_runtime.flow_charts.flow_graph",
    "classify_graph_owner_liveness": "agent_runtime.flow_charts.flow_graph",
    "flow_chart_access": "agent_runtime.flow_charts.flow_graph_reads",
    "flow_chart_edge_origins": "agent_runtime.flow_charts.flow_graph_reads",
    "flow_inventory_failure": "agent_runtime.flow_charts.flow_graph",
    "ingest_flow_graph": "agent_runtime.flow_charts.flow_graph",
    "owner_instance_id_of": "agent_runtime.flow_charts.flow_graph",
    "parse_flow_graph_doc": "agent_runtime.flow_charts.flow_graph",
    "read_flow_chart": "agent_runtime.flow_charts.flow_graph_reads",
    "read_flow_chart_list": "agent_runtime.flow_charts.flow_graph_reads",
    "reconcile_departed_agents": "agent_runtime.flow_charts.flow_graph",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
