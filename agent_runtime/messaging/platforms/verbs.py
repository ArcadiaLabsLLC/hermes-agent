"""The messaging verbs: one table, run by the serve's ``runtime.messaging.*`` methods.

A bot is one agent's on one app, named by any copy of the agent: its profile holds the bot. Its token is kept with
that profile's keys, written and read by Hermes' own hand, and never leaves: every answer says ``present`` or ``absent``.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from agent_runtime.messaging.platforms import bots
from agent_runtime.messaging.platforms.apps import APPS, app_facts, offered
from agent_runtime.messaging.platforms.models import MessagingRefused, Platform, Reason, platform_of
from agent_runtime.observability import emit
from agent_runtime.vocabulary import BOT_MAKER_PREFIX, TIER_CONSOLE

__layer__ = "lanes"
__all__ = ["MESSAGING_VERBS", "run_messaging_verb"]


def _text(params: Mapping[str, Any], key: str, *, most: int = 200) -> str:
    value = params.get(key)
    text = str(value).strip() if isinstance(value, (str, int)) and not isinstance(value, bool) else ""
    if not text or len(text) > most:
        raise MessagingRefused(Reason.INVALID, key)
    return text


def _agent(params: Mapping[str, Any]) -> tuple[str, Path]:
    """``(instance id, profile home)`` of the agent the call names."""
    from agent_runtime.agents import PersonaInstanceStore, agent_home, instance_for_id

    found = instance_for_id(_text(params, "persona_instance_id"), PersonaInstanceStore().list_all())
    if found is None:
        raise MessagingRefused(Reason.UNKNOWN_INSTANCE, "persona_instance_id")
    if (home := agent_home(found[1].persona_id)) is None:
        raise MessagingRefused(Reason.NO_PROFILE, "persona_instance_id")
    return found[0], home


def _keys_held(home: Path, platform: Platform) -> list[str]:
    """Asked of Hermes' own reader, which knows where this computer keeps the keys: the file or the system's secure store.
    Not of the environment: a token that lies there is nobody's bot."""
    from hermes_cli.config import load_env

    # MUTATION: read the file itself and test_a_token_is_kept_where_hermes_keeps_its_keys says "absent" of a kept one.
    held = bots.in_profile(home, load_env)
    return [key for key in APPS[platform].keys if held.get(key)]


def _wire(bot: Mapping[str, Any], home: Path) -> dict[str, Any]:
    platform = Platform(bot["platform"])
    held = _keys_held(home, platform)
    return {"persona_instance_id": bot["persona_instance_id"], "platform": platform.value,
            "token": "present" if len(held) == len(APPS[platform].keys) else "absent", "keys_held": held,
            "people": [{"user_id": who, "name": person.get("name", ""), "owner": person.get("owner") is True}
                       for who, person in bot["people"].items()],
            "refused": [{"user_id": who, "name": row.get("name", ""), "at": row["at"]}
                        for who, row in reversed(bot["refused"].items())]}


def _list_bots(params: Mapping[str, Any]) -> dict[str, Any]:
    """Every bot, and how the chat owner stands to it: ``running``, ``off``, or why not."""
    from agent_runtime.install_roots import get_hermes_head_home
    from gateway.control_socket import query_gateway_control
    from hermes_cli.profiles import get_profile_dir
    from hermes_constants import get_default_hermes_root

    said = (query_gateway_control(get_default_hermes_root(), "identify", timeout=2.0) or {}).get("eternia_bots")
    rows, switches = [], bots.read_switches(params["client_scope"])
    for bot in bots.all_bots():
        if bot["client_scope"] != params["client_scope"]:
            continue
        row = _wire(bot, get_profile_dir(bot["profile"]))
        if not switches["on"]:
            state = "off"
        elif row["token"] == "absent":
            state = "token_absent"
        elif bots.refused_in_the_settings(get_profile_dir(bot["profile"])):
            state = "refused_in_settings"
        elif said is None:
            state = "not_serving"
        elif said["problem"]:
            state = "guard_missing"
        elif bot["platform"] in said.get("left_out", ()):
            # MUTATION: drop it and test_where_every_adapter_is_switched_off's bot without its package is "not_connected".
            state = "app_left_out"
        else:
            state = "running" if f"{bot['profile']}.{bot['platform']}" in said["connected"] else "not_connected"
        # An owner that started before this was said has no "why"; the row then has none either.
        why = None
        if state == "not_connected":
            kept_off = not switches["keep_answering"] and said.get("eternia_open") is False
            why = "eternia_closed" if kept_off else said.get("why", {}).get(f"{bot['profile']}.{bot['platform']}")
            if why is None and bot["platform"] in said.get("fetches", ()):
                why = "fetching"
        rows.append({**row, "state": state, **({"why": why} if why else {})})
    # An earlier set-up is not taken over, and its file still holds a token: the page says where, so it can be deleted.
    earlier = get_hermes_head_home() / "messaging" / "credentials.json"
    apps = [app_facts(each) for each in Platform if offered(each)]
    return {"platforms": [app["platform"] for app in apps], "apps": apps, **switches, "bots": rows, "not_set_up": _not_set_up(),
            "earlier_setup": str(earlier) if earlier.is_file() else None}


