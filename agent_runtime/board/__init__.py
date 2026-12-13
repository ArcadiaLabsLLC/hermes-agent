"""The Mission Board's cards, their order and the board tool agents use, and the agent flow charts you draw, read back whole.

The door of the fork feature ``board``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its modules, by part:

The Mission Board
- ``models``: the board's vocabulary and bounds: scans, verb tokens, text bounds, card sort, idempotency-key grammar.
- ``defaults``: pure helpers for the board domain: the default-board factory, the content hash, the vocabulary constants.
- ``order``: fractional order-key math for board cards, a pure seam.
- ``files``: the board on disk: the two writers, where a card is, the per-directory scans, the conflict guard.
- ``card_mechanics``: the two mechanisms every card write consults under the board lock: ordering and idempotency receipts.
- ``adopt``: the realm-pull arms on the board store: adopt a remote board or card, resolve a conflict.
- ``summary``: the boards as Eternia reads them: board rows with their card rows, and the boards that would not read.
- ``rows``: the board's CLI row projections, re-keys of ``summary``'s builders.
- ``store``: ``BoardStore``, the single write chokepoint for the Mission Board domain.
- ``patches``: the board's ``state.patched`` producer, one ``board_card`` row per card write.

Flow charts
- ``flow_graph``: operator flow-graph documents, the authored agent map, ingested whole.
- ``flow_graph_reads``: the saved flow charts as Eternia reads them back.

Hard invariants (``docs/mission_control/BOARD_DESIGN``): cards are planning
state and never carry or mutate mission records; archive-never-delete (archived
cards move to ``archive/`` and their ids join the board's ``archived_card_ids``
resurrection-guard ledger); merge-friendly ordering (a fractional ``order_key``
allocated between neighbours by ``board_order``, tiebreak by ``card_id``).

Entry points and the modules to open, at most three:

* ``add_card`` / ``edit_card`` / ``move_card`` (the CLI, ``tools/board_tool``)
  → ``store`` → ``card_mechanics`` → ``files``.
* ``archive_card`` / ``restore_card`` → ``store`` → ``files``.
* ``scan_all`` / ``scan_cards`` (``realm_sync``, ``summary``,
  ``workspace_manage.remove_workspace``) → ``store`` → ``files``.
* ``read_board_list`` / ``read_board`` (``runtime.board.list`` / ``.get``) → ``summary`` → ``store``.
* ``adopt_remote_*`` / ``resolve_conflict`` (``board_sync``, the CLI) →
  ``adopt`` → ``files`` (the one-line delegation on ``BoardStore`` is not a hop).

Modules, lowest layer first (no module imports one above it — W0-G6):

==============  ======  =========================================================
module          layer   owns
==============  ======  =========================================================
defaults        models  the deterministic default-board factory, the semantic content hash used by realm-sync
                        change detection, and the small vocabulary constants
order           models  fractional order-key math for card order: the pure allocate / rebalance seam
models          models  ``BoardScan`` / ``CardScan``, the verb tokens,
                        ``ARCHIVED_LEDGER_CAP``, the text / title / actor / label
                        / checklist bounds, card sort, the idempotency-key grammar
files           stores  the board on disk: the two writers, where a card is, the
                        per-directory scans, the conflict guard, the locked
                        archive step
card_mechanics  stores  ``CardOrdering`` (the ONE ordering read; append /
                        allocate / rebalance) and ``IdempotencyReceipts``
                        (replay with typed refusals; record per board, per verb)
adopt           stores  the realm-pull arms: ``adopt_remote_board``,
                        ``adopt_remote_card``, ``resolve_conflict``
summary         stores  the board and card wire rows and the board list
                        (``boards_summary``, ``read_board_list``, ``read_board``): the frame's
                        ``boards`` and ``runtime.board.list`` answer from it
rows            stores  the CLI / method-twin row projections (``card_row``,
                        ``board_row``) — re-keys of ``summary``'s builders
store           stores  ``BoardStore`` — the verbs; nothing imports it but the map
patches         stores  the ``state.patched`` producer: one ``board_card`` row per card write, emitted inside the board lock
flow_graph      stores  the authored agent map (the flow chart), ingested whole and kept per owner agent
flow_graph_reads stores the saved flow charts read back: one chart, the charts holding an agent, which chart set each edge
==============  ======  =========================================================

Stores written: ``<boards_root>/<board_id>/`` (``board.json``, ``cards/``,
``archive/``, ``conflicts/``, the idempotency receipts) — this feature only.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and the realm sync
imports this door, so eager submodule imports would close an import cycle, and most importers need one module.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "board_active_card_count": "agent_runtime.board.rows",
    "board_archive_dir": "agent_runtime.board.locations",
    "board_archived_card_path": "agent_runtime.board.locations",
    "board_card_path": "agent_runtime.board.locations",
    "board_cards_dir": "agent_runtime.board.locations",
    "board_conflict_path": "agent_runtime.board.locations",
    "board_conflicts_dir": "agent_runtime.board.locations",
    "board_def_path": "agent_runtime.board.locations",
    "board_dir": "agent_runtime.board.locations",
    "board_idempotency_dir": "agent_runtime.board.locations",
    "board_idempotency_path": "agent_runtime.board.locations",
    "board_realm_held_path": "agent_runtime.board.locations",
    "board_row": "agent_runtime.board.rows",
    "boards_root": "agent_runtime.board.locations",
    "card_row": "agent_runtime.board.rows",
    "column_kind": "agent_runtime.board.rows",
    "adopt_remote_board": "agent_runtime.board.adopt",
    "adopt_remote_card": "agent_runtime.board.adopt",
    "archive_card_locked": "agent_runtime.board.files",
    "ARCHIVED_LEDGER_CAP": "agent_runtime.board.models",
    "BOARD_CARD_DESC_LIMIT": "agent_runtime.board.summary",
    "board_card_row": "agent_runtime.board.summary",
    "board_content_hash": "agent_runtime.board.defaults",
    "board_id_of_archived_card": "agent_runtime.board.files",
    "board_id_of_conflict": "agent_runtime.board.files",
    "boards_summary": "agent_runtime.board.summary",
    "BoardScan": "agent_runtime.board.models",
    "BoardStore": "agent_runtime.board.store",
    "bound_agent_ids": "agent_runtime.board.flow_graph",
    "bound_agent_ids_of_stored": "agent_runtime.board.flow_graph",
    "card_path_active": "agent_runtime.board.files",
    "CARD_PRIORITIES": "agent_runtime.board.defaults",
    "CardOrdering": "agent_runtime.board.card_mechanics",
    "CardScan": "agent_runtime.board.models",
    "classify_graph_owner_liveness": "agent_runtime.board.flow_graph",
    "default_board_id": "agent_runtime.board.defaults",
    "defaults": "agent_runtime.board.defaults",
    "flow_chart_edge_origins": "agent_runtime.board.flow_graph_reads",
    "flow_graph": "agent_runtime.board.flow_graph",
    "FlowGraphDocError": "agent_runtime.board.flow_graph",
    "FlowGraphStore": "agent_runtime.board.flow_graph",
    "GRAPH_HELD_REASON_OWNER_ALIASED": "agent_runtime.board.flow_graph",
    "GRAPH_HELD_REASON_OWNER_LIVE": "agent_runtime.board.flow_graph",
    "GRAPH_PRUNE_REASON_OWNER_NOT_LIVE": "agent_runtime.board.flow_graph",
    "guard_card_conflict": "agent_runtime.board.files",
    "IdempotencyReceipts": "agent_runtime.board.card_mechanics",
    "ignored_non_owner_edges": "agent_runtime.board.flow_graph",
    "ingest_flow_graph": "agent_runtime.board.flow_graph",
    "locate_card": "agent_runtime.board.files",
    "order": "agent_runtime.board.order",
    "owner_instance_id_of": "agent_runtime.board.flow_graph",
    "owner_scoped_children": "agent_runtime.board.flow_graph",
    "parse_flow_graph_doc": "agent_runtime.board.flow_graph",
    "read_board": "agent_runtime.board.summary",
    "read_board_list": "agent_runtime.board.summary",
    "read_flow_chart": "agent_runtime.board.flow_graph_reads",
    "read_flow_chart_list": "agent_runtime.board.flow_graph_reads",
    "reconcile_departed_agents": "agent_runtime.board.flow_graph",
    "reconcile_flow_graph_steering": "agent_runtime.board.flow_graph",
    "resolve_conflict": "agent_runtime.board.adopt",
    "scan_active_cards": "agent_runtime.board.files",
    "scan_archived_cards": "agent_runtime.board.files",
    "scan_card_dir": "agent_runtime.board.files",
    "store": "agent_runtime.board.store",
    "summary": "agent_runtime.board.summary",
    "VERB_ADD_CARD": "agent_runtime.board.models",
    "VERB_EDIT_CARD": "agent_runtime.board.models",
    "VERB_MOVE_CARD": "agent_runtime.board.models",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
