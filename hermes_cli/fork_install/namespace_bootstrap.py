"""Fork-owned: ``HERMES_NAMESPACE`` / ``--namespace`` -> this CLI process's namespace, resolved early.

Plan: ``EterniaLauncher/docs/embedded_hermes/planned/ONE_HERMES_INSTALL_PROFILE_NAMESPACE_2026-10-19.md``
§2.1-2.2, §2.8, §4 H1/H1c, §6 Q9. ``main.py`` runs :func:`apply_cli_namespace` before the app's modules
import (they cache ``HERMES_HOME`` at import). The id rules, the layout and the refusals are the install-roots
feature's (``agent_runtime/install_roots/namespace_layout.py``, stdlib only at import); this module is the CLI
pre-parse that applies them. Eternia's phone entry reads :class:`NamespaceRefused` from this module.

The rules, each pinned by ``tests/hermes_cli/test_namespace_bootstrap.py``:

* An explicit ``HERMES_HOME`` / ``HERMES_HEAD_HOME`` / ``HERMES_AGENT_RUNTIME_ROOT`` must lie
  inside the namespace or resolution refuses. The one exception is a ``HERMES_HOME`` that IS
  the base root (an installer-persisted home): it names the install, and is replaced.
* Outside the launcher (``HERMES_LAUNCHER_SPAWNED`` != ``1``) only the namespace named by
  ``<base>/namespace-active.json`` is reachable (owner ruling Q9, 2026-10-19): no record and a
  named namespace -> ``namespace_external_disabled``; another id -> ``namespace_not_active``;
  no namespace named and a record -> the record's namespace. With no namespace named and no
  record the process keeps the base root exactly as before; install verbs (``pm``, ``update``)
  never follow the record; ``hermes namespace …`` resolves its targets explicitly.
* Fences: ``HERMES_DEPENDENCY_ROOT=<base>``, ``HERMES_REGISTRY_WRITE_FENCE=1`` and
  ``HERMES_DISABLE_LAZY_INSTALLS=1`` are ``setdefault``ed, so a namespace never syncs its own venv
  nor writes the user's registry.

Unset ``HERMES_NAMESPACE`` in a launcher-spawned process touches nothing: no env write, no file read.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from agent_runtime.install_roots import (
    ACTIVE_RECORD_NAME,
    AUTH_HOME_ENV,
    BASE_ID,
    DEPENDENCY_ENV,
    DIR_ENV,
    ENV,
    FENCE_DEFAULTS,
    PINNED_PATH_ENVS,
    SOURCE_ENV,
    Layout,
    NamespaceRefused,
    Reason,
    base_root,
    ensure_manifest,
    launcher_spawned,
    layout,
    read_active_record,
    requested_origin,
    same_path,
    validate_id,
)

from .qa_provider_pool import qa_provider_pool_home

FLAG = "--namespace"
#: Verbs that act on the INSTALL, never on data: no active-record redirect.
INSTALL_VERBS = frozenset({"pm", "update"})
#: ``hermes namespace …`` resolves its targets explicitly, never through this process's namespace.
ADMIN_VERB = "namespace"


def strip_namespace_flag(argv: Sequence[str]) -> tuple[str | None, list[str]]:
    """``(value, argv without the flag)``; ``--namespace X`` / ``--namespace=X`` anywhere before ``--``."""
    out = [argv[0]] if argv else []
    value: str | None = None
    i = 1
    while i < len(argv):
        arg = argv[i]
        if arg == "--":
            out.extend(argv[i:])
            break
        found = None
        if arg == FLAG:
            if i + 1 >= len(argv):
                raise NamespaceRefused(Reason.INVALID_ID, f"{FLAG} needs an id")
            found, i = argv[i + 1], i + 2
        elif arg.startswith(FLAG + "="):
            found, i = arg.split("=", 1)[1], i + 1
        else:
            out.append(arg)
            i += 1
            continue
        if value is not None and found != value:
            raise NamespaceRefused(Reason.ARGV_ENV_MISMATCH, f"{FLAG} given twice: {value!r} and {found!r}")
        value = found
    return value, out


def first_verb(argv: Sequence[str]) -> str | None:
    """The first subcommand token (top-level value flags skipped, read off the real parser)."""
    try:
        from hermes_cli._parser import top_level_value_flag_sets

        required, optional = top_level_value_flag_sets()
    except Exception:  # a broken parser import must not decide a namespace
        required, optional = frozenset({"-p", "--profile"}), frozenset()
    i = 1
    while i < len(argv):
        arg = argv[i]
        if arg == "--":
            return None
        if not arg.startswith("-"):
            return arg
        takes = "=" not in arg and i + 1 < len(argv) and (
            arg in required or (arg in optional and not argv[i + 1].startswith("-")))
        i += 2 if takes else 1
    return None


@dataclass(frozen=True, slots=True)
class CliResolution:
    layout: Layout | None
    #: ``env`` | ``argv`` | ``active-file`` | ``none`` | ``admin``
    source: str
    argv: list[str]
    #: ``""`` for the base root.
    namespace: str


def resolve_cli(argv: Sequence[str], env: Mapping[str, str]) -> CliResolution:
    """Pure: what this CLI process's namespace is, or a typed refusal. Reads at most the active record."""
    flag, rest = strip_namespace_flag(argv)
    verb = first_verb(rest)
    if verb == ADMIN_VERB:
        return CliResolution(None, "admin", rest, "")
    env_value = str(env.get(ENV) or "")
    if flag is not None and env_value and flag != env_value:
        raise NamespaceRefused(Reason.ARGV_ENV_MISMATCH, f"{FLAG} {flag!r} but {ENV}={env_value!r}")
    requested, source = (flag, "argv") if flag is not None else (env_value or None, "env")
    if requested is not None:
        validate_id(requested)
    if requested == BASE_ID:
        return CliResolution(None, source, rest, "")
    external = not launcher_spawned(env)
    if requested is None:
        if not external or verb in INSTALL_VERBS:
            return CliResolution(None, "none", rest, "")
        requested, source = read_active_record(base_root(env)), "active-file"
        if requested is None:
            return CliResolution(None, "none", rest, "")
    elif external:
        active = read_active_record(base_root(env))
        if active is None:
            raise NamespaceRefused(
                Reason.EXTERNAL_DISABLED,
                f"outside the launcher only the signed-in account's namespace is reachable, and only while "
                f"'Allow agent use outside the launcher' is on; there is no {ACTIVE_RECORD_NAME}")
        if active != requested:
            raise NamespaceRefused(
                Reason.NOT_ACTIVE, f"outside the launcher only the active namespace is reachable; asked for {requested!r}")
    item = layout(requested, env)
    for key in PINNED_PATH_ENVS:
        value = str(env.get(key) or "").strip()
        if not value:
            continue
        path = Path(value).expanduser()
        if key == "HERMES_HOME" and same_path(path, item.base_root):
            continue  # names the install, not a home: replaced below
        where = item.classify(path)
        if where != "own":
            raise NamespaceRefused(
                Reason.HOME_ESCAPE, f"{key}={value} lies in {where}, not inside namespace {requested!r} ({item.root})")
    return CliResolution(item, source, rest, requested)


