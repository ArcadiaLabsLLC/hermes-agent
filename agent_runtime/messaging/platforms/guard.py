"""The guard in front of every bot, and the only way one is connected.

The chat owner runs upstream's gateway as ``--sessions-only``, which connects no chat app and runs no cron ticker. That
stays so. This module opens one door in it: an agent's own bot, which its record (``bots``) says is to answer, on an app
whose adapter has a gate of ours (:data:`GATES`). The door is opened last and by the guard itself, so an owner in which
any part of the guard could not be put on connects nothing (:func:`problem` says why), and an adapter that reaches the
connect without its gate is not connected.

What the gate and the guard hold, in this order:

* the app's gate asks who writes before anything of theirs is fetched, kept, logged or shown to a model: people the bot's
  record names, in a chat with the bot alone;
* upstream's own question whether someone may use the bot is answered by the same record, whatever its settings say;
* of commands only ``/new`` and ``/stop`` go through; ``/model`` is answered here, to the owner alone, and changes
  nothing; every other word with a slash is answered with what there is, and is neither a command nor a skill;
* ``@file:`` and its like stay words, as in any outsider's message (``turn_run/authority_text.py``), and a guest's first
  message is not greeted as the owner's: upstream would offer to keep what it learns of them as the agent's own user;
* an approval is answered by a person marked as the owner alone, with a button, once or deny. Anybody else's waits in
  Eternia. No typed word answers one;
* somebody who is not marked as the owner talks with the agent and no more (``turn_run/guest_turn.py``): they send text
  and get text, the agent's answers and a few fixed sentences, and nobody else's words start a turn in their chat;
* a secret in what the agent says is masked, as in Eternia's chats;
* a file goes out only when the agent names it to be sent, and only from that agent's own folders for made files.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import weakref
from collections.abc import Callable
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from agent_runtime.chat_turn import redact_persona_chat_text
from agent_runtime.install_roots import shipped
from agent_runtime.messaging.platforms import bots, discord_gate, slack_gate, telegram_gate
from agent_runtime.messaging.platforms.apps import APPS
from agent_runtime.messaging.platforms.chats import bot_chat_stamp, with_a_guest
from agent_runtime.messaging.platforms.models import Platform
from agent_runtime.turn_run import guests_reply
from utils.path_containment import is_within

__layer__ = "lanes"
__all__ = ["GATES", "bots_here", "put_the_guard_on"]

logger = logging.getLogger(__name__)

#: app -> what puts a gate at its adapter's own intake: ``gate(adapter, may, refused)``. It raises when it cannot.
GATES: dict[Platform, Callable[..., None]] = {
    Platform.TELEGRAM: telegram_gate.gate, Platform.DISCORD: discord_gate.gate, Platform.SLACK: slack_gate.gate}
#: app -> what the settings of its adapter are made of a profile's own.
_SETTLED: dict[Platform, Callable[[dict[str, Any]], dict[str, Any]]] = {
    Platform.TELEGRAM: telegram_gate.settled, Platform.DISCORD: discord_gate.settled, Platform.SLACK: slack_gate.settled}
#: The package each app needs.
_NEEDS = {platform: app.package for platform, app in APPS.items()}
COMMANDS = frozenset({"new", "stop"})
HELP = "Write what you want to say. /new starts a new chat, /stop ends the running reply."
OWNERS_HELP = f"{HELP} /model says which model answers."
CHANGE_IT = "Change it in Eternia, on this bot's card."
NEW, STOPPED = "A new chat begins.", "Stopped."
FAILED = "That did not work just now. Please try again later."
WAITS = "This needs an OK from the owner, in Eternia."
BUTTONS = "Use the buttons under the question to answer it."
_FOR_ANYBODY = frozenset({HELP, NEW, STOPPED, FAILED, WAITS, BUTTONS, telegram_gate.TEXT_ONLY})
_CHOICES = frozenset({"once", "deny"})

_tried, _problem = [False], ["the guard was not put on"]
_opening: ContextVar[bool] = ContextVar("eternia_bot_opening", default=False)
_sending: ContextVar[bool] = ContextVar("eternia_bot_sending", default=False)
_making: ContextVar[bool] = ContextVar("eternia_bot_making", default=False)
_gateway: list[Any] = [None]
#: ``profile.app`` -> the adapter of its latest attempt. Asked for what stopped it, so a new attempt starts with no reason.
_latest: dict[str, Any] = {}
_eternia_open: list[Callable[[], bool] | None] = [None]


def put_the_guard_on(eternia_open: Callable[[], bool]) -> None:
    """Called at each profile's registration; takes hold once a process. Never raises: without it no bot connects and
    the agents' chats go on."""
    if _tried[0]:
        return
    _tried[0] = True
    try:
        from gateway.run import GatewayRunner

        _put_on(GatewayRunner, eternia_open)
        _eternia_open[0] = eternia_open
        _problem[0] = None
    except Exception as exc:
        _problem[0] = f"{type(exc).__name__}: {exc}"
        logger.error("the guard in front of the agents' bots could not be put on, so none is connected: %s", _problem[0])


