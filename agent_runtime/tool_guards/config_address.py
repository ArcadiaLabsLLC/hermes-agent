"""``hermes config set|unset`` of an address, a key or a provider, and ``hermes config edit``: which invocations ask the person.

An agent's command that changes where its models are asked, or with which key, asks like one that changes its approval
rules. A theme, a toolset or a model's name does not.
"""
from __future__ import annotations

__layer__ = "models"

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
