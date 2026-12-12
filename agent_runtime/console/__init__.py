"""The Mission Control runtime strip, draft suggestions, one-shot text summaries, the diagnostics census (the harness doctor) and Eternia's app functions as agent tools.

The door of the fork feature ``console``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders so far:

- ``hud/``: the Mission Control runtime strip (the situational HUD, capability and ambient blocks).

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_age_phrase": "agent_runtime.console.hud.hud",
    "_board_digest_for_workspace": "agent_runtime.console.hud.ambient",
    "ambient": "agent_runtime.console.hud.ambient",
    "capability_account": "agent_runtime.console.hud.capability_account",
    "capability_block_for_persona": "agent_runtime.console.hud.capability_account",
    "CAPABILITY_HUD_KEY": "agent_runtime.console.hud.fields",
    "HUD_FIELDS": "agent_runtime.console.hud.fields",
    "installs_block": "agent_runtime.console.hud.ambient",
    "is_volatile_hud_key": "agent_runtime.console.hud.fields",
    "lane_workspace_for_instance": "agent_runtime.console.hud.ambient",
    "render_capability_block": "agent_runtime.console.hud.capability",
    "render_situational_hud_block": "agent_runtime.console.hud.hud",
    "resolve_capability_block": "agent_runtime.console.hud.capability",
    "resolve_situational_hud": "agent_runtime.console.hud.hud",
    "SITUATIONAL_HUD_CAPABILITY_CAP": "agent_runtime.console.hud.fields",
    "situational_hud_for_instance": "agent_runtime.console.hud.ambient",
    "situational_hud_revision": "agent_runtime.console.hud.fields",
    "SITUATIONAL_HUD_ROSTER_CAP": "agent_runtime.console.hud.fields",
    "stable_hud_fields": "agent_runtime.console.hud.fields",
    "with_tool_surface": "agent_runtime.console.hud.capability",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
