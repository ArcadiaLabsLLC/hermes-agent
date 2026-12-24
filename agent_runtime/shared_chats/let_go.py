"""What a workspace sends to a server's realm by itself stops when the workspace leaves that realm: its task board
and the chats shared into it. The one step a leave (``realm_leave``), a move out (``workspace_manage``) and a pull that
hears of the move (``pull_overwrite``) take before they write their own record."""

from __future__ import annotations

from dataclasses import dataclass

__layer__ = "stores"


@dataclass(frozen=True)
class LetGo:
    #: The repository a task board here stopped sending to, or None.
    board: str | None
    #: The chats this machine shared into the workspace and shares no more.
    chats: tuple[str, ...]


def let_go_of_the_realm(workspace_id: str, *, at: str, server_id: str | None, moved: bool = False) -> LetGo:
    """Both let go, each after the write under way: one that cannot be waited out refuses (``WorkRefused``), and
    the caller writes nothing. Nothing is removed, here or there; a second call answers the same."""

    from agent_runtime.shared_chats.workspace_chat_export import stop_sharing_chats
    from agent_runtime.work import detach_left_remote

    chats = stop_sharing_chats(workspace_id, at=at)
    return LetGo(detach_left_remote(workspace_id, at=at, server_id=server_id, moved=moved), tuple(chats))
