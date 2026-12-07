"""The serve profile beside the CLI's sticky profile — one owner for both readers.

Readers: the snapshot frame's ``parity.profile`` block
(``snapshot/envelope.parity_envelope``, re-stamped by
``core_cache/read.label_core``) and the ``runtime.profile.identity.get`` read
(``serve_rpc/profile_identity.py``), so the two answers cannot disagree while
the frame lives. Lives outside ``snapshot`` because a serve RPC never imports
that package (W0-G6).
"""

from __future__ import annotations

from agent_runtime.persona_templates.rows import _safe_model_label

__layer__ = "stores"

__all__ = ["runtime_profile_identity"]


def runtime_profile_identity() -> dict:
    """``name`` is the profile this serve runs (whose ``model.default`` agents
    resolve); ``cli_active_profile`` is the CLI's sticky profile, the one a bare
    ``hermes model`` in a terminal edits, and ``cli_active_profile_differs`` says
    the two are not the same profile. Additive keys on the parity block: a
    reader that ignores them is unchanged, so no contract bump (the "52 KEPT"
    rule in docs/agent-runtime-harness/02-runtime-data-and-shapes.md).

    Not a build input — no fingerprint covers the sticky marker — so
    ``core_cache.read.label_core`` re-stamps this block on every served core.
    """

    try:
        from agent_runtime.profile_context import active_profile_name

        name = active_profile_name()
    except Exception:
        name = None
    try:
        from agent_runtime.profile_context import cli_sticky_profile_name

        cli_name = cli_sticky_profile_name()
    except Exception:
        cli_name = None
    safe = _safe_model_label(str(name)) if name else None
    safe_cli = _safe_model_label(str(cli_name)) if cli_name else None
    serve = safe or "default"
    cli = safe_cli or "default"
    return {"name": serve, "cli_active_profile": cli, "cli_active_profile_differs": cli != serve}
