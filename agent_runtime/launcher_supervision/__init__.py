"""The bundled Hermes supervises Eternia: its beats, the hang and crash policy, the relaunch, and a handed-over game's
watch and play sessions (``docs/agent-runtime-harness/09-multi-device-runtime.md``).

The door of the fork feature ``supervision``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``contract``: parses the ``launcher_beat`` op and the Quit left in a file.
- ``policy``: the pure transition table (Quit vs crash vs hang, the owed return, the restart budget).
- ``presence``: whether Eternia is open, for whoever acts only while it is.
- ``relaunch``: the process I/O: identity, the one-pid kill, the detached spawn.
- ``watchdog``: wires the policy to the parent watch and the beat clock.
- ``game_watch``: watches a handed-over game, resumed after a harness restart.
- ``play_sessions``: the records handed back at least once until the ack, capped.
- ``locations``: where supervision keeps its files under the store root.

The surface is served lazily (PEP 562, ``lazy_door``) so importing the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_write_game_record": "agent_runtime.launcher_supervision.game_watch",
    "ack": "agent_runtime.launcher_supervision.play_sessions",
    "BeatRefused": "agent_runtime.launcher_supervision.contract",
    "game_watch": "agent_runtime.launcher_supervision.game_watch",
    "eternia_is_open": "agent_runtime.launcher_supervision.presence",
    "GameRecord": "agent_runtime.launcher_supervision.game_watch",
    "GameWatcher": "agent_runtime.launcher_supervision.game_watch",
    "launcher_quit_note_path": "agent_runtime.launcher_supervision.locations",
    "launcher_supervision_games_dir": "agent_runtime.launcher_supervision.locations",
    "launcher_supervision_state_path": "agent_runtime.launcher_supervision.locations",
    "LauncherBeat": "agent_runtime.launcher_supervision.contract",
    "LauncherState": "agent_runtime.launcher_supervision.contract",
    "LauncherWatchdog": "agent_runtime.launcher_supervision.watchdog",
    "Outcome": "agent_runtime.launcher_supervision.game_watch",
    "parse_beat": "agent_runtime.launcher_supervision.contract",
    "pending": "agent_runtime.launcher_supervision.play_sessions",
    "play_sessions": "agent_runtime.launcher_supervision.play_sessions",
    "policy": "agent_runtime.launcher_supervision.policy",
    "ProcessProbe": "agent_runtime.launcher_supervision.game_watch",
    "Record": "agent_runtime.launcher_supervision.policy",
    "relaunch": "agent_runtime.launcher_supervision.relaunch",
    "RelaunchReason": "agent_runtime.launcher_supervision.policy",
    "SupervisionState": "agent_runtime.launcher_supervision.policy",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
