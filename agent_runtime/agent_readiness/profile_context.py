from __future__ import annotations

from contextlib import contextmanager
import logging
import os
import re
from pathlib import Path
from typing import Iterator

from hermes_constants import (
    get_hermes_home,
    reset_hermes_home_override,
    set_hermes_home_override,
)
from agent_runtime.install_roots import roots
from agent_runtime.install_roots import run_runtime_root_scope
from agent_runtime.install_roots import (
    PersonaProfileBinding,
    profile_secret_fallback,
    active_profile_name,
    get_hermes_auth_home,
    get_hermes_head_home,
    record_hermes_head_home_if_unset,
    reset_hermes_auth_home_override,
    reset_hermes_head_home,
    set_hermes_auth_home_override,
)

__layer__ = "stores"

logger = logging.getLogger(__name__)

RUNTIME_ROOT_ENV = "HERMES_AGENT_RUNTIME_ROOT"


def _resolved_runtime_root() -> Path | None:
    """The configured runtime root, via the ONE canonical ladder. Never raises.

    ``paths.store_root()`` is ``resolution.resolve_runtime`` (env →
    ``agent_runtime.store_root`` in the root config → platform default) plus
    ``assert_probe_isolation``. It answers for EVERY persona, profile-bound or
    not — which is exactly why the runtime-root export does not need a profile
    binding and never should have been gated on one.

    ``None`` means the resolver genuinely refused (probe isolation, or an
    unimportable module).
    """

    try:
        from agent_runtime.install_roots import roots

        root = roots.store_root()
    except Exception:
        logger.debug("Runtime root unresolvable for persona profile context", exc_info=True)
        return None
    text = str(root or "").strip()
    return Path(text) if text else None

@contextmanager
def persona_profile_context(
    binding: PersonaProfileBinding,
    *,
    runtime_root: Path | None = None,
) -> Iterator[None]:
    """Bind this run's profile CONTEXT-LOCALLY. Audit Q1: the runtime root is UNCONDITIONAL.

    Writes no process-global environment. Everything it installs is a
    ContextVar: the home override (``set_hermes_home_override``), the head-home
    recording, the shared-auth home (``set_hermes_auth_home_override``), the
    run's runtime root (``run_runtime_root_scope``). They are
    per-task and per-thread, so two concurrent entries cannot lose each other's
    update and no OTHER thread's ``get_hermes_home()`` can observe this binding
    — which is why it needs no lock.

    The ``os.environ`` mirror (``HERMES_HOME`` / ``HOME`` / ``HERMES_AUTH_HOME``
    / ``HERMES_AGENT_RUNTIME_ROOT``, saved, mutated and restored, sound only
    while every run held ``WORKDIR_LOCK``) is gone: run-serialization S5
    (``7c3bb31a12b``) left it no production caller. A spawn takes its env from
    ``run_context``'s child-env builder, which reads these ContextVars; a
    ContextVar never crosses a spawn on its own. ``HOME`` is not redirected
    here — POSIX ``os.path.expanduser`` / ``Path.home()`` have no context-scoped
    hook (the profile runner owns that under its process-home lock); on native
    Windows it is unobservable, ``ntpath.expanduser`` reads ``USERPROFILE``.

    This block used to conflate two responsibilities and gate both on one field.
    Profile-home redirection (``HERMES_HOME`` / ``HOME`` / ``HERMES_AUTH_HOME``)
    genuinely requires a bound Hermes profile. Exporting the runtime root does
    NOT — ``paths.store_root()`` answers for every persona — yet the
    ``profile_home is None`` early-``yield`` skipped it too.

    That was path 1 of the ambient-environment split: a persona with no
    ``hermes_profile`` ran with ``HERMES_AGENT_RUNTIME_ROOT`` unset, which made
    the legacy terminal envelope INERT and let ``git push origin main`` execute
    ungated and unrecorded, while the same lane with a profile-bound persona
    hard-blocked it. Same lane, same role, opposite outcomes, decided by a
    config field most personas never set.

    Now: the runtime root is bound for every persona (``run_runtime_root_scope``),
    and the profile-home redirection stays gated on the binding.

    This must land WITH the Q2 scope binding, never before it: on its own it
    arms the legacy env-keyed envelope on every lane that previously ran with
    the variable unset. With Q2, those lanes bind a scope and are decided by
    policy, so the export changes no verdict — it only makes receipts land.
    """

    resolved_root = runtime_root if runtime_root is not None else _resolved_runtime_root()
    if binding.profile_home is None:
        with run_runtime_root_scope(resolved_root), profile_secret_fallback(None):
            yield
        return

    from agent_runtime.providers import provider_homes_held

    # Record the operator/head home BEFORE this override diverts ``get_hermes_home()``. Set-once
    # (nested relay hops keep the outermost) so a relay-target turn under a persona override still
    # persists its persona-chat SessionDB transcript where Mission Control reads it (2026-07-18).
    head_home_token = record_hermes_head_home_if_unset(get_hermes_head_home())
    token = set_hermes_home_override(binding.profile_home)
    # The shared-auth home this binding pins: the head's, so a persona keeps its
    # own profile home for memory/sessions/config while borrowing the head
    # credential pool. Resolved through ``get_hermes_auth_home()`` (ContextVar
    # first, env second) so a nested binding reads the outer one's answer.
    head_auth_home = get_hermes_auth_home() or (os.environ.get("HERMES_HOME") or "")
    auth_token = set_hermes_auth_home_override(head_auth_home or None)
    try:
        with (run_runtime_root_scope(resolved_root), profile_secret_fallback(binding.profile_home), provider_homes_held()):
            yield
    finally:
        reset_hermes_auth_home_override(auth_token)
        reset_hermes_home_override(token)
        reset_hermes_head_home(head_home_token)


def profile_home_for_token(token: str) -> Path | None:
    """Profile-aware pull destination (W-H4, plan §5.1).

    Before 2026-07-17 this mapping collapsed EVERY ``profiles/<name>/…``
    artifact into the active profile home (a degenerate ternary — both
    branches returned ``get_hermes_home()``), so a multi-profile realm pull
    last-write-wins'd every profile's config.yaml/MEMORY.md onto one home.
    Now: the active profile keeps the active home; any other published profile
    resolves to ITS OWN home via ``get_profile_dir`` (materialized by the pull
    write-loop's mkdir and reported as a typed ``profile_sync`` row). Untrusted
    remote component: refuse traversal/absolute/drive-letter shapes.
    """

    if token in ("", ".", "..") or ":" in token or token.startswith(("/", "\\")):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", token):
        return None
    if token == roots.safe_path_token(active_profile_name()):
        return get_hermes_home()
    try:
        from hermes_cli.profiles import get_profile_dir, normalize_profile_name

        return get_profile_dir(normalize_profile_name(token))
    except Exception:
        return None
