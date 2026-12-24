"""Fork-owned Hermes home authorities: head home, shared auth home, shared roots.

Kept out of the upstream file ``hermes_constants.py``
(inventory: ``docs/agent-runtime-harness/archive/seam-s4-s5-s6-inventory-2026-09-23.md``
§2.1, bucket "ours"). Upstream has no equivalent of any name here: the head
home is the Mission Control operator home across persona relay hops, the auth
home is the harness's one shared operator auth, and the shared skills /
characters roots are the realm's install-wide libraries.

Stdlib + ``hermes_constants`` only, so it stays importable from anywhere
``hermes_constants`` is. Upstream helpers are read through the module
(``_hc.get_hermes_home()``) at call time, so a test that patches them on
``hermes_constants`` still reaches these functions.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

import hermes_constants as _hc

__layer__ = "models"


# The ENV_HEAD_HOME rung: this module is its one reader
# (tests/agent_runtime/test_hermes_home_env_gate.py); ``chat_session_scope``'s
# resolution ladder takes the value from here.
def configured_head_home() -> str:
    """The ``ENV_HEAD_HOME`` rung, raw: the operator-supplied ``HERMES_HEAD_HOME``
    stripped, or ``""`` when the Launcher named none.

    The ONE reader of that variable. ``agent_runtime.install_roots.profile_home``'s head
    resolvers take the value from here rather than asking the environment
    themselves, so the ladder and the primitive under it cannot disagree about
    what the environment said.
    """

    return os.environ.get("HERMES_HEAD_HOME", "").strip()


def configured_hermes_home() -> str:
    """The ``HERMES_HOME`` rung, raw: the process environment's home stripped, or ``""`` when
    none was named (the platform default answers). Read at call time.

    For a caller that reports WHICH rung named a home (``root_observability``'s
    ``CharactersHomeSource``); a caller that wants the home itself asks
    ``hermes_constants.get_hermes_home``. This module is the variable's one fork reader
    (``tests/agent_runtime/test_hermes_home_env_gate.py``).
    """

    return os.environ.get("HERMES_HOME", "").strip()


_UNSET = object()

CANONICAL_SHARED_SKILL_IDS = frozenset(
    {
        "harness-dev-delivery",
        "harness-qa-verdict",
        "harness-runtime-model",
        "harness-charsheet-authoring",
    }
)

_HERMES_HEAD_HOME: ContextVar[str | object] = ContextVar(
    "_HERMES_HEAD_HOME", default=_UNSET
)

_HERMES_AUTH_HOME_OVERRIDE: ContextVar[str | object] = ContextVar(
    "_HERMES_AUTH_HOME_OVERRIDE", default=_UNSET
)


def set_hermes_auth_home_override(path: str | Path | None) -> Token:
    """Set a context-local shared-auth home override and return its reset token."""
    value: str | object = _UNSET if path is None else str(path)
    return _HERMES_AUTH_HOME_OVERRIDE.set(value)


def reset_hermes_auth_home_override(token: Token) -> None:
    """Restore the previous context-local shared-auth home override."""
    _HERMES_AUTH_HOME_OVERRIDE.reset(token)


def get_hermes_auth_home_override() -> str:
    """The context-local shared-auth home a binding set, or ``""`` — never the env var.

    The spawn seam (``run_context.apply_run_context_child_env``) writes only what a run
    bound; a child of an unbound context keeps the auth home its base env carried.
    """
    override = _HERMES_AUTH_HOME_OVERRIDE.get()
    if override is not _UNSET and override:
        return str(override).strip()
    return ""


def get_hermes_auth_home() -> str:
    """The explicit shared-auth home: context-local override first, env second.

    Returns ``""`` when neither authority answers, which is the caller's signal
    to fall back to the historical global root. This is the ONE reader of the
    ``HERMES_AUTH_HOME`` authority that every in-process consumer should use;
    reading the env var raw sees only half of it.
    """
    override = _HERMES_AUTH_HOME_OVERRIDE.get()
    if override is not _UNSET and override:
        return str(override).strip()
    return os.environ.get("HERMES_AUTH_HOME", "").strip()


def sign_ins_of_the_serve() -> str:
    """The home this Eternia serve saves provider sign-ins and keys in, for the chat owner it starts, which serves the
    whole root and is not that home. ``""`` for a serve on the root itself and for a Hermes Eternia did not start."""
    from agent_runtime.install_roots.namespace_layout import launcher_spawned

    home = _hc.get_process_hermes_home()
    # MUTATION: answer for a Hermes nobody's Eternia started and test_chat_owner_sign_ins' plain Hermes is told one.
    if not launcher_spawned(os.environ) or home.resolve() == _hc.get_default_hermes_root(home=home).resolve():
        return ""
    return str(home)


def install_homes(root: Path) -> tuple[Path, ...]:
    """The homes whose sign-ins, keys, endpoints and default model count for every agent of ``root``, the first that has
    one wins: where Eternia's Connections saves, then ``root``, as upstream looks there for any named profile. A bound
    home that is no profile of this very root (a QA pool, another account's folder) is asked alone."""
    saved = get_hermes_auth_home() or sign_ins_of_the_serve()
    if not saved:
        return (root,)
    home = Path(saved).expanduser().resolve()
    # MUTATION: add ``root`` always and test_chat_owner_sign_ins' foreign home is given the account folder's.
    return (home, root) if home.parent == root.resolve() / "profiles" else (home,)


@contextmanager
def owner_told_of_sign_ins() -> Iterator[None]:
    """Around the start of a chat owner: ``terminal_backends.local.gateway_child_env`` hands it the bound auth home."""
    told = get_hermes_auth_home() or sign_ins_of_the_serve()
    token = set_hermes_auth_home_override(told) if told else None
    try:
        yield
    finally:
        if token is not None:
            reset_hermes_auth_home_override(token)


def record_hermes_head_home_if_unset(path: str | Path | None) -> Token | None:
    """Record the OUTERMOST (operator/head) Hermes home for this context, once.

    Returns a reset token when THIS call recorded the head (the caller owns the
    reset), or ``None`` when an enclosing scope already recorded it — a nested
    relay hop must NOT overwrite the outermost home. ``None``/empty is ignored.
    """
    if path is None or not str(path):
        return None
    current = _HERMES_HEAD_HOME.get()
    if current is not _UNSET and current:
        return None
    return _HERMES_HEAD_HOME.set(str(path))


def reset_hermes_head_home(token: Token | None) -> None:
    """Restore the previous head-home recording (no-op when token is ``None``)."""
    if token is not None:
        _HERMES_HEAD_HOME.reset(token)


def get_hermes_head_home() -> Path:
    """Return the operator/head Hermes home — the home the Mission Control
    projection reads — IGNORING any active persona profile-home override.

    The launcher may provide ``HERMES_HEAD_HOME`` to keep the Mission Control
    transcript store stable while ``HERMES_HOME`` selects a different runtime
    profile. A context-local relay head still wins so nested persona execution
    cannot escape the operator that started it. With neither authority present,
    behavior falls back to the ordinary resolved home.
    """
    head = _HERMES_HEAD_HOME.get()
    if head is not _UNSET and head:
        return Path(head)
    configured = configured_head_home()
    if configured:
        return Path(configured).expanduser()
    return _hc.get_hermes_home()


def hermes_head_home_is_authoritative() -> bool:
    """True when :func:`get_hermes_head_home` answers from an explicit head
    authority — the context-recorded outermost home (relay nesting) or the
    operator-supplied ``HERMES_HEAD_HOME`` environment value.

    False means the head has degenerated to the ambient :func:`get_hermes_home`
    resolution, so under an active profile-home override the "head" IS the
    override and the real operator home is unknown. Operator-visible stores
    must fail closed in that state instead of writing a transcript into a
    profile-local DB the Mission Control projection never reads. When the head
    is authoritative, it may legitimately EQUAL the active override (a persona
    bound to the operator's own head profile, e.g. the seeded base agent) —
    that is the same database, not a divergence.
    """
    head = _HERMES_HEAD_HOME.get()
    if head is not _UNSET and head:
        return True
    return bool(configured_head_home())


def get_hermes_background_work_home() -> Path:
    """The home the OPERATOR-VISIBLE background-work stores live under.

    ``processes.json`` (the terminal checkpoint) and ``state.db``'s
    ``async_delegations`` table are written by one process and READ by another:
    an agent spawns a build inside a serve-hosted persona turn, and the
    operator's Activity HUD reads it from a snapshot built on a different lane.
    Writer and reader therefore have to agree on the directory, and until this
    function existed they did not — the writers resolved ambient
    ``get_hermes_home()`` while the projection resolved the head-home scope. On
    the launcher's own layout (``HERMES_HOME=profiles/<profile>`` with
    ``HERMES_HEAD_HOME=profiles/base``) those are DIFFERENT directories, so the
    writers wrote to the profile home while the reader watched base and reported
    "nothing running" through an entire build.

    The precedence is deliberately the one :func:`get_hermes_head_home` already
    implements, and this function is a NAME for that decision rather than a
    second resolver:

    * An explicit head — the ``HERMES_HEAD_HOME`` env value, or the outermost
      home recorded in the contextvar by ``persona_profile_context`` — wins.
      That is what makes a turn running under a profile-home override still
      register its background work where the operator can see it.
    * With neither present the answer is the ambient home, byte-identical to
      the historical behaviour. The gateway, the TUI and plain CLI runs set
      neither, so nothing on those lanes moves.
    """

    return get_hermes_head_home()


def process_checkpoint_path() -> Path:
    """The terminal process registry's crash-recovery checkpoint (``processes.json``) under the
    background-work home, resolved at call time (moved up from ``agent_runtime/vocabulary/process_notifications.py``)."""
    return get_hermes_background_work_home() / "processes.json"


def get_shared_skills_dir(default: Path | None = None) -> Path:
    """Return the canonical shared skills root every persona references.

    This is the single physical skills directory that all persona-profiles
    read/write and that realm sync publishes. It lives under the Hermes
    *root* (beside ``profiles/``), not inside any one profile — so it is
    shared across every persona AND addressed relative to the root, which
    makes it portable across machines/OSes (no hard-coded ``~/.claude`` or
    per-machine home path).

    The default resolves the same way for every profile: because
    ``get_default_hermes_root()`` maps ``<root>/profiles/<name>`` back to
    ``<root>``, ``alice``, ``neko``, ``base``, … all compute the *same*
    ``<root>/shared/skills`` from their own ``HERMES_HOME`` with no env
    injection or per-profile config. Cross-machine, each host resolves its
    own root and realm sync git-carries the contents between them.

    Resolution order:
        1. ``HERMES_SHARED_SKILLS`` env var (explicit override / MC-injected)
        2. Caller-supplied ``default``
        3. ``<hermes_root>/shared/skills``  (default — the canon path)
    """
    override = os.getenv("HERMES_SHARED_SKILLS", "").strip()
    if override:
        return Path(override).expanduser()
    if default is not None:
        return default
    return _hc.get_default_hermes_root() / "shared" / "skills"


def get_shared_characters_dir(default: Path | None = None) -> Path:
    """Return the ONE install-wide character library every persona authors into.

    The sibling of :func:`get_shared_skills_dir`, and it exists for the same
    reason: the library lives under the Hermes *root* (beside ``profiles/``),
    not inside any one profile, so ``alice``, ``base``, ``neko``, … all compute
    the SAME directory from their own home with no env injection and no
    per-profile config. That convergence is the whole point — a character draft
    is addressed install-wide by its id, and a turn that resolved a home nobody
    selected still reads and writes the library the operator meant.

    **Why this does NOT reuse** :func:`get_default_hermes_root` **, despite
    computing the same mapping.** That function reads bare
    ``os.environ["HERMES_HOME"]`` and never consults the context-local override
    (:func:`get_hermes_home_override`). A resolver built on it answers the
    PROCESS home while an in-process persona binding is scoped to another one —
    which is precisely the cross-persona bleed the serve lane retired, re-imported
    one directory later. So the derivation rides :func:`get_hermes_home` (the
    override → env → platform-default ladder) and maps the profile shell off it
    here.

    Resolution order:
        1. ``HERMES_SHARED_CHARACTERS`` env var (explicit operator/test
           override). A bare env read is sound for THIS authority and not for
           the derivation below it: an install-wide library named explicitly is
           named for the whole install, so there is no persona-scoped answer a
           ContextVar could carry.
        2. Caller-supplied ``default``
        3. ``<hermes_root>/shared/characters`` — where ``<hermes_root>`` is the
           resolved home's grandparent when the home is ``<root>/profiles/<name>``,
           and the home itself otherwise (a bare or Docker-style home IS the root).
    """
    override = os.getenv("HERMES_SHARED_CHARACTERS", "").strip()
    if override:
        return Path(override).expanduser()
    if default is not None:
        return default
    home = _hc.get_hermes_home()
    root = home.parent.parent if home.parent.name == "profiles" else home
    return root / "shared" / "characters"


@dataclass
class ProfileTemplateInfo:
    """Lightweight profile summary for read-only library surfaces."""

    name: str
    path: Path
    model: Optional[str] = None
    provider: Optional[str] = None
    description: str = ""


def available_profile_template_summaries() -> list[ProfileTemplateInfo]:
    """Return live, servable profile metadata without parsing runtime config.

    Mission Control's available-persona roster uses only the profile name,
    path, and description. Reading every large ``config.yaml`` merely to
    discard model/provider adds substantial latency to a cold snapshot. The
    roster of names alone is upstream's :func:`list_profile_names`.
    """

    from hermes_cli.profiles import list_profile_names, read_profile_meta
    from hermes_constants import PROFILE_ID_RE

    profiles: list[ProfileTemplateInfo] = []
    try:
        # A raw directory walk admits tombstones, ghost shells and crashed
        # empty-.env profiles as placeable Launcher personas.
        root = _hc.get_default_hermes_root() / "profiles"
        entries = [root / name for name in list_profile_names() if name != "default"]
    except Exception:
        return []

    for entry in entries:
        try:
            if not _hc.named_profile_has_servable_identity(entry):
                continue
            name = entry.name
            if name == "default" or not PROFILE_ID_RE.match(name):
                continue
            meta = read_profile_meta(entry)
            profiles.append(
                ProfileTemplateInfo(
                    name=name,
                    path=entry,
                    description=meta.get("description", ""),
                )
            )
        except Exception:
            continue

    return profiles


@dataclass(slots=True)
class PersonaProfileBinding:
    persona_id: str
    hermes_profile: str | None
    profile_home: Path | None
    readiness: str = "ready"
    summary: str = "ready"
    metadata: dict[str, Any] = field(default_factory=dict)


@contextmanager
def process_home_scope(home: Path | str | None, *, head_home: Path | str | None = None) -> Iterator[None]:
    """Bind *home* as THIS task's Hermes home, context-locally. The other half.

    Everything above is written from the producing side — a lane that needs a
    persona's home and takes it. This is the CONSUMING side: a lane that has a
    home of its own and must not lose it to somebody else's mirror.

    **The defect it retires** (measured 2026-08-27, operator's screen). The
    launcher's serve child was booted onto ``profiles\\alice`` and ran its boot
    actor prewarm (``persona_chat_actor_prewarm``) over every placed persona at
    20:56:06-20:56:14: four instances bound to the profile ``launcher-qa``, the
    first bind held for 11.25 s. Each of those binds then ran
    :func:`persona_profile_context` with its ``os.environ`` mirror on (the
    mirror is gone since run-serialization S5; this scope still guards any
    ambient ``HERMES_HOME`` a lane did not bind). A concurrent ``harness characters status --draft
    ...`` on the serve's argv lane, on a pool worker with no binding of its own,
    fell through ``get_hermes_home()``'s ladder to the mirrored
    ``os.environ["HERMES_HOME"]`` and resolved
    ``...\\profiles\\launcher-qa\\characters\\.drafts``. It then reported a
    base-authored draft as nonexistent. Nothing was wrong with the draft; the
    request was asked to read the wrong disk.

    **Why a ContextVar is the right instrument and env is not.** The override
    installed here is per-task and per-thread, so it out-ranks the env var for
    this lane and is invisible to every other one. That asymmetry is the fix:
    the lane that reads in-process stops being a passenger on a global channel. Writing a second env
    var would only add another global to lose the same race.

    **The home must be CAPTURED, not re-read.** The caller hands over a home it
    resolved at a boot instant that provably precedes any persona scope in the
    process — for ``harness serve`` that is the same instant
    ``core_cache.capture_fingerprint_home`` is taken at, and for the same reason
    (that module's HC-1 note argues it at length: resolving lazily pins whatever
    scope happened to be live at first use). Re-reading ``os.environ`` at
    request entry would simply inherit a flip that was already live, which is
    half the field cases.

    **What it does NOT cover, named rather than discovered later.** Only
    ``HERMES_HOME``. ``HOME`` has no context-scoped hook at all (POSIX
    ``expanduser``; unobservable on native Windows, where ``ntpath`` consults
    ``USERPROFILE``), and ``HERMES_AUTH_HOME``'s mirror is written with the HEAD
    auth home rather than the persona's, so it is not a cross-persona bleed to
    begin with. A subprocess spawned from inside this scope still inherits the
    ambient ``os.environ`` — a ContextVar never crosses a spawn — so a lane that
    spawns and must not be redirected needs more than this.

    ``None`` binds nothing and yields. A plain CLI process never captured a boot
    home and must behave exactly as it does today; pinning an empty override
    would out-rank a legitimate persona binding, which is a worse fault than the
    one being fixed.

    ``head_home`` is the serve's head FALLBACK (``ServeSession.serve_head_home``): recorded as
    this task's head, set-once, when the serve booted with nothing naming one -- no
    ``HERMES_HEAD_HOME``, no shared pointer, no config declaration. Without it every persona
    turn of such a serve failed ``chat_session_db_unavailable``: this override is active and
    the head had degenerated to it (``default_persona_session_db`` fails closed on exactly
    that). It is a context-local record, never a machine-wide declaration.
    """

    if home is None or not str(home):
        yield
        return
    head_token = record_hermes_head_home_if_unset(head_home) if head_home else None
    token = _hc.set_hermes_home_override(str(home))
    try:
        yield
    finally:
        _hc.reset_hermes_home_override(token)
        reset_hermes_head_home(head_token)
