"""Which profile this process serves, beside the CLI's sticky profile — one owner for both readers.

Readers: the snapshot frame's ``parity.profile`` block
(``snapshot/envelope.parity_envelope``, re-stamped by
``core_cache/read.label_core``) and the ``runtime.profile.identity.get`` read
(``serve_rpc/profile_identity.py``), so the two answers cannot disagree while
the frame lives. Lives outside ``snapshot`` because a serve RPC never imports
that package (W0-G6).
"""

from __future__ import annotations

import os

__layer__ = "stores"

__all__ = ["active_profile_name", "cli_sticky_profile_name", "runtime_profile_identity"]


def active_profile_name() -> str:
    """Return the current Hermes profile name without assuming Alice is head.

    Mission Control can be driven from any Hermes profile. Prefer the explicit
    profile environment set by the CLI/gateway, then derive the name from the
    active HERMES_HOME path, then fall back to the legacy active_profile marker
    or default profile.
    """
    from hermes_cli.profiles import get_active_profile, normalize_profile_name

    raw = os.environ.get("HERMES_PROFILE", "").strip()
    if raw:
        return normalize_profile_name(raw)
    from hermes_constants import get_hermes_home

    home = get_hermes_home()
    if home.parent.name == "profiles" and home.name:
        return normalize_profile_name(home.name)
    # The sticky-marker fallback reads through the CANONICAL resolver
    # (hermes_cli.profiles → hermes_constants.get_default_hermes_root), never a
    # hand-spelled ``Path.home() / ".hermes"``: that spelling is the wrong
    # location on native Windows (the platform default is %LOCALAPPDATA%\
    # hermes), so this fallback read a marker file no other code wrote and
    # ``agents --json``'s source_profile column lied under ambient environment
    # (2026-08-12 root-observability wave).
    return normalize_profile_name(get_active_profile() or "default")


def cli_sticky_profile_name() -> str:
    """The CLI's sticky ``active_profile`` — the profile a bare ``hermes`` in a terminal edits.

    Deliberately NOT :func:`active_profile_name`: that is the profile THIS
    process serves (``HERMES_PROFILE`` / ``HERMES_HOME`` first), and a serve
    started on ``base`` keeps serving ``base`` after the operator runs
    ``hermes profile use gpt-launcher`` in a shell. ``hermes model`` from that
    shell then writes gpt-launcher's ``model.default`` while the agents keep
    resolving base's — the split the snapshot envelope reports so the launcher
    can say so.
    """

    from hermes_cli.profiles import get_active_profile, normalize_profile_name

    return normalize_profile_name(get_active_profile() or "default")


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
        name = active_profile_name()
    except Exception:
        name = None
    try:
        cli_name = cli_sticky_profile_name()
    except Exception:
        cli_name = None
    # Imported here: profile_context reads active_profile_name through this module at its own import,
    # and the persona templates import profile_context back.
    from agent_runtime.persona_templates.rows import _safe_model_label

    safe = _safe_model_label(str(name)) if name else None
    safe_cli = _safe_model_label(str(cli_name)) if cli_name else None
    serve = safe or "default"
    cli = safe_cli or "default"
    return {"name": serve, "cli_active_profile": cli, "cli_active_profile_differs": cli != serve}
