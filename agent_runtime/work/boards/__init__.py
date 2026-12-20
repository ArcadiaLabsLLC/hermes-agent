"""The todo boards part of the ``work`` feature: the workspace boards, their tasks, claims and schedules, and the
batch dispatcher that runs ready rows.

- ``model``: immutable Work scope and bounded wire values.
- ``context``: resolves chat identity at its existing owner; never persists another binding.
- ``store``: the Work operations over a workspace's todo boards and the writer.
- ``service``: resolves the current runtime's work authority on each call.
- ``sync``: a workspace's boards read after the writer's sync or observed without one, and the board a
  slot-less start lands in.
- ``sync_evidence``: compares a board's local checkout with its work tree and last fetched upstream (ahead, behind,
  dirty) and decides whether a pull is offered, never fetching.
- ``listing``: the list and inspect reads over a workspace's boards: filtered rows, parent tasks, archived endings.
- ``row_facts``: one scoped index of a workspace's live and archived rows, their tasks and subtasks, shared by
  list, inspect and edit review.
- ``row_policy``: decides which actions a row offers and which column it sits in (queued, active, needs you,
  history); columns are views, never status words.
- ``row_mutations``: re-checks a reviewed row has not changed, then prepares the exact writer steps for an edit or a
  card dropped into another column; a claim's turn is started on the serve's Work executor (``engine.start_row_turn``).
- ``row_tool``: ``work_row``, the agent's tool to mark its own claimed row (done, release, set status) from its turn.
- ``calling_turn``: the persona instance whose live turn is calling a Work tool (the row tool, the course tool).
- ``wire``: a row's and a board's wire shape, with the row's status word and note facts.
- ``assignee``: resolves who a row names and who writes it (the operator or a paired device), and checks a named
  agent instance exists.
- ``targets``: lists the agents and queues a row may be sent to from the account's chat directory, and resolves the
  chosen destination.
- ``links``: the workspace's links to other existing boards: list, link and unlink, with account and publish-right
  checks; a link grants no task authority.
- ``copy_spec``: builds the editable board template (columns, filter chips, source brains) Eternia copies into a
  personal or workspace board.
- ``run_targets``: matches running Work attempts to their live chat turns in running work, with cancel and restart
  offers.
- ``serve_hooks``: what the serve hands a schedule fire and the scheduler from the boards above their store: the
  board sync, the workspaces a schedule fire searches, a task's board pin and the batch automation.
- ``work_store/``: the workspace todo boards themselves — the brain queue notes of every repo the workspace binds.
- ``batch/``: the batch dispatcher — ready todo rows planned into thick lanes, run, landed once.

Its console-private Task methods (``runtime.work.<operation>``) are the serve's ``rpc_methods/work_tasks.py``.

Outside code imports ``agent_runtime.work``, never this folder.
"""

__layer__ = "models"