class _WordsOffTheLog(logging.Filter):
    """Upstream writes the start of every message into its log. One that came from an app is left out."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if str(record.msg).startswith("conversation turn:") and isinstance(args, tuple) and args[3] in set(Platform):
            # MUTATION: leave it and test_each_person_has_a_chat_of_their_own finds Ana's words in the log.
            record.args = (*args[:5], "(from an app)", *args[6:])
        return True


def _put_on(gateway: Any, eternia_open: Callable[[], bool]) -> None:
    from gateway import media_policy, run_adapters, run_profile_reconcile, run_sessions_only
    from gateway.platforms.base import BasePlatformAdapter
    from gateway.session_local import LocalSessionAdapter

    # Every name first, those the three below read too: one that upstream renamed leaves nothing half done.
    allowed = run_adapters.platform_adapters_allowed
    signature, sessions_only = run_profile_reconcile.profile_serve_signature, run_sessions_only.runner_sessions_only
    strict, trust = media_policy.media_delivery_strict, media_policy.media_delivery_trust_recent
    files_named = BasePlatformAdapter.filter_media_delivery_paths

    def wanted(home: Any, platform: Any) -> bool:
        ours = _ours(platform)
        return ours is not None and bots.answers(bots.read_bot(Path(home).name, ours), eternia_open) and (
            not bots.refused_in_the_settings(Path(home)))

    create_guarded, connect_guarded, load_wanted, prepare_opened = _only_ours_connect(gateway, wanted)
    may_use_by_record, greets_no_guest, begins_at_once, names_its_own_model = _asked_by_the_record(gateway)
    files_the_agent_made = _only_its_own_files(files_named)

    @functools.wraps(signature)
    def with_the_bots(home):
        return (*signature(home), tuple(app.value for app in GATES if wanted(home, app)))

    gateway._create_adapter, gateway._connect_adapter_bounded = create_guarded, connect_guarded
    # Eternia's own Hermes switches every adapter off (``gateway.platform_adapters``), and that stays so: a bot that is
    # set up here is made past it, one at a time, and nothing else ever is.
    # MUTATION: answer yes for all and test_where_every_adapter_is_switched_off's own gateway makes one.
    run_adapters.platform_adapters_allowed = functools.wraps(allowed)(lambda: _making.get() or allowed())
    gateway._load_secondary_profile_config = load_wanted
    gateway._is_user_authorized, gateway._hmwa_first_contact_notes = may_use_by_record, greets_no_guest
    gateway._maybe_confirm_destructive_slash, gateway._format_session_info = begins_at_once, names_its_own_model
    run_profile_reconcile.profile_serve_signature = with_the_bots  # upstream's own look every 30 s follows the records
    media_policy.media_delivery_strict = functools.wraps(strict)(lambda: _sending.get() or strict())
    media_policy.media_delivery_trust_recent = functools.wraps(trust)(lambda: not _sending.get() and trust())
    logging.getLogger("agent.turn_context").addFilter(_WordsOffTheLog())
    LocalSessionAdapter.filter_media_delivery_paths = staticmethod(files_named)  # what Eternia itself shows
    BasePlatformAdapter.filter_media_delivery_paths = staticmethod(files_the_agent_made)
    from agent_runtime.chat_binding import own_chats_opened_outside

    own_chats_opened_outside(bot_chat_stamp, lambda home, chat: (
        run_sessions_only.sessions_only_active() and with_a_guest(home, chat)))
    # Last, and only now: until here a sessions-only gateway prepares no adapter at all.
    run_sessions_only.runner_sessions_only = functools.wraps(sessions_only)(
        lambda runner: sessions_only(runner) and not _opening.get())
    gateway._prepare_one_profile_platform = prepare_opened


def _only_ours_connect(gateway: Any, wanted: Callable[[Any, Any], bool]) -> tuple[Callable[..., Any], ...]:
    """What makes, connects, loads and prepares an adapter, for the bots *wanted* alone. Puts nothing on by itself."""
    create, connect = gateway._create_adapter, gateway._connect_adapter_bounded
    load, prepare = gateway._load_secondary_profile_config, gateway._prepare_one_profile_platform

    @functools.wraps(create)
    def create_guarded(self, platform, config):
        if not _is_chat_owner(self):
            return create(self, platform, config)
        from hermes_constants import get_hermes_home

        profile = Path(get_hermes_home()).name
        if not wanted(get_hermes_home(), platform):
            return None
        _settle(config, _ours(platform))
        token = _making.set(True)
        try:
            adapter = create(self, platform, config)
        finally:
            _making.reset(token)
        if adapter is not None:
            _gateway[0] = weakref.ref(self)
            _latest[f"{profile}.{_ours(platform).value}"] = adapter
            _guard(self, adapter, profile, _ours(platform))
        return adapter

    @functools.wraps(connect)
    async def connect_guarded(self, adapter, platform, **how):
        # MUTATION: connect it anyway and test_no_bot_without_its_guard's stripped adapter polls.
        if _is_chat_owner(self) and getattr(adapter, "_eternia_guard", None) is not True:
            logger.error("a %s adapter without its guard is not connected", getattr(platform, "value", platform))
            return False
        return await connect(self, adapter, platform, **how)

    @functools.wraps(load)
    async def load_wanted(self, profile_name, profile_home):
        config = await load(self, profile_name, profile_home)
        if _is_chat_owner(self):
            for platform, settings in config.platforms.items():
                settings.enabled = wanted(profile_home, platform)
        return config

    @functools.wraps(prepare)
    async def prepare_opened(self, *args, **kwargs):
        token = _opening.set(True)
        try:
            return await prepare(self, *args, **kwargs)
        finally:
            _opening.reset(token)

    return create_guarded, connect_guarded, load_wanted, prepare_opened


def _asked_by_the_record(gateway: Any) -> tuple[Callable[..., Any], ...]:
    """Upstream's questions about who writes, answered by the bot's record. Puts nothing on by itself."""
    may_use, greet = gateway._is_user_authorized, gateway._hmwa_first_contact_notes
    ask_first, describe = gateway._maybe_confirm_destructive_slash, gateway._format_session_info

    @functools.wraps(may_use)
    def may_use_by_record(self, source, **how):
        ours = _ours(source.platform)
        if ours is None or not _is_chat_owner(self):
            return may_use(self, source, **how)
        return bots.admits(source.profile, ours, source.user_id, source.chat_type)

    @functools.wraps(greet)
    async def greets_no_guest(self, source, *args, **kwargs):
        # MUTATION: greet them and test_each_person_has_a_chat_of_their_own's guest is taken for the agent's own user.
        if _ours(source.platform) is None or not _is_chat_owner(self):
            await greet(self, source, *args, **kwargs)

    @functools.wraps(ask_first)
    async def begins_at_once(self, *, event, execute, **asked):
        """``/new`` asks with buttons this guard lets nobody press, and loses nothing: the old chat stays in Eternia."""
        if _ours(event.source.platform) is None or not _is_chat_owner(self):
            return await ask_first(self, event=event, execute=execute, **asked)
        return await execute()

    @functools.wraps(describe)
    def names_its_own_model(self, source=None):
        """What ``/new`` says the chat runs on: upstream names the profile's model, a bot may have one of its own."""
        ours = _ours(source.platform) if source is not None and _is_chat_owner(self) else None
        bot = bots.read_bot(source.profile, ours) if ours is not None else None
        # MUTATION: leave it out and test_an_agents_own_model_answers_in_a_messaging_app reads the profile's model.
        return describe(self, source) if bot is None else _runs_on(bot["persona_instance_id"])

    return may_use_by_record, greets_no_guest, begins_at_once, names_its_own_model


