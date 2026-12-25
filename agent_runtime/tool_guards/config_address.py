"""``hermes config set|unset`` of an address, a key or a provider, and ``hermes config edit``: which invocations ask the person.

An agent's command that changes where its models are asked, or with which key, asks like one that changes its approval
rules. A theme, a toolset or a model's name does not.
"""
from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

from agent_runtime.tool_guards.settings_reading import changes_read

__layer__ = "models"

_WORD = re.compile(r"""'[^'\n]*'|"[^"\n]*"|(?:\\.|[^\s'"`;|&<>()\\])+""")
_CD = re.compile(rf"\bcd\s+(?:--\s+)?({_WORD.pattern})")
_A_SETTING = re.compile(r"config\.yaml|\.env")
_SETTINGS = re.compile(r"(?:^|[=\"'])~/\.hermes/+(?:\./+)*(?:config\.yaml|\.env)\b")
_SETTINGS_HERE = re.compile(r"(?<=[\s\"'>=])(?:\./)?(config\.yaml|\.env)\b")
CONFIG_ADDRESS_DESCRIPTION = "hermes config set of a model's address, key or provider"
_SET = r'[ \t]+(?:set|unset)\b'
_POLICY_KEYS = r'(?:approvals'
# How upstream spells an address and a key (``hermes_cli.config_providers``, ``config_model_section``).
_NAMES = r'(?:base_?url|api_?base|(?:api_?)?key_?env|api_?key|key_cmd)'
_KEYS = (
    r'(?:(?:providers|custom_providers|fallback[\w-]*+)(?:\.[\w.:-]++)?'
    r'|(?:model|delegation|auxiliary\.[\w-]++|curator\.auxiliary)\.provider'
    rf'|(?:[\w:-]++\.)*+(?:{_NAMES}|ssl_verify|ssl_ca_cert)|provider'
    r'|\w+?(?:_api_key|_base_url|_portal_url|_token|_secret)'
    r'|(?:https?|all|no)_proxy|ssl_cert_file)(?![\w.-])')
_FLAGS = r'(?:(?:(?:-p|--profile)[ \t]+[^\s]++|--?[\w-]*+(?:=[^\s]++)?|(?:\d*+|&)[<>]++&?[ \t]*+[^\s]++)[ \t]+)*+'
# Names that hold a whole setup, an address, key or provider in it. Setting one asks, unless to one plain word, a model's name:
# a value that is put together (``"$X"``) or long is not searched for what it may say.
_SETUPS = (r'(?:model|(?:model_aliases|model\.aliases|auxiliary|curator|delegation|moa)(?:\.[\w.:-]*+)?'
           r'|(?:tts|stt|image_gen|video_gen)(?:\.[\w:-]++)?)(?=["\']?[ \t])')
_ONE_WORD = r'(?:(?P<shut>["\']?)[\w@/~][\w./:@-]*+(?P=shut)(?=[\s;|&)<>]|$))'
# Under any other name a block is searched to its end, and past it: where a quote closes is not known for sure here.
_SETS = (rf'{_SETUPS}["\']?[ \t]+{_FLAGS}(?!{_ONE_WORD}|$)'
         rf'|[\w.:-]++["\']?[ \t]+{_FLAGS}["\']?\s*[\[{{](?s:.*?)\b(?:{_NAMES}|url|api|provider)["\']?\s*:'
         r'|[^\s"\'$`{]*+(?:[$`{]|(?<=[\w.])["\'](?=[^\s;|&)]))')  # a name that is put together, or only known when it runs


def config_address_rule(policy_rule: str) -> tuple[str, str]:
    """``(pattern, description)``, from upstream's own rule for the approval keys (``approval.detection.config_set``): the
    invocation as it reads one, its options possessive, with other keys."""
    invocation, _set, rest = policy_rule.partition(_SET)
    options, _keys, _end = rest.partition(_POLICY_KEYS)
    if not options:
        raise ValueError("approval.detection.config_set reads differently now: config_address needs a new look")
    # MUTATION: leave this rule out of approval/detection/patterns.py and no case of test_config_address_asks asks.
    return invocation + rf'[ \t]+(?:edit\b|(?:set|unset)\b{options}{_KEYS}|set\b{options}(?:{_SETS}))', CONFIG_ADDRESS_DESCRIPTION


def fold_shared_settings(command: str, fold: Callable[[str], str]) -> str:
    """*command* with ``config.yaml`` and ``.env`` of the homes that every agent's keys are read from spelled ``~/.hermes/...``,
    after a ``cd`` into that home too, so that upstream's rules for the bound agent's own hold for them. *fold* is upstream's
    for the bound home, in every spelling a shell has."""
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override

    # MUTATION: leave this out and test_however_it_is_started goes unasked.
    read = "".join(f"{change} ;\n" for change in changes_read(command, _shared_homes(), _folders))
    for home in _shared_homes() if _A_SETTING.search(command) else ():
        bound = set_hermes_home_override(str(home))
        try:
            # MUTATION: leave this out and an edit in place of a shared home's settings does not ask.
            command = _WORD.sub(lambda word: folded if _A_SETTING.search(word[0]) and _SETTINGS.search(folded := fold(word[0])) else word[0], command)
            gone_there = next((cd for cd in _CD.finditer(command) if fold(cd[1].strip("\"'")).rstrip("/") == "~/.hermes"), None)
        finally:
            reset_hermes_home_override(bound)
        if gone_there:  # MUTATION: leave this out and ``cd`` there, then an edit in place, does not ask.
            command = command[:gone_there.end()] + _SETTINGS_HERE.sub(r"~/.hermes/\1", command[gone_there.end():])
    return read + command  # in front: a quote that the command leaves open would hide them


def _folders() -> list[str]:
    """Where the agent's terminal may stand: where its last ``cd`` left it and where it starts, else where this process does."""
    from agent.runtime_cwd import scope_terminal_cwd
    from approval.context import get_current_session_key

    terminal = sys.modules.get("tools.terminal_tool")  # not loaded: no terminal ran yet
    last = terminal.get_session_cwd(get_current_session_key()) if terminal else None
    return [folder for folder in (last, scope_terminal_cwd()) if folder] or [_here()]


def _here() -> str:
    try:
        return os.getcwd()
    except OSError:  # the folder was removed under this process
        return os.sep


def is_shared_settings(paths: Iterable[str | Path]) -> bool:
    """Whether one of *paths* is a shared home's ``config.yaml``. The file tools leave the bound agent's own alone, and every
    home's ``.env``, themselves."""
    return any(path.name.lower() == "config.yaml" and path.parent in _shared_homes() for path in (Path(asked).resolve() for asked in paths))


def _shared_homes() -> set[Path]:
    """The account folder and the profile in it where Eternia's Connections saves, as written and resolved."""
    from agent_runtime.install_roots import get_hermes_head_home
    from hermes_constants import get_default_hermes_root

    root, head = get_default_hermes_root(), get_hermes_head_home()
    homes = [root, *([head, root / "profiles" / head.name] if head.resolve().parent == root.resolve() / "profiles" else [])]
    return {spelled for home in homes for spelled in (home, home.resolve())}
