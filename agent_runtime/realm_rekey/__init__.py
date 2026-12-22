"""Re-keying a realm: gives a realm that turned local its own new keys, agents and commit.

The door of the fork feature ``realm-rekey``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``realm_rekey.py``: the one owned re-key of a realm that turned local.
- ``realm_rekey_agents.py``: the agents' half of a realm re-key.
- ``realm_rekey_git.py``: the git half of a realm re-key, worktrees found again and one new commit in the workspace's brain.
- ``realm_rekey_journal.py``: the realm re-key's journal, read side, and the adopt flow's owner binding.
- ``realm_rekey_outside.py``: the places a realm re-key reaches that are not JSON under the store root.
- ``realm_rekey_text.py``: how a re-key rewrites an old id in text, JSON values and free-text tokens.
- ``realm_rekey_triggers.py``: when an owed realm re-key runs, and what makes it wait.

The surface is served lazily (PEP 562, ``lazy_door``): the modules import other features' doors, so the door loads
nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "bind_rekey_owner": "agent_runtime.realm_rekey.realm_rekey_journal",
    "clear_rekey_owner": "agent_runtime.realm_rekey.realm_rekey_journal",
    "confirm_adoption": "agent_runtime.realm_rekey.realm_rekey_journal",
    "listen_for_idle_rekeys": "agent_runtime.realm_rekey.realm_rekey_triggers",
    "make_way_for_rejoin": "agent_runtime.realm_rekey.realm_rekey_triggers",
    "owe_rekey": "agent_runtime.realm_rekey.realm_rekey",
    "RekeyOwner": "agent_runtime.realm_rekey.realm_rekey_journal",
    "RekeyTrigger": "agent_runtime.realm_rekey.realm_rekey_triggers",
    "require_rekey_access": "agent_runtime.realm_rekey.realm_rekey_journal",
    "resolve_agent_rekeys": "agent_runtime.realm_rekey.realm_rekey_journal",
    "retry_owed_rekeys": "agent_runtime.realm_rekey.realm_rekey_triggers",
    "run_owed_rekeys": "agent_runtime.realm_rekey.realm_rekey_triggers",
    "set_serve_liveness": "agent_runtime.realm_rekey.realm_rekey_triggers",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