def _runs_on(instance_id: str, picked: dict | None = None) -> str:
    """The model and provider the bot's own agent answers with, or the ones ``picked`` in a chat."""
    from agent.i18n import t
    from agent_runtime.agent_readiness import agent_model_choice
    from agent_runtime.agents import AgentStore, PersonaInstanceStore

    copy = PersonaInstanceStore().get(instance_id)
    runs = agent_model_choice(AgentStore().get(copy.persona_id), copy)
    picked = picked or {}
    return "\n".join((t("gateway.session.info_model", model=picked.get("model") or runs.model or ""),
                      t("gateway.session.info_provider", provider=picked.get("provider") or runs.provider or "")))


def _only_its_own_files(files_named: Callable[..., Any]) -> Callable[..., Any]:
    """The files an answer names to be sent: those this agent made. Puts nothing on by itself."""
    from gateway import run_sessions_only

    @functools.wraps(files_named)
    def files_the_agent_made(*args, **kwargs):
        # MUTATION: hand it on as it is and test_an_outsiders_words_pull_nothing_in's note.txt is sent to the app.
        ours = run_sessions_only.sessions_only_active()
        token = _sending.set(ours)
        try:
            files = files_named(*args, **kwargs)
        finally:
            _sending.reset(token)
        if not ours:
            return files
        from hermes_constants import get_hermes_home

        # Upstream takes every profile's made files for the sender's. MUTATION: so does this, and the other agent's go out.
        own = Path(get_hermes_home()).resolve()
        return [file for file in files if is_within(file[0], own) and not is_within(file[0], own / "profiles")]

    return files_the_agent_made


