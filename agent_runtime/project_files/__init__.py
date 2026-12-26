"""Project folders: hermes' direct reader of a project folder (path (b)).

The door of the fork feature ``project-files``, ordered just below ``workspaces``: upstream code, the serve's RPC
methods and every other fork feature import only the names in ``__all__``; the modules here import one another,
never this door.

Eternia plan ``docs/embedded_hermes/planned/PHONE_PROJECT_FOLDERS_FILE_TREE_2026-11-21.md``
§6, row ``MC-PHONE-FILES-BOTH-LOCAL-READERS-FOLLOW-ONE-RULE-SPEC``: Eternia and hermes
both read a device's project folders directly, held to ONE rule spec owned by Eternia's
``packages/eternia_file_tree_spec/``. hermes gets that spec as a generated mirror
(``tests/fixtures/file_tree_spec/``, written by ``scripts/vendor_launcher_catalog.py
--file-tree-spec``) and runs every golden case on this reader
(``tests/agent_runtime/test_project_files_spec_cases.py``).

Entry points: ``reader.tree``, ``reader.read``, ``reader.grep``, the git verbs
``changes.status`` and ``changes.diff`` (row
``MC-PHONE-FILES-GIT-STATUS-AND-DIFF-ON-A-PHONE-PROJECT-FOLDER``, over the realm-sync git
port, served to the device's own Eternia as ``runtime.files.*``) and
``rules.ProjectFileRefusal``; remote serving of an agent's roots as one tree is the agents feature's
``agent_tree`` (row ``MC-PHONE-FILES-AN-AGENTS-FILES-ARE-SERVED-BY-ITS-ENGINE-AS-ONE-TREE``), built on this
reader; and the phone's file tools bind here (``MC-PHONE-FILES-A-PHONE-AGENT-READS-AND-WRITES-ITS-PROJECT-FILES``).
``media_handles/`` stays the chat-media lane.

Modules, lowest layer first:

- ``rules``: The rule spec's values and refusal codes, pinned to the Eternia spec mirror's ``rules.json``.
- ``paths``: Parses a project folder's root-relative path grammar and says which paths are never listed.
- ``ignore``: Decides what a walk skips: ``.git``, the skip list and the root ``.gitignore`` subset.
- ``patterns``: The file-name glob and line-wildcard dialects, matched without regular expressions, and a search's
  deadline.
- ``replies``: The pure halves of the verbs: binary probe, strict text decode, pages and grep lines.
- ``native_match``: Runs ripgrep's regex matcher in process over file bytes, for a phone's regex search.
- ``fallback_match``: Runs a phone's regex search with the ``regex`` package under a timeout where ripgrep's matcher
  is not loaded.
- ``reader``: Reads a project folder under the spec: confines paths to the root and answers ``tree``, ``read`` and
  ``grep``.
- ``writer``: The one checked write into a project folder: ``write`` and ``patch`` under the spec, confinement and
  write guards.
- ``changes``: Answers git ``status`` and one file's ``diff`` on a project folder that is a git root.
- ``push_keys``: Names the files of a folder's next push that hold a password or a key, with their lines.

The surface is served lazily (PEP 562, ``lazy_door``): nothing loads until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "DEFAULT_DEPTH": "agent_runtime.project_files.rules",
    "Deadline": "agent_runtime.project_files.patterns",
    "LinePattern": "agent_runtime.project_files.patterns",
    "MAX_DEPTH": "agent_runtime.project_files.rules",
    "MAX_ENTRIES": "agent_runtime.project_files.rules",
    "MAX_MATCHES": "agent_runtime.project_files.rules",
    "NameGlob": "agent_runtime.project_files.patterns",
    "NativeMatchError": "agent_runtime.project_files.native_match",
    "ProjectFileRefusal": "agent_runtime.project_files.rules",
    "SearchCancelled": "agent_runtime.project_files.native_match",
    "WriteDenied": "agent_runtime.project_files.writer",
    "check_pattern": "agent_runtime.project_files.patterns",
    "checked_text": "agent_runtime.project_files.writer",
    "diff": "agent_runtime.project_files.changes",
    "fallback_match": "agent_runtime.project_files.fallback_match",
    "grep_lines": "agent_runtime.project_files.replies",
    "grep_matches": "agent_runtime.project_files.reader",
    "native_match": "agent_runtime.project_files.native_match",
    "page": "agent_runtime.project_files.replies",
    "parse_path": "agent_runtime.project_files.paths",
    "patch": "agent_runtime.project_files.writer",
    "read": "agent_runtime.project_files.reader",
    "search_header": "agent_runtime.project_files.reader",
    "status": "agent_runtime.project_files.changes",
    "tree_entries": "agent_runtime.project_files.reader",
    "write": "agent_runtime.project_files.writer",
    "keys_in_push": "agent_runtime.project_files.push_keys",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
