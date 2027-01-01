"""Where a namespace lives: its id rules, its layout beside the base root, the active record and the typed refusals.

Plan: ``EterniaLauncher/docs/embedded_hermes/planned/ONE_HERMES_INSTALL_PROFILE_NAMESPACE_2026-10-19.md``
§2.1-2.2, §2.8, §4 H1/H1c, §6 Q9 (rows ``RT-NAMESPACE-ROOT``, ``-ID-CHARSET``, ``-PATH-BUDGET``,
``-EXTERNAL-ACCESS``). One code install per machine; N data namespaces inside it. A namespace is a
complete Hermes data root (profiles, agent-runtime, shared DBs, auth, pairing, serve lock) at
``<HERMES_NAMESPACES_DIR or <base parent>/hermes-namespaces>/<id>`` — a SIBLING of the base root,
never inside it — that borrows the base install read-only.

Stdlib only at import (``hermes_constants``' root authority is read inside :func:`base_root`): the CLI's
namespace pre-parse (``hermes_cli/fork_install/namespace_bootstrap.py``) reads these rules before the app's
modules import. The rules, each pinned by ``tests/hermes_cli/test_namespace_bootstrap.py``:

* An id is ``[a-z0-9][a-z0-9-]{0,47}`` (``acct-<16 hex>`` is the per-account form), never a
  Windows device name. A malformed id REFUSES (exit 2): there is no fallback to the base root.
* ``base`` is reserved: it names the base root explicitly (and beats the active record).
* Outside the launcher (``HERMES_LAUNCHER_SPAWNED`` != ``1``) the namespaces dir a schema-2
  ``<base>/namespace-active.json`` names is the one read.
* Path budget (Windows ``MAX_PATH``): a root longer than :data:`ROOT_BUDGET` refuses unless the
  OS has long paths enabled.

"base" names three different things (row ``RT-THREE-BASES``, manual
``docs/agent-runtime-harness/02-runtime-data-and-shapes.md`` § Names and addresses); code, logs and docs qualify which:

* ``base-root`` — the install's own data root (:data:`BASE_ID`, :func:`base_root`; ``namespace:base`` in an
  address). It holds an install — code, environments, ``namespace-active.json``. It is NOT a namespace.
* ``agent-profile:base`` — the ``profiles/base`` agent profile (:data:`BASE_PROFILE`, ``Layout.head_home``):
  the launcher's serve runs under it (``HERMES_HEAD_HOME``).
* ``persona-instance:base`` — the ``personainst_base`` persona instance, the only seeded agent.
"""

from __future__ import annotations

import functools
import json
import os
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from agent_runtime.vocabulary import real_path

__layer__ = "models"