def _is_chat_owner(gateway: Any) -> bool:
    """A gateway a person runs themselves is theirs: nothing here touches it."""
    return getattr(gateway, "_sessions_only", False) is True


def _ours(platform: Any) -> Platform | None:
    try:
        found = Platform(getattr(platform, "value", platform))
    except ValueError:
        return None
    return found if found in GATES else None


def _settle(config: Any, platform: Platform) -> None:
    """What a profile's own settings may not change for a bot; upstream's second lock behind the guard."""
    config.extra = _SETTLED[platform]({
        **(config.extra or {}), "allow_admin_from": ["-"], "group_allow_admin_from": ["-"],
        "user_allowed_commands": sorted(COMMANDS), "group_user_allowed_commands": [], "allow_from": [],
        "group_allow_from": [], "dm_policy": "allowlist", "group_policy": "disabled",
        "unauthorized_dm_behavior": "ignore"})
    config.gateway_restart_notification = False


def _guard(gateway: Any, adapter: Any, profile: str, platform: Platform) -> None:
    may = functools.partial(bots.admits, profile, platform)
    take, card, prompt = adapter.handle_message, adapter.send_exec_approval, adapter._send_exec_approval_prompt
    parts, beside = adapter._extract_response_content, adapter._dispatch_inline_reply
    writes_there: dict[str, str] = {}  # chat -> the one person in it
    to_guests: dict[str, str] = {}  # chat -> the agent's last answer there

    def is_the_owners(chat_id: Any) -> bool:
        """An app's chat with one person mostly has their id; where it has not, it is a guest's until its owner writes."""
        return may(writes_there.get(str(chat_id), str(chat_id)), "dm", owner=True)

    async def answers_now(source) -> str:
        """The model of the next message: one picked in this chat, else the bot's own."""
        try:
            runs = await asyncio.to_thread(_runs_on, bots.read_bot(profile, platform)["persona_instance_id"],
                                           gateway._session_model_overrides.get(gateway._session_key_for_source(source)))
        except Exception:
            logger.warning("the model of a bot does not read", exc_info=True)
            return FAILED
        return f"{runs}\n{CHANGE_IT}"

    from gateway.platforms.base import SendResult

    GATES[platform](adapter, may, functools.partial(bots.note_refused, profile, platform))

    async def handle_message(event):
        source = event.source
        # The chat owner starts the turn of a background result itself (``authority_policy`` holds a guest's back). What a
        # gateway may still hand in here is for the owner alone.
        if event.internal:
            return await take(event) if is_the_owners(source.chat_id) else None
        # The app's gate asked already; this holds for a message that came another way.
        if not may(source.user_id, source.chat_type):
            return None
        writes_there[str(source.chat_id)] = str(source.user_id)
        words = (event.text or "").strip()
        if words.startswith("/") and event.get_command() not in COMMANDS:
            owner = may(source.user_id, source.chat_type, owner=True)
            asks = owner and event.get_command() == "model"
            await adapter.send(source.chat_id, await answers_now(source) if asks else OWNERS_HELP if owner else HELP)
            return None
        if words.startswith("/stop") and not may(source.user_id, source.chat_type, owner=True):
            await adapter.send(source.chat_id, STOPPED)  # upstream's own word for it is held back
        # A typed "restart gateway" would be made a command further in.
        event.allow_gateway_control = words.startswith("/")
        if _waits_for_an_answer(adapter, event) and words.casefold() in gateway._plaintext_approval_words():
            await adapter.send(source.chat_id, BUTTONS if may(source.user_id, source.chat_type, owner=True) else WAITS)
            return None
        return await take(event)

    async def send_exec_approval(chat_id, command, session_key, *args, **kwargs):
        # MUTATION: send everybody the card and test_only_the_owner_answers_an_approval's guest reads the command.
        if is_the_owners(chat_id):
            return await card(chat_id, command, session_key, *args, **kwargs)
        return await adapter.send(chat_id, WAITS)

    def masked(says, at):
        """``says`` with its text, by name or the one at ``at``, masked: a message, or an edit or a draft as it grows.
        A guest gets the agent's answers and the sentences above: what else upstream has to say names this computer, its
        settings, its provider or a bill."""
        async def say(*args, **kwargs):
            chat_id = str(kwargs["chat_id"] if "chat_id" in kwargs else args[0])
            text = kwargs["content"] if "content" in kwargs else args[at]
            # MUTATION: let it pass and test_a_guests_chat_takes_only_the_guests_words reads the provider's error.
            if text not in _FOR_ANYBODY and text != to_guests.get(chat_id) and not is_the_owners(chat_id):
                logger.info("a notice of the gateway's was not sent to a guest")
                return SendResult(success=False, error="not for a guest")
            if "content" in kwargs:
                # MUTATION: send it as it is and test_work_left_in_the_background's password is in the app.
                kwargs["content"] = redact_persona_chat_text(kwargs["content"])
            else:
                args = (*args[:at], redact_persona_chat_text(args[at]), *args[at + 1:])
            return await says(*args, **kwargs)
        return say

    async def answer_parts(response, event, *args, **kwargs):
        if may(event.source.user_id, event.source.chat_type, owner=True):
            return await parts(response, event, *args, **kwargs)
        chat_id = str(event.source.chat_id)
        answer = guests_reply(profile, platform.value, chat_id)
        answer = {"new": NEW, "stop": ""}.get(event.get_command(), FAILED if answer is None else answer)
        found = await parts(answer, event, *args, **kwargs)
        # MUTATION: send them and test_a_guest_only_talks's guest gets the file made for the owner.
        found.images, found.media_files, found.local_files = [], [], []
        to_guests[chat_id] = found.text_content
        return found

    async def _dispatch_inline_reply(event, **how):
        """The answer to a command beside a running turn, which passes ``answer_parts`` by."""
        # MUTATION: leave it out and test_a_guests_new_in_the_middle_of_a_reply hears nothing.
        if event.get_command() != "new" or may(event.source.user_id, event.source.chat_type, owner=True):
            return await beside(event, **how)
        await adapter._message_handler(event)
        await adapter.send(event.source.chat_id, NEW)

    async def _send_exec_approval_prompt(asked):
        asked.actions = [row for row in asked.actions if row[1] in _CHOICES]
        return await prompt(asked)

    adapter.send = masked(adapter.send, 1)
    adapter.edit_message, adapter.send_draft = masked(adapter.edit_message, 2), masked(adapter.send_draft, 2)
    adapter.handle_message, adapter.send_exec_approval = handle_message, send_exec_approval
    adapter._send_exec_approval_prompt, adapter._extract_response_content = _send_exec_approval_prompt, answer_parts
    adapter._dispatch_inline_reply = _dispatch_inline_reply
    adapter.extract_local_files = lambda content, *_a, **_k: ([], content)  # a path in a sentence is not a file to send
    adapter._eternia_guard = True


