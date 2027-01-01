"""``runtime.agent.files.tree`` / ``.read`` / ``.grep`` — an agent's files, served by its engine as one tree.

Eternia row ``MC-PHONE-FILES-AN-AGENTS-FILES-ARE-SERVED-BY-ITS-ENGINE-AS-ONE-TREE``. Owner, 2026-11-21:
Eternia reads its own device's folders directly; another device's files are always read through
that device's Hermes. These are the verbs that Hermes answers: a phone driving a computer's engine
(the gateway's device lane) and a computer driving a phone's engine (the call between them) both call
them. The reader is ``agent_runtime/agent_views/agent_tree.py``: the agent's roots are enumerated
here and a caller names a file only by a path relative to one of them.

Params (every verb takes ``persona_instance_id``):

* ``tree`` — ``path`` (absent: the agent's roots as top-level folders), ``depth`` (1-6, default 2),
  ``glob`` (a file-name glob: every matching file beneath ``path``, files only), ``offset``;
* ``read`` — ``path`` (``<root>/<relative>``), ``offset`` (code points), and optional
  ``expected_revision`` (the SHA-256 revision from an earlier page); a changed file refuses ``file_changed``;
* ``grep`` — ``pattern`` (1-256 characters: literal, or with ``wildcard: true`` a ``*`` spans any run
  within a line), ``path`` (absent: every root), ``glob`` (only files whose name matches), ``offset``.

``glob`` and a wildcard ``pattern`` are the rule spec's ``patterns`` dialects, never a regular
expression: a remote caller's pattern is matched without backtracking (``project_files/patterns.py``),
holds at most 16 ``*``, and a ``tree`` with a glob or a ``grep`` that has not finished within
2,000 ms is refused ``search_timeout`` (row
``MC-FU-PROJECT-FOLDER-SEARCH-NARROWS-BY-FILE-NAME-AND-TAKES-A-PATTERN``).

Replies are the rule spec's shapes (``packages/eternia_file_tree_spec/`` in Eternia), each ``path``
prefixed by its root's name. A refusal carries the spec's code as ``data.reason``
(``invalid_path``, ``outside_root``, ``not_found``, ``ignored``, ``not_a_file``, ``too_large``,
``binary``, ``not_text``, ``bad_argument``, ``file_changed``, ``search_timeout``), ``instance_not_found`` (also for an
agent this account may not read) or ``membership_unavailable`` (whether it may could not be asked; try again).

The console tier admits the method. THE workspace access rule (``workspaces.AccessCheck``) checks the
authenticated account before a root is enumerated: every paired account reads a local workspace's roots, a realm
workspace's only its members; only this install's operator writes one no account owns (revision 24, the
context-file save's ``context_project_roots(..., write=True)``).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.rpc_methods.artifact_readers import artifact_reader
from agent_runtime.serve_methods import (
    ERR_INVALID_PARAMS,
    RpcContext,
    defer_or_inline,
    ok,
)
from agent_runtime.vocabulary import Refusal
from agent_runtime.serve_methods import method, publish_params

__layer__ = "lanes"

__all__ = [
    "AGENT_FILES_METHOD_PARAMS",
    "_runtime_agent_files_grep",
    "_runtime_agent_files_read",
    "_runtime_agent_files_tree",
]

TREE_METHOD = "runtime.agent.files.tree"
READ_METHOD = "runtime.agent.files.read"
GREP_METHOD = "runtime.agent.files.grep"
#: The honoured keys of each verb (the manifest's ``params``).
AGENT_FILES_METHOD_PARAMS: dict[str, tuple[str, ...]] = {
    TREE_METHOD: ("client_scope", "persona_instance_id", "path", "depth", "glob", "offset"),
    READ_METHOD: ("client_scope", "persona_instance_id", "path", "offset", "expected_revision"),
    GREP_METHOD: ("client_scope", "persona_instance_id", "pattern", "path", "glob", "wildcard", "offset"),
}
publish_params(AGENT_FILES_METHOD_PARAMS)

_ID_LIMIT = 256


class _Refused(Refusal):
    def __init__(self, code: int, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.code, self.reason, self.detail = code, reason, detail


def _instance_id_param(params: dict) -> str:
    value = params.get("persona_instance_id")
    if not isinstance(value, str) or not value.strip() or len(value) > _ID_LIMIT:
        raise _Refused(ERR_INVALID_PARAMS, "bad_argument", "persona_instance_id is required")
    return value.strip()


def _path(params: dict, *, required: bool = False) -> str | None:
    value = params.get("path")
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise _Refused(ERR_INVALID_PARAMS, "invalid_path", "path must be a tree path (<root>/<relative>)")
    return value


def _whole_number_param(params: dict, key: str, default: int) -> int:
    value = params.get(key, default)
    if value is None:
        return default
    if not isinstance(value, int) or isinstance(value, bool):
        raise _Refused(ERR_INVALID_PARAMS, "bad_argument", f"{key} must be a whole number")
    return value


def _glob(params: dict) -> str | None:
    value = params.get("glob")
    if value is not None and not isinstance(value, str):
        raise _Refused(ERR_INVALID_PARAMS, "bad_argument", "glob must be text")
    return value


def _file_rpc_answer(rid: Any, params: Any, verb) -> dict:
    return ok(rid, verb(params if isinstance(params, dict) else {}))


# The agent's files as one tree (MC-PHONE-FILES-AN-AGENTS-FILES-ARE-SERVED-BY-ITS-ENGINE-AS-ONE-TREE):
# reads only, the agent's enumerated roots only, 5 MiB a read; so are the read and grep below.
@method(TREE_METHOD, tier=TIER_CONSOLE)
def _runtime_agent_files_tree(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.agent_views import agent_tree
    from agent_runtime.project_files import DEFAULT_DEPTH

    reader = artifact_reader(params, context)

    def run(p: dict) -> dict:
        return agent_tree.tree(
            _instance_id_param(p), _path(p), depth=_whole_number_param(p, "depth", DEFAULT_DEPTH),
            glob=_glob(p), reader=reader, offset=_whole_number_param(p, "offset", 0),
        )

    return defer_or_inline(rid, TREE_METHOD, context, lambda: _file_rpc_answer(rid, params, run))


@method(READ_METHOD, tier=TIER_CONSOLE)
def _runtime_agent_files_read(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.agent_views import agent_tree

    reader = artifact_reader(params, context)

    def run(p: dict) -> dict:
        return agent_tree.read(
            _instance_id_param(p), _path(p, required=True), offset=_whole_number_param(p, "offset", 0),
            reader=reader, expected_revision=p.get("expected_revision"),
        )

    return defer_or_inline(rid, READ_METHOD, context, lambda: _file_rpc_answer(rid, params, run))


@method(GREP_METHOD, tier=TIER_CONSOLE)
def _runtime_agent_files_grep(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.agent_views import agent_tree

    reader = artifact_reader(params, context)

    def run(p: dict) -> dict:
        pattern = p.get("pattern")
        if not isinstance(pattern, str):
            raise _Refused(ERR_INVALID_PARAMS, "bad_argument", "pattern must be text")
        wildcard = p.get("wildcard", False)
        if wildcard is None:
            wildcard = False
        if not isinstance(wildcard, bool):
            raise _Refused(ERR_INVALID_PARAMS, "bad_argument", "wildcard must be true or false")
        return agent_tree.grep(_instance_id_param(p), pattern, _path(p), glob=_glob(p), wildcard=wildcard, reader=reader,
                               offset=_whole_number_param(p, "offset", 0))

    return defer_or_inline(rid, GREP_METHOD, context, lambda: _file_rpc_answer(rid, params, run))
