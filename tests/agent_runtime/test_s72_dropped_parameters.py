"""S72 / HA-1 — the parameters that were accepted and thrown away.

The tombstone registry deliberately cannot hold these. Its own docstring says
so: *"parameter absence — that is a signature fact, checked by calling; a name
scan would fire on any unrelated local called ``tasks``."* This file is the
"checked by calling" half.

Why each one mattered
=====================

``build_snapshot(task_store=, run_store=, incident_store=)``
------------------------------------------------------------
Not merely unused — a **fake affordance with a comment claiming the
opposite**. The three names were threaded through
``_build_snapshot_uncoalesced`` into ``_build_snapshot_in_runtime_scope``,
where an AST ``Name(Load)`` walk finds them never loaded (``agent_store``,
``event_log`` and ``prompt_skills_catalogs`` beside them ARE). Their only
surviving effect was on ``custom_stores``, the flag that BYPASSES coalescing —
so passing ``task_store=<fixture>`` bought you an uncoalesced build of the
DEFAULT stores while the comment above it read:

    Injected stores (tests, doctors) must observe exactly their own fixtures

A test that injected a task store and asserted on the frame was asserting on
the real store's data and being told it was looking at its fixture. That is
the failure mode the audit calls a wrong answer believed, and it is why the
fix is deletion rather than wiring: ``status.build_status`` is the function
that genuinely reads those three, and it still does.

``_risk_if_ignored(kind, severity)`` — ``kind`` never loaded; the body
branches on ``severity`` alone. A reader of the call site would reasonably
believe the risk sentence is kind-specific. It is not.
"""

from __future__ import annotations

import inspect


import agent_runtime.observability.health as observability


def test_risk_if_ignored_takes_only_what_it_branches_on():
    params = list(inspect.signature(observability._risk_if_ignored).parameters)
    assert params == ["severity"], (
        "`kind` is back on _risk_if_ignored. The body branches on `severity` "
        "alone, so a `kind` parameter advertises a kind-specific risk sentence "
        f"the function does not produce (params: {params})"
    )