def _waits_for_an_answer(adapter: Any, event: Any) -> bool:
    from approval.gate import has_blocking_approval

    return has_blocking_approval(adapter._event_session_key(event))


def _why_not(adapter: Any) -> str:
    """One word for what keeps a bot from its app, of the adapter's own code; ``connecting`` while nothing has failed."""
    from gateway.restart import is_foreign_startup_conflict
    from gateway.run_adapters_recovery import is_token_contention

    code = adapter.fatal_error_code
    if not code:
        return "connecting"
    if code.endswith("_auth_error"):
        return "token_rejected"
    if code in ("discord_intents_required", "slack_settings_error"):
        return "app_settings"
    if code == "token_in_use_elsewhere" or is_token_contention(code) or is_foreign_startup_conflict(adapter):
        return "token_in_use"
    return "unreachable"


def bots_here() -> dict[str, Any]:
    """For the owner's ``identify`` answer: ``{"problem"}`` when the guard is not on, each bot that is connected, why each
    other one that was tried is not, whether Eternia counts as open, and the apps whose package is not here: those this
    Hermes cannot run (``left_out``), and those whose package upstream fetches when a bot first needs it (``fetches``)."""
    from pm.install import lazy_installs_allowed

    gateway = _gateway[0]() if _gateway[0] is not None else None
    connected: list[str] = []
    why: dict[str, str] = {}
    with contextlib.suppress(Exception):
        connected = [f"{name}.{app.value}" for name, apps in (gateway._profile_adapters if gateway else {}).items()
                     for app in apps]
        why = {bot: _why_not(adapter) for bot, adapter in dict(_latest).items() if bot not in connected}
    is_open = None
    with contextlib.suppress(Exception):
        is_open = _eternia_open[0]() if _eternia_open[0] is not None else None
    absent = sorted(app.value for app, package in _NEEDS.items() if not shipped(package))
    may_fetch = bool(absent) and lazy_installs_allowed()
    return {"problem": _problem[0], "connected": sorted(connected), "why": why, "eternia_open": is_open,
            "left_out": [] if may_fetch else absent, "fetches": absent if may_fetch else []}
