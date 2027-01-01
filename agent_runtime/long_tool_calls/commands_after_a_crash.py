"""A background command that outlived a crash of Hermes: its agent still hears that it ended.

Upstream takes such a command over, and once it is gone drops it without a word, for nobody collected how it ended. The
agent had been promised to hear of the end and would wait for good. So it is told what is known: it ended, and how is not.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.install_roots import process_checkpoint_path
from agent_runtime.long_tool_calls.owner_wake import tell_the_owners_chat
from agent_runtime.upstream_doors import hear_of_commands_with_no_known_end, note_who_waits_for_a_command

__layer__ = "stores"
__all__ = ["tell_of_commands_a_crash_hid"]


def tell_of_commands_a_crash_hid() -> None:
    """Put on with the rest of Eternia's part (``serve.lifecycle.owner_whole``)."""
    note_who_waits_for_a_command()
    hear_of_commands_with_no_known_end(process_checkpoint_path, _tell)


def _tell(command: dict[str, Any]) -> None:
    from agent.completion_notices.rendering import should_surface_notification

    if not should_surface_notification(command):  # a helper's own
        return
    said = (f"[IMPORTANT: Background process {command['session_id']} has ended. Hermes stopped unexpectedly while it ran and "
            f"was started again, so its exit code and its output are not known. Check what it did before you run it again.\n"
            f"Command: {command['command']}]")
    tell_the_owners_chat({**command, "event_id": command["session_id"], "tool": "terminal"}, said, lambda _event: None)