def _not_set_up() -> list[dict[str, str]]:
    """The agents made for a bot that have none on this computer: they came with a realm, or their bot was removed."""
    from agent_runtime.agents import PersonaInstanceStore, agent_home

    waits: dict[tuple[str, str], dict[str, str]] = {}
    for copy in PersonaInstanceStore().list_all():
        app = str(copy.spawned_by or "").removeprefix(BOT_MAKER_PREFIX)
        if copy.spawned_by != BOT_MAKER_PREFIX + app or app not in {each.value for each in Platform}:
            continue
        home = agent_home(copy.persona_id)
        # MUTATION: skip the record and test_a_teammate_sees_that_the_bot_is_not_set_up_there_and_sets_it_up asks for more.
        if home is not None and bots.read_bot(home.name, Platform(app)) is None:
            waits.setdefault((home.name, app), {"persona_instance_id": copy.id, "platform": app})
    return list(waits.values())


def _change(params: Mapping[str, Any], change: Callable[[dict[str, Any]], None], *, make: bool = False) -> dict[str, Any]:
    platform = platform_of(params.get("platform"))
    _instance, home = _agent(params)
    _refuse_anothers(home, platform, params)
    return {"bot": _wire(bots.change_bot(home.name, platform, change, make=make), home)}


def _refuse_anothers(home: Path, platform: Platform, params: Mapping[str, Any]) -> None:
    """A bot another account set up here is not there for this one."""
    bot = bots.read_bot(home.name, platform)
    # MUTATION: leave it out and test_a_bot_is_its_accounts_own's second account on this computer takes it over.
    if bot is not None and bot["client_scope"] != params["client_scope"]:
        raise MessagingRefused(Reason.UNKNOWN_INSTANCE, "persona_instance_id")


def _add(params: Mapping[str, Any]) -> dict[str, Any]:
    """The agent's bot on the app, made when there is none, with a copy of the agent for itself: its chats are that
    copy's, so what a person does with the one they named (its model, its chats, removing it) is not the bot's.
    ``made_for_it``: the one named was made just now for this bot, and is that copy itself."""
    platform, made_for_it = platform_of(params.get("platform")), params.get("made_for_it", False)
    if not isinstance(made_for_it, bool):
        raise MessagingRefused(Reason.INVALID, "made_for_it")
    instance, home = _agent(params)
    _refuse_anothers(home, platform, params)
    own = _own_copy(instance, platform, params["client_scope"], made_for_it)

    def change(bot: dict[str, Any]) -> None:
        bot["persona_instance_id"] = own
        bot.setdefault("client_scope", params["client_scope"])

    return _change(params, change, make=True)


def _own_copy(named: str, platform: Platform, account: str | None, made_for_it: bool) -> str:
    """The copy of ``named``'s agent this bot answers as, placed beside it from the agent's profile. A bot that was
    removed and is added again gets the same one back, unless that was removed too."""
    from agent_runtime.agent_lifecycle import place_agent_seat
    from agent_runtime.agents import PersonaInstanceStore, persona_instance_path
    from agent_runtime.workspaces import DEFAULT_WORKSPACE_ID

    store = PersonaInstanceStore()
    copy = store.get(named)
    agent, workspace = copy.persona_id, copy.workspace_id or DEFAULT_WORKSPACE_ID
    its_name = f"{_name_of(agent)} · {APPS[platform].label}"
    # MUTATION: leave it out and test_an_agent_made_for_its_bot_gets_no_second_copy finds two.
    made_for = BOT_MAKER_PREFIX + platform.value
    if made_for_it and copy.display_name != its_name:
        store.update_profile(copy.id, display_name=its_name)
    if made_for_it or made_for == copy.spawned_by or copy.display_name == its_name:
        return _mark(copy.id, made_for)
    key = hashlib.sha256(f"{account}|{agent}|{workspace}|{platform.value}".encode()).hexdigest()[:32]
    # MUTATION: leave the second key out and test_a_bot_has_an_instance_of_its_agent_for_itself's removed copy is named.
    for again in ("", f"-{uuid.uuid4().hex}"):
        placed = place_agent_seat({
            "persona_id": agent, "workspace_id": workspace, "idempotency_key": f"bot-{key}{again}", "without_chat": True,
            "display_name": its_name, **({"client_scope": account} if account else {})})
        if placed.result is not None and persona_instance_path(placed.result["persona_instance_id"]).exists():
            return _mark(placed.result["persona_instance_id"], made_for)
    raise MessagingRefused(Reason.UNKNOWN_INSTANCE, "persona_instance_id")


def _mark(instance_id: str, made_for: str) -> str:
    from agent_runtime.agents import PersonaInstanceStore

    store = PersonaInstanceStore()
    copy = store.get(instance_id)
    if copy.spawned_by != made_for:
        copy.spawned_by = made_for
        store.update(copy)
    return copy.id


