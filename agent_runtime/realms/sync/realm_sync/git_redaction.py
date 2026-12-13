"""What realm sync's git output may say: credential ``-c`` values scrubbed, then secrets and home paths redacted.

A git step's stderr reaches a refusal's ``safe_details`` (and a receipt) only through these two:
:func:`_scrub_config_values` removes each ``-c`` pair's value (an Authorization header), :func:`_redact_text`
masks secret assignments and this install's home and config paths and keeps the last 800 characters.
"""

from __future__ import annotations

from collections.abc import Sequence

from hermes_constants import get_config_path, get_hermes_home

from agent_runtime.vocabulary import SECRET_ASSIGNMENT_RE

__layer__ = "stores"
__all__ = ["_redact_text", "_scrub_config_values"]


def _scrub_config_values(text: str, extra_config: Sequence[str] | None) -> str:
    scrubbed = text or ""
    for pair in extra_config or []:
        _key, _sep, value = str(pair).partition("=")
        if value.strip():
            scrubbed = scrubbed.replace(value, "[redacted]")
    return scrubbed


def _redact_text(text: str) -> str:
    redacted = SECRET_ASSIGNMENT_RE.sub(lambda match: f"{match.group(1)}=[redacted]", text or "")
    home = str(get_hermes_home())
    config = str(get_config_path())
    redacted = redacted.replace(home, "<HERMES_HOME>").replace(config, "<CONFIG>")
    return redacted[-800:]
