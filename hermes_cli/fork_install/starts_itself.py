"""The built-in edition starts itself, never the ``hermes`` a person has installed beside it.

Upstream looks for a ``hermes`` on PATH where it starts Hermes again and where it hands a message to a bot on another
computer. Eternia's built-in edition has no such file, so it would start another install, with the person's own home, or
none. :data:`HELD` is put in place as each module is imported, by ``shipped_plugins``, and the edition is asked at each
call. A developer's install looks as upstream's does. An agent's terminal: ``tool_guards.terminal_pinned_hermes``.
"""

from __future__ import annotations


def _own_argv() -> list[str] | None:
    from agent_runtime.install_roots import own_hermes_argv  # at the call: this loads before the app's modules

    return own_hermes_argv()


def _delivered_by_this_install(start):
    def started(argv, *args, **kwargs):
        # MUTATION: hand upstream's argv on and test_a_message_to_another_computer starts the other one.
        own = _own_argv()
        return start([*own, *argv[1:]] if own else argv, *args, **kwargs)

    return started


def _not_from_path(resolve):
    def resolved():
        # None: its callers then run this interpreter's own module.
        # MUTATION: ask upstream's lookup and test_hermes_started_again starts the other one.
        return None if _own_argv() else resolve()

    return resolved


#: Module, function, and what holds it.
HELD = (
    ("bots.dm_delivery", "_start_delivery", _delivered_by_this_install),
    ("hermes_cli.relaunch", "resolve_hermes_bin", _not_from_path),
)
