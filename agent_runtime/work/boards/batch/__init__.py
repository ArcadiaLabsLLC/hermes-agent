"""A batch is a task: its lanes are the task's claimed rows, landed together (owner ruling 2026-12-21).

Stores:

- ``lane_git``: where a lane works in git: worktrees beside the clone, lane and landing branches, ``--no-ff``
  merges, the fast-forward push.
- ``gate``: runs each slot's gate commands in its landing worktree and returns receipts; approve requires them
  green.

Lanes:

- ``landing``: land, approve and status of a task's lanes, read from git and the board each call.
- ``requests``: ``batch_request``, one console batch call authorized and scoped to its owner's workspace.

The console methods over it, ``runtime.batch.status|land|approve``, are the serve's ``rpc_methods/batch.py``.
"""

__layer__ = "models"
__all__: list[str] = []