ENV = "HERMES_NAMESPACE"
DIR_ENV = "HERMES_NAMESPACES_DIR"
LAUNCHER_ENV = "HERMES_LAUNCHER_SPAWNED"
#: How THIS process reached its namespace (``env`` | ``argv`` | ``active-file``) — exported for children.
SOURCE_ENV = "HERMES_NAMESPACE_SOURCE"
#: What KIND of namespace it is, which only the launcher knows (RT-NAMESPACE-ORIGIN, naming map ruling 2):
#: ``account`` (the signed-in account's) or ``launcher-profile`` (an ``ETERNIA_PROFILE`` sandbox / QA store).
ORIGIN_ENV = "HERMES_NAMESPACE_ORIGIN"
ORIGIN_ACCOUNT, ORIGIN_LAUNCHER_PROFILE = "account", "launcher-profile"
ORIGINS = (ORIGIN_ACCOUNT, ORIGIN_LAUNCHER_PROFILE)
DEPENDENCY_ENV = "HERMES_DEPENDENCY_ROOT"
#: The shared-auth home a bound process reads and writes its provider credentials at
#: (``agent_runtime.install_roots.profile_home.get_hermes_auth_home``).
AUTH_HOME_ENV = "HERMES_AUTH_HOME"
#: The Launcher's QA namespaces (``stagec-smoke``, ``stagec-*``) — the one prefix both the QA push fence
#: (``agent_runtime.install_roots.namespace.qa_namespace``) and the QA provider pool read.
QA_PREFIX = "stagec-"
#: ``base-root``: the reserved id naming the install's own data root — never a namespace.
BASE_ID = "base"
DIRNAME = "hermes-namespaces"
MANIFEST_NAME = "namespace.json"
ACTIVE_RECORD_NAME = "namespace-active.json"
SCHEMA = 1
#: ``namespace-active.json`` schemas read: 1 ``{schema, namespace}``; 2 adds ``namespaces_dir`` (the shared
#: folder the launcher hands both editions — RT-NAMESPACE-ACTIVE-RECORD-DIR).
ACTIVE_RECORD_SCHEMAS = (1, 2)
#: ``agent-profile:base``: the head profile every namespace's serve runs under (not the base-root).
BASE_PROFILE = "base"
STORE_DIRNAME = "agent-runtime"
#: Explicit paths a namespaced process may carry only when they lie inside the namespace.
PINNED_PATH_ENVS = ("HERMES_HOME", "HERMES_HEAD_HOME", "HERMES_AGENT_RUNTIME_ROOT")
#: ``setdefault`` in every namespaced process (the base key is added at resolution).
FENCE_DEFAULTS = {"HERMES_REGISTRY_WRITE_FENCE": "1", "HERMES_DISABLE_LAZY_INSTALLS": "1"}

_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
ACCOUNT_ID = re.compile(r"acct-[0-9a-f]{16}")
#: The opt-in Developer Edition sandbox of an account (launcher plan EDITION_SWITCH §2.1, row
#: RT-NAMESPACE-SANDBOX-KIND): ``acct-<16 hex>-dev``, seeded at most once from ``acct-<the same hex>``.
ACCOUNT_SANDBOX_ID = re.compile(r"(acct-[0-9a-f]{16})-dev")
KIND_ACCOUNT, KIND_ACCOUNT_SANDBOX, KIND_PROFILE = "account", "account-sandbox", "profile"

def namespace_kind(ns_id: str) -> str:
    """``account`` (``acct-<16 hex>``) | ``account-sandbox`` (``acct-<16 hex>-dev``) | ``profile``."""
    if ACCOUNT_ID.fullmatch(ns_id):
        return KIND_ACCOUNT
    return KIND_ACCOUNT_SANDBOX if ACCOUNT_SANDBOX_ID.fullmatch(ns_id) else KIND_PROFILE


def inferred_origin(ns_id: str) -> str:
    """The origin an id's FORM implies, for a manifest written before the launcher handed one in."""
    return ORIGIN_LAUNCHER_PROFILE if namespace_kind(ns_id) == KIND_PROFILE else ORIGIN_ACCOUNT


def namespace_origin(manifest: Mapping[str, object] | None, ns_id: str) -> str:
    """The namespace's recorded ``origin``; the id-form inference only when none is recorded."""
    recorded = manifest.get("origin") if isinstance(manifest, Mapping) else None
    return recorded if recorded in ORIGINS else inferred_origin(ns_id)


def sandbox_account(ns_id: str) -> str | None:
    """The account namespace a sandbox belongs to (its one sanctioned seed source), else ``None``."""
    match = ACCOUNT_SANDBOX_ID.fullmatch(ns_id)
    return match.group(1) if match else None
_WINDOWS_DEVICE = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]")

