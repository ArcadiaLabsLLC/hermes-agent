"""Google Vertex is asked about only where somebody set it up.

To see whether it is, upstream's model picker imports its adapter, and with it Google's sign-in library and
``cryptography``: 10 MB for a provider most people never name. What upstream goes by is a key file that exists or a
project that is named, and both can be looked at without the library.
"""

from __future__ import annotations

import functools
import os
import sys
from typing import Any

__layer__ = "stores"
__all__ = ["ask_vertex_only_where_it_is_named"]

_KEY_FILES = ("VERTEX_CREDENTIALS_PATH", "GOOGLE_APPLICATION_CREDENTIALS")


def ask_vertex_only_where_it_is_named(picker: Any) -> None:
    """``picker``: ``hermes_cli.model_switch_providers``, once it is whole."""
    ask = picker._overlay_has_env_creds
    if hasattr(ask, "__wrapped__"):
        return

    @functools.wraps(ask)
    def asks(pid, hermes_slug, overlay, read_env):
        # Once the adapter is loaded, asking it costs nothing.
        if overlay.auth_type == "vertex" and "agent.vertex_adapter" not in sys.modules and not _may_be_named():
            return False
        return ask(pid, hermes_slug, overlay, read_env)

    picker._overlay_has_env_creds = asks


def _may_be_named() -> bool:
    """``agent.vertex_adapter.has_vertex_credentials``, by the same settings in the same order. True too when they do
    not read: upstream is asked then."""
    # MUTATION: leave one setting out and test_vertex_is_found_by_each_setting names it.
    from agent.secret_scope import get_secret
    from hermes_cli.config import load_config

    try:
        if any((path := get_secret(name)) and os.path.exists(path) for name in _KEY_FILES):
            return True
        if (get_secret("VERTEX_PROJECT_ID") or "").strip():
            return True
        section = load_config().get("vertex")
        return isinstance(section, dict) and bool(str(section.get("project_id") or "").strip())
    except Exception:
        return True
