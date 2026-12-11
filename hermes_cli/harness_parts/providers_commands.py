"""``hermes harness providers``: the provider list (``agent_runtime.providers``' door) as JSON or a table."""

from __future__ import annotations

from agent_runtime.vocabulary import emit_json
from agent_runtime.providers import build_provider_visibility

__layer__ = "lanes"
__all__ = ["_cmd_providers"]


def _cmd_providers(args) -> int:
    """``hermes harness providers [--json]``: the provider list, as JSON or a human table."""
    payload = build_provider_visibility()
    if getattr(args, "json", False):
        print(emit_json(payload))
        return 0
    if not payload["providers"]:
        print("No credential pools configured.")
        return 0
    for provider in payload["providers"]:
        print(f"{provider['id']} ({len(provider['credentials'])} credentials):")
        for credential in provider["credentials"]:
            health = credential["health"]
            tag = "" if health["state"] == "healthy" else f"  [{health['state']}]"
            marker = " ←" if credential["selected"] else ""
            print(
                f"  #{credential['index']}  {credential['label']:<20} "
                f"{credential['auth_type']:<7} {credential['source']}{tag}{marker}"
            )
    return 0
