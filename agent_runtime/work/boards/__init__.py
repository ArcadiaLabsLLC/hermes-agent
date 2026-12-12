"""The todo boards part of the ``work`` feature: the workspace boards, their tasks, claims and schedules, and the
batch dispatcher that runs ready rows.

- ``model``: immutable Work scope and bounded wire values.
- ``context``: resolves chat identity at its existing owner; never persists another binding.
- ``store``: the Work operations over a workspace's todo boards and the writer.
- ``service``: resolves the current runtime's work authority on each call.
- ``work_store/``: the workspace todo boards themselves — the brain queue notes of every repo the workspace binds.
- ``batch/``: the batch dispatcher — ready todo rows planned into thick lanes, run, landed once.

Its console-private Task methods (``runtime.work.<operation>``) are the serve's ``serve_rpc/work_tasks.py``.

Outside code imports ``agent_runtime.work``, never this folder.
"""

__layer__ = "models"