def _move(params: Mapping[str, Any]) -> dict[str, Any]:
    """The bot's own agent goes to another workspace; the bot, its token and its people stay as they are."""
    from agent_runtime.agent_lifecycle import AgentBusy, move_to_workspace

    platform = platform_of(params.get("platform"))
    _instance, home = _agent(params)
    _refuse_anothers(home, platform, params)
    bot = bots.read_bot(home.name, platform)
    if bot is None:
        raise MessagingRefused(Reason.INVALID, "bot")
    try:
        move_to_workspace(bot["persona_instance_id"], _text(params, "workspace_id"))
        _mark(bot["persona_instance_id"], BOT_MAKER_PREFIX + platform.value)
    except KeyError:
        raise MessagingRefused(Reason.UNKNOWN_WORKSPACE, "workspace_id") from None
    except AgentBusy:
        raise MessagingRefused(Reason.BUSY, "persona_instance_id") from None
    return {"bot": _wire(bot, home)}


def _name_of(agent: str) -> str:
    from agent_runtime.agents import AgentStore

    return AgentStore().get(agent).display_name


def _switch(params: Mapping[str, Any]) -> dict[str, Any]:
    """Whether the account's bots answer, all of them, and whether they go on when Eternia is closed."""
    changes = {key: params[key] for key in ("on", "keep_answering") if key in params}
    if not changes or not all(isinstance(value, bool) for value in changes.values()):
        raise MessagingRefused(Reason.INVALID, "on")
    return bots.change_switches(params["client_scope"], changes)


def _remove(params: Mapping[str, Any]) -> dict[str, Any]:
    platform = platform_of(params.get("platform"))
    _instance, home = _agent(params)
    _refuse_anothers(home, platform, params)
    bots.remove_bot(home.name, platform)
    _token_clear(params)
    return {"removed": True}


def _allow(params: Mapping[str, Any]) -> dict[str, Any]:
    who, owner = _text(params, "user_id", most=80), params.get("owner", False)
    if not isinstance(owner, bool):
        raise MessagingRefused(Reason.INVALID, "owner")
    # A person is named by the app's own id; a star or a list is nobody.
    if not re.fullmatch(r"[A-Za-z0-9_.@:+-]+", who):
        raise MessagingRefused(Reason.INVALID, "user_id")
    name = " ".join(str(params.get("name") or "").split())[:80]

    def change(bot: dict[str, Any]) -> None:
        bot["people"][who] = {"name": name, "owner": owner}
        bot["refused"].pop(who, None)

    return _change(params, change)


def _revoke(params: Mapping[str, Any]) -> dict[str, Any]:
    who = _text(params, "user_id", most=80)
    return _change(params, lambda bot: bot["people"].pop(who, None))


def _token_set(params: Mapping[str, Any]) -> dict[str, Any]:
    from hermes_cli.config import save_env_value

    platform = platform_of(params.get("platform"))
    _instance, home = _agent(params)
    _refuse_anothers(home, platform, params)
    keys = APPS[platform].keys
    # An app with one key needs no name for it.
    key = params.get("key", next(iter(keys)))
    if key not in keys:
        raise MessagingRefused(Reason.INVALID, "key")
    token = params.get("token")
    if not isinstance(token, str) or not keys[key].fullmatch(token := token.strip()):
        raise MessagingRefused(Reason.TOKEN_INVALID, "token")
    bots.in_profile(home, lambda: save_env_value(key, token))
    held = _keys_held(home, platform)
    return {"token": "present" if len(held) == len(keys) else "absent", "keys_held": held}


def _token_clear(params: Mapping[str, Any]) -> dict[str, Any]:
    from hermes_cli.config import remove_env_value

    platform = platform_of(params.get("platform"))
    _instance, home = _agent(params)
    _refuse_anothers(home, platform, params)
    bots.in_profile(home, lambda: [remove_env_value(key) for key in APPS[platform].keys])
    return {"token": "absent"}


#: verb -> (tier, service function).
MESSAGING_VERBS: dict[str, tuple[str, Callable[[Mapping[str, Any]], dict[str, Any]]]] = {
    "bot.list": (TIER_CONSOLE, _list_bots),
    "bot.add": (TIER_CONSOLE, _add),
    "bot.move": (TIER_CONSOLE, _move),
    "bot.remove": (TIER_CONSOLE, _remove),
    "person.allow": (TIER_CONSOLE, _allow),
    "person.revoke": (TIER_CONSOLE, _revoke),
    "switch": (TIER_CONSOLE, _switch),
    "token.set": (TIER_CONSOLE, _token_set),
    "token.clear": (TIER_CONSOLE, _token_clear),
}


def run_messaging_verb(op: str, params: Mapping[str, Any], *, account: str | None) -> dict[str, Any]:
    """Run one verb for ``account``, the caller's proven one; one that changed something has the chat owner look at the bots at once."""
    answer = MESSAGING_VERBS[op][1]({**params, "client_scope": account})
    if op != "bot.list":
        from gateway.control_socket import rescan_gateway_profiles
        from hermes_constants import get_default_hermes_root

        emit(f"messaging.{op}", platform=str(params.get("platform") or ""))
        rescan_gateway_profiles(get_default_hermes_root())
    return answer