#: Windows ``MAX_PATH`` (260) less the terminating NUL.
MAX_PATH_CHARS = 259
#: Measured 2026-10-19: the longest path ``agent_runtime/install_roots/roots.py`` builds below a namespace root with
#: 32-character ids (``agent-runtime/realm_sync/<realm>/prefab_conflicts/<profile>/<prefab>.json``).
#: ``tests/agent_runtime/test_namespace_path_budget.py`` re-measures it from the module itself.
LONGEST_STORE_SUFFIX = 146
ROOT_BUDGET = MAX_PATH_CHARS - LONGEST_STORE_SUFFIX
#: The longest path of a folder in which Windows starts a program, with long paths switched on too (measured 2026-12-23
#: with python, cmd and git: 258 works, 259 ends in WinError 267).
PROGRAM_FOLDER_CHARS = 258
#: The longest root a person may choose or move to on Windows: a chat's own folder takes 56 characters below it
#: (``chat_turn.locations.chat_folder``) and leaves 62 for the folders an agent makes. Never asked at a start.
CHOSEN_ROOT_BUDGET = 140


class Reason(StrEnum):
    INVALID_ID = "namespace_invalid_id"
    ARGV_ENV_MISMATCH = "namespace_argv_env_mismatch"
    BASE_UNKNOWN = "namespace_base_unknown"
    CONTAINMENT = "namespace_containment"
    HOME_ESCAPE = "namespace_home_escape"
    ISOLATION = "namespace_isolation"
    ROOT_TOO_LONG = "namespace_root_too_long"
    EXTERNAL_DISABLED = "namespace_external_disabled"
    NOT_ACTIVE = "namespace_not_active"
    ACTIVE_RECORD_INVALID = "namespace_active_record_invalid"
    RESERVED = "namespace_reserved"
    NOT_FOUND = "namespace_not_found"
    BUSY = "namespace_busy"
    IN_USE_BY_THIS_PROCESS = "namespace_in_use_by_this_process"
    KEYS_UNREADABLE = "secure_store_unreadable"
    KEYS_UNAVAILABLE = "secure_store_unavailable"
    ALREADY_SEEDED = "namespace_already_seeded"
    NOT_FRESH = "namespace_not_fresh"
    SEED_SOURCE = "namespace_seed_source"
    MEMORIES_NOT_ACCOUNT = "namespace_memories_not_account"
    INSTANCE_NOT_REBASED = "namespace_instance_not_rebased"
    DEV_ONLY = "namespace_dev_only"
    INVALID_ORIGIN = "namespace_invalid_origin"
    EPOCH_NEWER = "namespace_epoch_newer"
    DESTINATION_UNUSABLE = "namespace_destination_unusable"
    MOVE_FAILED = "namespace_move_failed"


class NamespaceRefused(RuntimeError):
    """A typed refusal: the process does not start, the verb does not run."""

    def __init__(self, reason: Reason, detail: str) -> None:
        super().__init__(f"{reason.value}: {detail}")
        self.reason = reason
        self.detail = detail

    def payload(self) -> dict[str, object]:
        return {"ok": False, "error": "namespace_refused", "reason": self.reason.value, "detail": self.detail}


def validate_id(raw: object) -> str:
    """The id itself, or :class:`NamespaceRefused` — never a normalised or fallback value."""
    text = str(raw)
    if not _ID.fullmatch(text) or _WINDOWS_DEVICE.fullmatch(text):
        raise NamespaceRefused(
            Reason.INVALID_ID,
            f"{text!r} is not a namespace id: [a-z0-9][a-z0-9-]{{0,47}}, no separators, no '..', "
            "no Windows device name; nothing falls back to the base root",
        )
    return text


def namespace_stamp(env: Mapping[str, str] | None = None) -> str:
    """The id a record carries: ``""`` for the base root (unset or ``base``). Never raises; never the subject."""
    raw = str((os.environ if env is None else env).get(ENV) or "")
    return "" if raw in ("", BASE_ID) else raw


def _norm(path: Path | str) -> str:
    return os.path.normcase(real_path(path))


def same_path(a: Path | str, b: Path | str) -> bool:
    """``a`` and ``b`` name one place (symlinks and case folded the platform's way)."""
    return _norm(a) == _norm(b)


def is_inside(path: Path | str, root: Path | str) -> bool:
    """``path`` is ``root`` or below it (symlinks and case folded the platform's way)."""
    p, r = _norm(path), _norm(root)
    return p == r or p.startswith(r.rstrip("\\/") + os.sep)


