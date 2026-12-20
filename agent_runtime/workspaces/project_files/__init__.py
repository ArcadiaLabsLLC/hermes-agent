"""Project files — hermes' direct reader of a project folder (path (b)).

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
``rules.ProjectFileRefusal``; remote serving is
``agent_tree`` (row ``MC-PHONE-FILES-AN-AGENTS-FILES-ARE-SERVED-BY-ITS-ENGINE-AS-ONE-TREE``: an
agent's roots as one tree, over ``runtime.agent.files.*`` in ``rpc_methods/agent_files.py``); and the phone's
file tools bind here (``MC-PHONE-FILES-A-PHONE-AGENT-READS-AND-WRITES-ITS-PROJECT-FILES``).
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
- ``agent_tree``: Serves an agent's roots as one confined tree, with ``tree``, ``read`` and ``grep`` over it, for
  remote readers.
"""

__layer__ = "models"
