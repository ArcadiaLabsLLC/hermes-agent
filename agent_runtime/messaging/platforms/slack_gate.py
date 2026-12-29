"""The gate at Slack's own intake: a direct message, or a press in one, passes it before upstream's handlers see it."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from agent_runtime.messaging.platforms.telegram_gate import TEXT_ONLY

__layer__ = "lanes"
__all__ = ["gate", "settled"]

logger = logging.getLogger(__name__)
#: What Slack answers for a token that will never do: no use to try it again.
_REJECTED = frozenset({"invalid_auth", "not_authed", "account_inactive", "token_revoked", "token_expired",
                       "not_allowed_token_type"})
_ONCE_OR_DENY = frozenset({"hermes_approve_once", "hermes_deny"})


def settled(extra: dict[str, Any]) -> dict[str, Any]:
    """One chat for each person, as on every other app: upstream makes one of each message and its thread."""
    return {**extra, "dm_top_level_threads_as_sessions": False, "reply_in_thread": False, "native_task_cards": False,
            "allow_bots": "none"}


def gate(adapter: Any, may: Callable[..., bool], refused: Callable[[Any, Any], None]) -> None:
    take, name_of, sign_in = adapter._handle_slack_message, adapter._resolve_user_name, adapter._authenticate_workspace
    approve, choose = adapter._handle_approval_action, adapter._handle_clarify_action
    dropped = ("_handle_app_home_opened", "_handle_app_context_changed", "_handle_slack_file_shared",
               "_handle_slack_reaction", "_handle_assistant_thread_lifecycle_event")
    pressed = ("_handle_hermes_command", "_handle_slash_confirm_action", "_handle_feedback_action",
               "_handle_model_picker_action")
    for name in (*dropped, *pressed, "_register_plugin_action_handlers"):
        if not callable(getattr(adapter, name, None)):
            raise AttributeError(name)

    async def nothing(*_args: Any, **_how: Any) -> None:
        """What is no direct message is not the agent's."""

    async def only_heard(ack: Callable[..., Any], *_args: Any) -> None:
        """No command and no other button does anything. Slack shows the person an error for one that nobody hears."""
        await ack()

    async def message(event: dict, payload: dict | None = None) -> None:
        try:
            who = event.get("user")
            # MUTATION: let a channel's through and test_it_answers_the_people_let_in_alone has one there.
            if (event.get("channel_type") != "im" or not who or event.get("bot_id")
                    or event.get("subtype") not in (None, "", "file_share")):
                return
            if not may(who, "dm"):
                refused(who, await name_of(who, chat_id=event.get("channel", "")))
                return
            # MUTATION: let it through and test_it_answers_the_people_let_in_alone's guest's file is fetched.
            if (event.get("files") or event.get("attachments")) and not may(who, "dm", owner=True):
                await adapter.send(event["channel"], TEXT_ONLY)
                return
        except Exception as exc:
            logger.warning("a Slack message could not be judged, so it is dropped: %s", type(exc).__name__)
            return
        # A thread in the chat is the same chat: upstream would begin another one there.
        await take({key: value for key, value in event.items() if key != "thread_ts"}, payload)

    def by(body: dict, *, owner: bool = False) -> str | None:
        """Who pressed, when it is theirs to press."""
        who, where = str((body.get("user") or {}).get("id") or ""), str((body.get("channel") or {}).get("id") or "")
        return who if where.startswith("D") and may(who, "dm", owner=owner) else None

    async def approval(ack: Callable[..., Any], body: dict, action: dict) -> None:
        # MUTATION: leave ``owner`` out and test_only_the_owner_approves's person who is no owner any more does.
        who = by(body, owner=True)
        if who is None or action.get("action_id") not in _ONCE_OR_DENY:
            return await ack()
        # Upstream asks its own list again who may answer: the owner who was let through is on it for this press.
        adapter.config.extra["allow_admin_from"] = ["-", who]
        try:
            await approve(ack, body, action)
        finally:
            adapter.config.extra["allow_admin_from"] = ["-"]

    async def choice(ack: Callable[..., Any], body: dict, action: dict) -> None:
        await (ack() if by(body) is None else choose(ack, body, action))

    async def authenticate(token: str, proxy_url: str | None) -> None:
        """Both keys are asked for here: upstream says nothing of one that Slack refuses, and would try it for ever."""
        from slack_sdk.errors import SlackApiError

        try:
            await sign_in(token, proxy_url)
            await adapter._new_web_client(token, proxy_url).apps_connections_open(app_token=adapter._app_token)
        except SlackApiError as exc:
            said = exc.response.get("error")
            if said == "missing_scope":
                adapter._set_fatal_error("slack_settings_error", "the app in Slack is not set up for this", retryable=False)
            elif said in _REJECTED:
                # MUTATION: leave it out and test_each_key_is_asked_for's refused key is "unreachable".
                adapter._set_fatal_error("slack_auth_error", "Slack does not take this key", retryable=False)
            raise

    async def send_private_notice(chat_id: str, _user_id: Any, content: str, reply_to: Any = None, metadata: Any = None) -> Any:
        """By the way every other word takes, which masks a key and keeps from a guest what is not theirs."""
        return await adapter.send(chat_id, content, reply_to=reply_to, metadata=metadata)

    for name in dropped:
        setattr(adapter, name, nothing)
    for name in pressed:
        setattr(adapter, name, only_heard)
    adapter._register_plugin_action_handlers = lambda: None
    adapter._handle_approval_action, adapter._handle_clarify_action = approval, choice
    adapter._authenticate_workspace, adapter.send_private_notice = authenticate, send_private_notice
    adapter._handle_slack_message = message