def base_root(env: Mapping[str, str]) -> Path:
    """The install's base root: ``HERMES_DEPENDENCY_ROOT``, else ``HERMES_HOME``'s root, else the platform home."""
    lender = str(env.get(DEPENDENCY_ENV) or "").strip()
    if lender:
        path = Path(lender).expanduser()
        if not path.is_absolute():
            raise NamespaceRefused(Reason.BASE_UNKNOWN, f"{DEPENDENCY_ENV} must be absolute, got {lender!r}")
        return path
    # The one root authority (``_apply_profile_override`` imports it for ``active_profile`` too):
    # <root>/profiles/<p> -> <root>, a home under the platform home -> the platform home.
    from hermes_constants import get_default_hermes_root

    return Path(get_default_hermes_root(home=str(env.get("HERMES_HOME") or "").strip()))


def namespaces_dir(env: Mapping[str, str], base: Path) -> Path:
    """``HERMES_NAMESPACES_DIR``; else, outside the launcher, the active record's ``namespaces_dir``
    (schema 2); else ``<base parent>/hermes-namespaces``."""
    override = str(env.get(DIR_ENV) or "").strip()
    recorded = None if override or launcher_spawned(env) else _active_record_dir(base)
    folder = Path(override).expanduser() if override else (recorded or base.parent / DIRNAME)
    if not folder.is_absolute():
        raise NamespaceRefused(Reason.CONTAINMENT, f"{DIR_ENV} must be absolute, got {override!r}")
    if is_inside(folder, base) or is_inside(base, folder):
        raise NamespaceRefused(
            Reason.CONTAINMENT, f"the namespaces dir {folder} and the base root {base} may not contain each other")
    return folder


def long_paths_enabled() -> bool:
    """True off Windows; on Windows, ``LongPathsEnabled`` = 1 (a registry READ — the fence allows reads)."""
    return True if sys.platform != "win32" else _windows_long_paths()


@functools.cache
def _windows_long_paths() -> bool:
    """The registry value, read once per process."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
            return int(winreg.QueryValueEx(key, "LongPathsEnabled")[0]) == 1
    except (OSError, ValueError):
        return False


@dataclass(frozen=True, slots=True)
class Layout:
    """One namespace's paths. ``classify`` answers where any path lies relative to it."""

    id: str
    base_root: Path
    namespaces_dir: Path
    root: Path

    @property
    def store_root(self) -> Path:
        return self.root / STORE_DIRNAME

    @property
    def manifest_path(self) -> Path:
        return self.root / MANIFEST_NAME

    @property
    def head_home(self) -> Path:
        return self.home(BASE_PROFILE)

    @property
    def root_length(self) -> int:
        return len(str(self.root))

    def home(self, profile: str = BASE_PROFILE) -> Path:
        """*profile*'s home under this namespace root: upstream's ``HomeLayout.for_profile`` lays it out
        (imported here, so the module stays stdlib-only at import)."""
        from hermes_cli.home_layout import HomeLayout

        return HomeLayout.for_profile(profile, root=self.root).home

    def classify(self, path: Path | str) -> str:
        """``own`` | ``base`` | ``namespace:<id>`` | ``outside`` — only ``own`` is ever admitted."""
        if is_inside(path, self.root):
            return "own"
        if is_inside(path, self.namespaces_dir):
            rel = os.path.relpath(_norm(path), _norm(self.namespaces_dir))
            return f"namespace:{rel.split(os.sep)[0]}"
        if is_inside(path, self.base_root):
            return "base"
        return "outside"


