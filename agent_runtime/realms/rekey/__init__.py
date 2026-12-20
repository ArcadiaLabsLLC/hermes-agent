"""The rekey part of the realms feature: gives a realm that turned local its own new keys, agents and commit.

- ``realm_rekey.py``: the one owned re-key of a realm that turned local.
- ``realm_rekey_agents.py``: the agents' half of a realm re-key.
- ``realm_rekey_git.py``: the git half of a realm re-key, worktrees found again and one new commit in the workspace's brain.
- ``realm_rekey_journal.py``: the realm re-key's journal, read side.
- ``realm_rekey_outside.py``: the places a realm re-key reaches that are not JSON under the store root.
- ``realm_rekey_text.py``: how a re-key rewrites an old id in text, JSON values and free-text tokens.
- ``realm_rekey_triggers.py``: when an owed realm re-key runs, and what makes it wait.

Outside code imports ``agent_runtime.realms``, never this folder.
"""

__layer__ = "models"
