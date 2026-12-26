"""``runtime.files.status`` / ``.diff`` / ``.keys``: git status, one file's diff, and the files of a folder's next push
that hold a password or a key, on this device's folder.

Row ``MC-PHONE-FILES-GIT-STATUS-AND-DIFF-ON-A-PHONE-PROJECT-FOLDER`` (Eternia plan
``docs/embedded_hermes/planned/PHONE_PROJECT_FOLDERS_FILE_TREE_2026-11-21.md`` §5): Eternia on a
phone has no git program, so it asks its local hermes in-process for a project folder's changed
files and one file's diff, and keeps reading the files themselves directly (path (a)). hermes
answers through ``agent_runtime.project_files.changes``: dulwich on a phone, the git program on a
desktop, whichever ``realm_git.git_plumbing.sync_git`` picks.

The folder is named by its absolute ``root`` on THIS device, so all are on
``LOCAL_CONSOLE_METHODS``: only the device's own Eternia (the machine owner, who already reads the
folder directly) may name a path. A paired or remote caller never names this device's disk; serving
a device's roots to another device is ``MC-PHONE-FILES-AN-AGENTS-FILES-ARE-SERVED-BY-ITS-ENGINE-AS-ONE-TREE``.
Nothing here writes. Every refusal is ``data.reason``, a rule-spec refusal code
(``not_a_git_root``, ``invalid_path``, ``outside_root``, ``ignored``, ``not_found``,
``not_a_file``, ``bad_argument``).
"""

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve_methods import ok
from agent_runtime.serve_methods import method

__layer__ = "lanes"


def _offset(params: dict) -> int:
    from agent_runtime.project_files import ProjectFileRefusal

    offset = params.get("offset", 0)
    if not isinstance(offset, int) or isinstance(offset, bool):
        raise ProjectFileRefusal("bad_argument", f"offset must be a whole number, not {offset!r}")
    return offset


def _string(params: dict, name: str) -> str:
    from agent_runtime.project_files import ProjectFileRefusal

    value = params.get(name)
    if not isinstance(value, str):
        raise ProjectFileRefusal("invalid_path", f"{name} must be a path string")
    return value


def _answered(handler):
    def run(rid, params, context=None):
        return ok(rid, handler(params or {}))
    return run


@method("runtime.files.status", tier=TIER_CONSOLE)
@_answered
def _files_status(params):
    """``root`` (absolute) -> ``{path: "", entries: [{path, state}], total, offset, next?}``."""

    from agent_runtime.project_files import status

    return status(_string(params, "root"), offset=_offset(params))


@method("runtime.files.diff", tier=TIER_CONSOLE)
@_answered
def _files_diff(params):
    """``root``, ``path`` -> ``{path, change, body}`` plus, for a text body, ``chars, offset, content, next?``."""

    from agent_runtime.project_files import diff

    return diff(_string(params, "root"), _string(params, "path"), offset=_offset(params))


@method("runtime.files.keys", tier=TIER_CONSOLE)
def _files_keys(rid, params, context=None):
    """``root`` -> ``{files: [{path, line, now}], complete}``: asked before a push sends the folder's commits. It may read
    for a minute, so it never holds the connection."""

    from agent_runtime.project_files import keys_in_push
    from agent_runtime.serve_methods import defer_or_inline

    root = _string(params or {}, "root")
    return defer_or_inline(rid, "runtime.files.keys", context, lambda: ok(rid, keys_in_push(root)))
