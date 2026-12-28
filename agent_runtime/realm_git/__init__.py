"""Runs the named git steps for a realm's clone, and a workspace's repository, on the git program or the phone's
pure-Python git (the fork feature ``realm-git``, in realm-kit's slot above it).

Modules, lowest first:

- ``realm_clone``: where a realm's synced clone is on this machine and its skills folder, as other features read it.
- ``line_join``: three versions of one text joined line by line, one side whole where both changed one place.
- ``merge_theirs``: a pure-Python three-way text merge where the remote side wins overlapping hunks, for the phone's
  git.
- ``path_diff``: one changed path's diff (``HEAD`` blob against the working file), shared by both git backends.
- ``review_pin``: the reviewed tips an operation pins and the fetch check both git backends make against them.
- ``git_program``: the git program under realm sync and the step words both backends share: the commit identity, the
  runner, clone, a failed step's refusal, the push argv and its rejection tells, the credential's config.
- ``git_port``: the named git steps realm sync asks for and their typed answers: the one contract both git backends
  meet.
- ``git_plumbing``: picks which git backend answers each call and holds the steps every verb shares on top of it:
  the merge of the remote, the clone's state, revert's reset and folder restore.
- ``guards``: install-local HMAC review stamps over realm state, so an operation refuses when what was reviewed
  changed.
- ``looked_files``: the files a person said hold no password or key, for one realm and as they were then, and the
  realm's own list of them.
- ``git_binary``: the git program's answers to the git port: runs each step's argv and parses git's text.
- ``git_redaction``: makes a git step's error text safe: scrubs config values, secrets and home paths.
- ``git_dulwich``: the pure-Python git's answers to the git port for a device with no git program, starting no
  process.
- ``git_dulwich_words``: the phone git's shared words: the ref prefixes, utf-8 bytes both ways, git's refusal for a
  failed step, the sync identity, a config read.
- ``git_dulwich_worktree``: the phone git's working-tree helpers: a hard reset, git's spelling of a status listing,
  and the path filter every step shares.
- ``git_dulwich_local``: the phone git's local steps: the repository, its remotes, branches and refs, the working
  tree, the index and the commit.
- ``git_dulwich_merge``: the phone git's merges and checkouts: a three-way merge favouring one side, and moving the
  working tree to a commit.
- ``git_dulwich_remote``: the phone git's network steps: the transport, brokered smart HTTP, fetch, clone, pull, merge
  from the remote and push.
- ``git_dulwich_history``: the phone git's history: git's default ``log`` walk over a subtree, lazily, and the newest
  version of one.
- ``git_remote_adopt``: the one door that gives an existing git repository its ``origin``.
- ``git_line_endings``: the user's line-ending config, carried into Hermes's config-isolated internal git.

The surface is served lazily (PEP 562, ``lazy_door``), so reading one name loads only its module.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

_LAZY_EXPORTS: dict[str, str] = {
    "AdoptRefused": "agent_runtime.realm_git.git_remote_adopt",
    "LookedFiles": "agent_runtime.realm_git.looked_files",
    "PushOutcome": "agent_runtime.realm_git.git_port",
    "SHOWN_FILES": "agent_runtime.realm_git.path_diff",
    "SyncGitBackend": "agent_runtime.realm_git.git_plumbing",
    "file_mark": "agent_runtime.realm_git.looked_files",
    "note_looked": "agent_runtime.realm_git.looked_files",
    "team_marks": "agent_runtime.realm_git.looked_files",
    "tell_the_team": "agent_runtime.realm_git.looked_files",
    "WEBSITE": "agent_runtime.realm_git.looked_files",
    "_credential_git_config": "agent_runtime.realm_git.git_program",
    "_git_state": "agent_runtime.realm_git.git_plumbing",
    "_has_remote": "agent_runtime.realm_git.git_plumbing",
    "_looks_like_remote": "agent_runtime.realm_git.git_program",
    "_merge_remote": "agent_runtime.realm_git.git_plumbing",
    "_push_was_rejected": "agent_runtime.realm_git.git_program",
    "_realm_subtree": "agent_runtime.realm_git.realm_clone",
    "_redact_text": "agent_runtime.realm_git.git_redaction",
    "_refresh_remote_tracking": "agent_runtime.realm_git.git_plumbing",
    "Favour": "agent_runtime.realm_git.line_join",
    "merge_lines": "agent_runtime.realm_git.line_join",
    "fetch_remote": "agent_runtime.realm_git.git_plumbing",
    "_reset_clone_to_team_copy": "agent_runtime.realm_git.git_plumbing",
    "_review_checkout": "agent_runtime.realm_git.realm_clone",
    "_sync_git_stdout": "agent_runtime.realm_git.git_program",
    "_sync_state": "agent_runtime.realm_git.git_plumbing",
    "adopt_remote": "agent_runtime.realm_git.git_remote_adopt",
    "compare": "agent_runtime.realm_git.guards",
    "digest": "agent_runtime.realm_git.guards",
    "git_line_endings": "agent_runtime.realm_git.git_line_endings",
    "git_plumbing": "agent_runtime.realm_git.git_plumbing",
    "git_port": "agent_runtime.realm_git.git_port",
    "guards": "agent_runtime.realm_git.guards",
    "history_budget": "agent_runtime.realm_git.git_port",
    "is_skill_folder_junk": "agent_runtime.realm_git.realm_clone",
    "pinned": "agent_runtime.realm_git.guards",
    "realm_has_clone": "agent_runtime.realm_git.realm_clone",
    "realm_skills_dir": "agent_runtime.realm_git.realm_clone",
    "changed_files": "agent_runtime.realm_git.path_diff",
    "readable_diff": "agent_runtime.realm_git.path_diff",
    "shown_diff": "agent_runtime.realm_git.path_diff",
    "working_bytes": "agent_runtime.realm_git.path_diff",
    "skill_folder_content": "agent_runtime.realm_git.realm_clone",
    "remaining_history_time": "agent_runtime.realm_git.git_port",
    "restore_folder_from_commit": "agent_runtime.realm_git.git_plumbing",
    "run_sync_git": "agent_runtime.realm_git.git_program",
    "scrub_config_values": "agent_runtime.realm_git.git_redaction",
    "seal": "agent_runtime.realm_git.guards",
    "state_path": "agent_runtime.realm_git.guards",
    "sync_git": "agent_runtime.realm_git.git_plumbing",
    "sync_git_backend": "agent_runtime.realm_git.git_plumbing",
    "sync_repo_path": "agent_runtime.realm_git.realm_clone",
    "tips": "agent_runtime.realm_git.guards",
    "tree_digest": "agent_runtime.realm_git.guards",
    "user_line_ending_overrides": "agent_runtime.realm_git.git_line_endings",
    "verify_fetch": "agent_runtime.realm_git.review_pin",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
