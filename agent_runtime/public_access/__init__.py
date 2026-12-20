"""Public access (fork feature ``public-access``): what a turn started by someone other than you is held to.

Owner 2026-12-20: anything public facing is its own feature, kept apart from the signed-in user's security
(``agent_runtime.serve``'s authorization, where your console, your paired devices and your account's computers
are all you). A public turn is one a peer install's agents or a channel bot relaying a platform's people started.

The door of the fork feature ``public-access``: other code imports only the names in ``__all__``. Its modules:

- ``turn_flags``: ``remote_turn_approval``, the agent-management verbs and secret reads a public turn hands to
  upstream's approval guard (the eternia-harness plugin's ``pre_tool_call`` hook calls it through
  ``agent_runtime.plugin_doors.harness``).

The surface is served lazily (``lazy_door``) so the plugin's hook loads nothing until it runs.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "remote_turn_approval": "agent_runtime.public_access.turn_flags",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
