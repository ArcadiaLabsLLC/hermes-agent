"""The batch dispatcher — ready todo rows planned into thick lanes, run, landed once (dispatcher plan §3).

Plan ``docs/agent-runtime-harness/archive/dispatcher-and-libraries-2026-10-18.md`` §3, stage B2. The
package holds no state of its own: a batch IS its manifest note in the workspace's default brain plus
the rows' claim marks; every object here is rebuilt from those on each call.

Policy:

- ``planner``: plans ready rows into thick lanes, one per domain, budgeted by how many files each row names, with one
  landing lane; ``chosen`` picks the READY rows a plan's refs name.
- ``machine``: the batch and lane state tables, the budget rule and the land rule; any other move is refused.

Stores:

- ``manifest``: the batch manifest note in the default brain: render, parse and fold its lines, and its store over
  the writer.
- ``board_source``: ``BoardSource``, the dispatcher's reads of ready rows and its one-row claim, release, block and
  done writes over the boards and the writer.
- ``lane_git``: where a lane works in git: worktrees beside the clone, lane and landing branches, ``--no-ff``
  merges, the fast-forward push.

Lanes:

- ``lane_executor``: ``BatchLaneExecutor``, runs a lane as one persona turn in its own worktree with a rendered
  brief, and the landing lane's merges.
- ``gate``: runs each slot's gate commands in its landing worktree and returns receipts; approve requires them
  green.
- ``lander``: ``GitLander``, approve's fast-forward push of each landing worktree onto its repo's default branch;
  the ``Lander`` contract, ``UnbuiltLander`` and ``one_landing``, the machine's one landing slot.
- ``dispatcher``: ``BatchDispatcher``, plan, start, status, stop, land and approve a batch, settling lanes on each
  tick.
- ``row_endings``: ``ROW_ENDINGS``, a lane row's ending written to its board as the one source write it is.
- ``idle_box``: whether this box is quiet enough for a quiet-box lane to start.
- ``serve_wiring``: ``default_dispatcher``, the serve's dispatcher wired over the boards, brains, workspaces and
  agents.
- ``review``: checks a reviewed batch action against the exact manifest and execution evidence; release only
  retires an abandoned batch.
- ``usage``: what a batch lane's run cost, read from its turn record's token totals and priced at read time.
- ``requests``: ``batch_request``, one console batch call authorized and scoped to its owner's workspace, run on the
  serve's dispatcher.

The console methods over it, ``runtime.batch.plan|start|status|stop|land|approve``, are the serve's
``rpc_methods/batch.py``: each calls ``batch_request`` and shapes a refusal.
"""

__layer__ = "models"
__all__: list[str] = []
