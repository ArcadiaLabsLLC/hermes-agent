"""``hermes config set|unset`` of an address, a key or a provider, and ``hermes config edit``: which invocations ask the person.

An agent's command that changes where its models are asked, or with which key, asks like one that changes its approval
rules. A theme, a toolset or a model's name does not.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

__layer__ = "stores"

CONFIG_ADDRESS_DESCRIPTION = "hermes config set of a model's address, key or provider"
_SET = r'[ \t]+(?:set|unset)\b'
_POLICY_KEYS = r'(?:approvals'
_KEYS = (
    r'(?:(?:providers|custom_providers|fallback[\w-]*+)(?:\.[\w.:-]++)?'
    r'|(?:model|delegation|auxiliary\.[\w-]++|curator\.auxiliary)\.provider'
    r'|(?:[\w:-]++\.)++(?:base_url|api_key|key_env|api_key_env|key_cmd|ssl_verify|ssl_ca_cert)'
    r'|\w+?(?:_api_key|_base_url|_portal_url|_token|_secret)'
    r'|(?:https?|all|no)_proxy|ssl_cert_file)(?![\w.-])')


def config_address_rule(policy_rule: str) -> tuple[str, str]:
    """``(pattern, description)``, from upstream's own rule for the approval keys (``approval.detection.config_set``): the
    invocation as it reads one, its options possessive, with other keys."""
    invocation, _set, rest = policy_rule.partition(_SET)
    options, _keys, _end = rest.partition(_POLICY_KEYS)
    if not options:
        raise ValueError("approval.detection.config_set reads differently now: config_address needs a new look")
    # MUTATION: leave this rule out of approval/detection/patterns.py and no case of test_config_address_asks asks.
    return invocation + rf'[ \t]+(?:edit\b|(?:set|unset)\b{options}{_KEYS})', CONFIG_ADDRESS_DESCRIPTION


def fold_shared_settings(command: str) -> str:
    """*command* with ``config.yaml`` and ``.env`` of the homes that every agent's keys are read from spelled ``~/.hermes/...``,
    after a ``cd`` into that home too, so that upstream's rules for the bound agent's own hold for them."""
    from approval.detection import home_fold

    for home in _shared_homes():
        for path in home_fold._home_spellings([str(home)], command):
            if (inside := home_fold._home_prefix_fold_regex(path)) is None or (bare := home_fold._bare_home_fold_regex(path)) is None:
                continue
            # MUTATION: leave this out and an edit in place of a shared home's settings does not ask; the next line, one after ``cd``.
            command = home_fold._fold_matches(inside, command, lambda found: "~/.hermes" + tail if (
                tail := re.sub(r"[/\\]+(?:\.[/\\]+)*", "/", found["tail"])) in ("/config.yaml", "/.env") else found[0])
            if gone_there := re.search(r"\bcd\s+(?:--\s+)?[\"']?" + bare.pattern, command):
                command = command[:gone_there.end()] + re.sub(
                    r"(?<=[\s\"'>])(?:\./)?(config\.yaml|\.env)\b", r"~/.hermes/\1", command[gone_there.end():])
    return command


def is_shared_settings(paths: Iterable[str | Path]) -> bool:
    """Whether one of *paths* is a shared home's ``config.yaml``. The file tools leave the bound agent's own alone, and every
    home's ``.env``, themselves."""
    return any(path.name.lower() == "config.yaml" and path.parent in _shared_homes() for path in (Path(asked).resolve() for asked in paths))


def _shared_homes() -> set[Path]:
    """The account folder and Connections' home, as written and resolved, without the one that is the bound agent's own."""
    from agent_runtime.providers.homes import connections_home
    from hermes_constants import get_default_hermes_root, get_hermes_home

    root, own = get_default_hermes_root(), get_hermes_home().resolve()
    connections = connections_home(root)
    homes = {spelled / place for spelled in (root, root.resolve()) for place in ("", *((f"profiles/{connections.name}",) if connections else ()))}
    return {home for home in homes if home.resolve() != own}
