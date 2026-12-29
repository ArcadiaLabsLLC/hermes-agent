"""What each app a bot can be on needs: its package and its keys. What a key is for and where a person gets it is
upstream's own words, from the app's ``plugin.yaml``, which ``hermes gateway setup`` asks with too."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from agent_runtime.messaging.platforms.models import Platform

__layer__ = "stores"
__all__ = ["APPS", "App", "app_facts", "offered"]


@dataclass(frozen=True)
class App:
    label: str
    #: The package its adapter imports; upstream's extra has the app's own name.
    package: str
    #: The environment name of each key as upstream reads it, and the shape it has.
    keys: dict[str, re.Pattern[str]]


APPS: dict[Platform, App] = {
    Platform.TELEGRAM: App("Telegram", "telegram", {
        "TELEGRAM_BOT_TOKEN": re.compile(r"\d{3,20}:[A-Za-z0-9_-]{20,100}")}),
    Platform.DISCORD: App("Discord", "discord", {
        "DISCORD_BOT_TOKEN": re.compile(r"[A-Za-z0-9_-]{18,40}\.[A-Za-z0-9_-]{4,12}\.[A-Za-z0-9_-]{20,80}")}),
    # Upstream takes several workspaces' tokens with commas between them; a bot is in one.
    Platform.SLACK: App("Slack", "slack_bolt", {
        "SLACK_BOT_TOKEN": re.compile(r"xoxb-[A-Za-z0-9-]{10,250}"),
        "SLACK_APP_TOKEN": re.compile(r"xapp-[A-Za-z0-9-]{10,250}")}),
}

#: A Slack app that reads and writes in direct messages alone, connected without a public address.
_SLACK_APP = {
    "display_information": {"name": "My Eternia agent"},
    "features": {"app_home": {"home_tab_enabled": False, "messages_tab_enabled": True, "messages_tab_read_only_enabled": False},
                 "bot_user": {"display_name": "My Eternia agent", "always_online": True}},
    "oauth_config": {"scopes": {"bot": [
        "chat:write", "files:read", "files:write", "im:history", "im:read", "im:write", "users:read"]}},
    "settings": {"event_subscriptions": {"bot_events": ["message.im"]}, "interactivity": {"is_enabled": True},
                 "org_deploy_enabled": False, "socket_mode_enabled": True, "token_rotation_enabled": False}}
_WHERE = {
    "SLACK_BOT_TOKEN": "https://api.slack.com/apps?new_app=1&manifest_json=" + quote(json.dumps(_SLACK_APP, separators=(",", ":"))),
}


def offered(platform: Platform) -> bool:
    """Whether this Hermes can run a bot there: it came with the app, or may fetch the app's package when a bot needs it."""
    from agent_runtime.install_roots import runs_here, shipped
    from pm.install import lazy_installs_allowed

    # MUTATION: answer yes and test_an_edition_offers_the_apps_it_can_run has Discord where nothing is ever fetched.
    return runs_here(f"plugins.platforms.{platform.value}") and (shipped(APPS[platform].package) or lazy_installs_allowed())


def app_facts(platform: Platform) -> dict[str, Any]:
    from hermes_cli.config import OPTIONAL_ENV_VARS

    def key(name: str) -> dict[str, Any]:
        said = OPTIONAL_ENV_VARS.get(name) or {}
        return {"key": name, "label": said.get("prompt") or name, "about": said.get("description") or "",
                "url": _WHERE.get(name) or said.get("url")}

    return {"platform": platform.value, "label": APPS[platform].label, "keys": [key(name) for name in APPS[platform].keys]}