def layout(ns_id: str, env: Mapping[str, str], *, long_paths: bool | None = None) -> Layout:
    """The layout of namespace *ns_id* (never ``base``), or a typed refusal."""
    ns_id = validate_id(ns_id)
    if ns_id == BASE_ID:
        raise NamespaceRefused(Reason.RESERVED, "'base' names the base root, not a namespace")
    base = base_root(env)
    folder = namespaces_dir(env, base)
    item = Layout(ns_id, base, folder, folder / ns_id)
    allowed = long_paths_enabled() if long_paths is None else long_paths
    if item.root_length > ROOT_BUDGET and not allowed:
        raise NamespaceRefused(
            Reason.ROOT_TOO_LONG,
            f"{item.root} is {item.root_length} characters; the budget is {ROOT_BUDGET} "
            f"({MAX_PATH_CHARS} less the {LONGEST_STORE_SUFFIX}-character longest store path) and this "
            "OS does not have long paths enabled",
        )
    return item


def read_active_record(base: Path) -> str | None:
    """The id ``<base>/namespace-active.json`` names, ``None`` when there is no record; malformed refuses."""
    record = _active_record(base)
    return None if record is None else record["namespace"]


def reachable_outside(requested: str, env: Mapping[str, str]) -> None:
    """Refuses unless *requested* is the namespace a process outside the launcher may be in now."""
    active = read_active_record(base_root(env))
    if active is None:
        raise NamespaceRefused(
            Reason.EXTERNAL_DISABLED,
            f"outside the launcher only the signed-in account's namespace is reachable, and only while "
            f"'Allow agent use outside the launcher' is on; there is no {ACTIVE_RECORD_NAME}")
    if active != requested:
        raise NamespaceRefused(
            Reason.NOT_ACTIVE, f"outside the launcher only the active namespace is reachable; asked for {requested!r}")


def _active_record_dir(base: Path) -> Path | None:
    """The schema-2 record's ``namespaces_dir``; ``None`` for no record or a schema-1 one."""
    record = _active_record(base)
    return None if record is None or record.get("namespaces_dir") is None else Path(record["namespaces_dir"])


def _active_record(base: Path) -> dict[str, str] | None:
    """``{namespace[, namespaces_dir]}`` from ``<base>/namespace-active.json``; malformed refuses."""
    path = base / ACTIVE_RECORD_NAME
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise NamespaceRefused(Reason.ACTIVE_RECORD_INVALID, f"{path}: {exc}") from exc
    try:
        record = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise NamespaceRefused(Reason.ACTIVE_RECORD_INVALID, f"{path}: not JSON") from exc
    schema = record.get("schema") if isinstance(record, dict) else None
    folder = record.get("namespaces_dir") if isinstance(record, dict) else None
    if (schema not in ACTIVE_RECORD_SCHEMAS or isinstance(schema, bool) or not isinstance(record.get("namespace"), str)
            or (schema == 2 and not (isinstance(folder, str) and Path(folder).is_absolute()))):
        raise NamespaceRefused(
            Reason.ACTIVE_RECORD_INVALID,
            f"{path}: want {{\"schema\": 1, \"namespace\": <id>}} or "
            f"{{\"schema\": 2, \"namespace\": <id>, \"namespaces_dir\": <absolute dir>}}")
    try:
        ns_id = validate_id(record["namespace"])
    except NamespaceRefused as exc:
        raise NamespaceRefused(Reason.ACTIVE_RECORD_INVALID, f"{path}: {exc.detail}") from exc
    if ns_id == BASE_ID:
        raise NamespaceRefused(Reason.ACTIVE_RECORD_INVALID, f"{path}: the active record cannot name 'base' (the base-root, not a namespace)")
    return {"namespace": ns_id, **({"namespaces_dir": folder} if schema == 2 else {})}


def launcher_spawned(env: Mapping[str, str]) -> bool:
    return str(env.get(LAUNCHER_ENV) or "") == "1"


def requested_origin(env: Mapping[str, str]) -> str | None:
    """``HERMES_NAMESPACE_ORIGIN`` as handed in, ``None`` when unset; any other word refuses."""
    raw = str(env.get(ORIGIN_ENV) or "").strip()
    if not raw:
        return None
    if raw not in ORIGINS:
        raise NamespaceRefused(Reason.INVALID_ORIGIN, f"{ORIGIN_ENV}={raw!r}; want one of {', '.join(ORIGINS)}")
    return raw