def env_updates(res: CliResolution, env: Mapping[str, str]) -> dict[str, str]:
    """The environment a resolved namespace gives this process and every child it spawns."""
    if res.layout is None:
        return {ENV: BASE_ID, SOURCE_ENV: res.source} if res.source in ("env", "argv") else {}
    item = res.layout
    out = {ENV: item.id, SOURCE_ENV: res.source}
    # The QA pool REPLACES any inherited shared-auth home: a QA lane's credentials are the pool's.
    # MUTATION: drop this assignment and test_qa_provider_pool's "a QA lane binds the pool's head home"
    # reddens.
    pool = qa_provider_pool_home(item, env)
    if pool is not None:
        out[AUTH_HOME_ENV] = str(pool)
    home = str(env.get("HERMES_HOME") or "").strip()
    if not home or same_path(Path(home).expanduser(), item.base_root):
        out["HERMES_HOME"] = str(item.home())
    if not str(env.get("HERMES_HEAD_HOME") or "").strip():
        out["HERMES_HEAD_HOME"] = str(item.head_home)
    if not str(env.get("HERMES_AGENT_RUNTIME_ROOT") or "").strip():
        out["HERMES_AGENT_RUNTIME_ROOT"] = str(item.store_root)
    # The dir a record named (RT-NAMESPACE-ACTIVE-RECORD-DIR) is exported, so every child agrees on it.
    for key, value in {DEPENDENCY_ENV: str(item.base_root), DIR_ENV: str(item.namespaces_dir), **FENCE_DEFAULTS}.items():
        if key not in env:
            out[key] = value
    return out


def apply_cli_namespace(argv: list[str] | None = None, environ: MutableMapping[str, str] | None = None) -> CliResolution:
    """``main._apply_profile_override``'s first act: resolve, strip the flag, export the env, fence.

    A refusal prints one JSON line on stderr and exits 2 — the process never starts on a guess.
    """
    target = os.environ if environ is None else environ
    args = sys.argv if argv is None else argv
    try:
        res = resolve_cli(args, target)
        if res.layout is not None:
            ensure_manifest(res.layout, requested_origin(target))
        updates = env_updates(res, target)
    except NamespaceRefused as exc:
        sys.stderr.write(json.dumps(exc.payload()) + "\n")
        sys.stderr.flush()
        raise SystemExit(2) from exc
    args[:] = res.argv
    target.update(updates)
    if res.layout is not None and environ is None:
        from hermes_cli import fork_install as _registry_write_fence

        _registry_write_fence.install_registry_write_fence_if_requested()
    return res
