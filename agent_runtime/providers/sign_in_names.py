"""What a sign-in is called to anyone but this machine's owner: "Sign-in 1", "Sign-in 2" in its provider's own order.

A pool entry's label is what upstream read of the login, or a name a person typed; for a sign-in the store does not say
which. So a sign-in always reads its neutral name, and a key keeps its name unless it holds an email or is what its own
token says. The provider list, a chat's model picker and a refusal's words use the same names; nothing is picked by them:
a credential is named by its ``id``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

__layer__ = "stores"
__all__ = ["outward_accounts", "outward_names", "outward_visibility", "sign_in_labels", "without_labels"]


def outward_names(entries: Iterable[Any]) -> dict[str, str]:
    """``{entry id: name}`` of one provider's entries, in their order."""
    from agent.credential_pool import AUTH_TYPE_API_KEY, label_from_token

    names, sign_ins, keys = {}, 0, 0
    for entry in entries:
        label = str(entry.label or "")
        if entry.auth_type != AUTH_TYPE_API_KEY:
            sign_ins += 1
            names[entry.id] = f"Sign-in {sign_ins}"
            continue
        keys += 1
        said = label_from_token(entry.access_token, "") if isinstance(entry.access_token, str) else ""
        names[entry.id] = f"Key {keys}" if "@" in label or (said and said == label) else label
    return names


def _entries(provider: str) -> list[Any]:
    from agent.credential_pool import load_pool

    from .credential_source import visible_entries

    return visible_entries(provider, load_pool(provider).entries())


def outward_visibility(payload: dict) -> dict:
    """The provider list (``build_provider_visibility``) under neutral names, a provider's own words in a health message
    masked as a refusal's are."""
    from .provider_refusal import operator_text

    def told(row: dict, names: dict[str, str]) -> dict:
        health = row["health"]
        if health.get("message"):
            health = {**health, "message": operator_text(health["message"])}
        # An entry gone since the list was read has no number here.
        return {**row, "label": names.get(row["id"], "Sign-in"), "health": health}

    providers = []
    for provider in payload["providers"]:
        names = outward_names(_entries(provider["id"]))
        providers.append({**provider, "credentials": [told(row, names) for row in provider["credentials"]]})
    return {**payload, "providers": providers}


def outward_accounts(provider: str, accounts: list[dict]) -> list[dict]:
    """The model picker's account rows under the names the provider list gives the same sign-ins."""
    from agent_runtime.upstream_doors import account_identity_id

    entries, by_account = _entries(provider), {}
    names = outward_names(entries)
    for entry in entries:
        by_account.setdefault(account_identity_id(provider, entry), names[entry.id])
    # A row no entry stands behind has no number of its own here.
    return [{**row, "label": by_account.get(row.get("id"), "Sign-in")} for row in accounts]


def sign_in_labels(provider: str) -> dict[str, str]:
    """``{label: outward name}`` of the entries whose name is not told as it is, for :func:`without_labels`."""
    entries = _entries(provider)
    names = outward_names(entries)
    return {label: names[entry.id] for entry in entries if (label := str(entry.label or "")) and label != names[entry.id]}


def without_labels(text: str, labels: dict[str, str]) -> str:
    """*text* with each of *labels* under its outward name."""
    for label in sorted(labels, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(label)}(?!\w)", labels[label], text)
    return text
