"""The two recorded chat heads below the explicit ones: the shared-root pointer and the config declaration.

Separate because both are files another process wrote and this one only reads
(the ``SHARED_ROOT_POINTER`` and ``CONFIG_DECLARED`` rungs of
:mod:`agent_runtime.chats.sessions.chat_session_scope`); the pointer's one writer,
``publish_chat_head_home``, sits with the ladder it resolves the head from.
"""

from __future__ import annotations

import json
from pathlib import Path

__layer__ = "stores"

__all__ = [
    "CHAT_HEAD_POINTER_FILENAME",
    "DECLARED_HEAD_HOME_KEY",
    "chat_head_pointer_path",
    "declared_chat_head_home",
    "home_in_this_root",
    "recorded_chat_head_home",
    "root_of_home",
]

#: Lives beside ``persona_instances/`` in the SHARED runtime store root, because
#: the pointer answers a question about that root: "which chat database do the
#: bindings in this store dereference against?"
CHAT_HEAD_POINTER_FILENAME = "chat_head_home.json"

#: The config key ``harness serve`` declares the operator head home under, in
#: the ``agent_runtime:`` block of the runtime config — beside ``store_root``,
#: which the machine root anchor writes into the same file. Named here because
#: this module OWNS the reading of it; ``root_anchor`` writes it.
DECLARED_HEAD_HOME_KEY = "head_home"


def recorded_chat_head_home() -> Path | None:
    """The head home recorded in the shared runtime store root, if usable.

    A pointer at a home that no longer exists is ignored rather than honored: a
    stale pointer must not strand every chat in a directory nothing writes.
    """

    path = chat_head_pointer_path()
    if path is None:
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    recorded = str(raw.get("head_home") or "").strip()
    if not recorded:
        return None
    candidate = home_in_this_root(Path(recorded).expanduser(), path.parent)
    try:
        if not candidate.is_dir():
            return None
    except OSError:  # pragma: no cover - defensive
        return None
    return candidate


def home_in_this_root(recorded: Path, store_root: Path) -> Path:
    """The home a file under *store_root* means by *recorded*. A copied or restored root still names the homes of the
    one it was made from, by their whole path: such a name means the same place in its own root, never the other's."""

    from hermes_constants import get_process_hermes_home

    root = root_of_home(recorded)
    beside = store_root.parent if store_root.name == "agent-runtime" else None
    own = [home for home in (beside, root_of_home(get_process_hermes_home())) if home is not None]
    # MUTATION: answer ``recorded`` for every root and test_a_copied_home_finds_and_moves_its_own_chats moves the original's.
    # By the exact path: two folders that differ in case alone are two homes on Linux.
    if any(root.resolve() == home.resolve() for home in own):
        return recorded
    return own[0] / recorded.relative_to(root)


def root_of_home(home: Path) -> Path:
    """The Hermes root *home* belongs to: itself, or the one whose ``profiles`` folder it lies in."""

    return home.parent.parent if home.parent.name == "profiles" else home


def declared_chat_head_home() -> Path | None:
    """The head home this machine's runtime config DECLARES, if usable.

    Written by ``harness serve`` at boot (``root_anchor.publish_store_root_anchor``)
    into the platform-default ``config.yaml`` — the one file a process with no
    hermes environment at all still opens. Read here from
    ``RuntimeResolution.config_path``, i.e. the very config
    :func:`agent_runtime.install_roots.runtime_resolution.resolve_runtime` consulted, so the
    declaration and the store root it sits beside always come from the same
    document; an operator may equally hand-declare a head in a pinned
    ``HERMES_HOME``'s config.

    A declaration naming a home that no longer exists is IGNORED, mirroring the
    pointer: a stale declaration must not strand every chat in a directory
    nothing writes.

    **Skipped entirely when ``HERMES_AGENT_RUNTIME_ROOT`` pins the store root**
    (``resolution.layer == "env"``). Two reasons, and the first alone decides
    it: a process that pins its own root can always reach the SHARED_ROOT_POINTER
    rung above this one, so the declaration would be redundant exactly where it
    is skipped. And an explicitly pinned root is a deliberate alternate
    resolution — tests, probes, persona isolation — which
    ``resolve_runtime`` itself refuses to let inherit ambient scope; a
    MACHINE-DEFAULT declaration is a fact about the default runtime, not about
    wherever the caller pointed itself.

    Never raises: an unreadable or unparseable config yields ``None``, the same
    as no declaration, because this rung's job is to answer or step aside.
    """

    try:
        from agent_runtime.vocabulary import cached_yaml_file
        from agent_runtime.install_roots import resolve_runtime

        item = resolve_runtime()
        if item.layer == "env":
            return None
        raw = cached_yaml_file(Path(item.config_path), default=None)
    except Exception:  # pragma: no cover - defensive
        return None
    if not isinstance(raw, dict):
        return None
    block = raw.get("agent_runtime")
    if not isinstance(block, dict):
        return None
    recorded = str(block.get(DECLARED_HEAD_HOME_KEY) or "").strip()
    if not recorded:
        return None
    candidate = Path(recorded).expanduser()
    try:
        if not candidate.is_dir():
            return None
    except OSError:  # pragma: no cover - defensive
        return None
    return candidate


def chat_head_pointer_path() -> Path | None:
    """Where the shared runtime root keeps the pointer; ``None`` when the store root does not resolve."""

    try:
        from agent_runtime.install_roots import roots

        return roots.store_root() / CHAT_HEAD_POINTER_FILENAME
    except Exception:
        return None
