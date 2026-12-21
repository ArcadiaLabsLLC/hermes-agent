"""Which Hermes profile each persona is actually bound to, and which side decided.

``ensure_persisted_personas`` resolves ``{**catalog, **stored}``: the STORE record
wins wholesale, so editing ``config.yaml`` alone is inert. :func:`resolve_effective_binding`
is the single statement of that rule and :func:`binding_index` makes a config/store
disagreement visible (the agent list row and the doctor read it).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_runtime.vocabulary import optional_text

__layer__ = "lanes"

#: Which side won the effective binding.
BINDING_SOURCE_STORE = "store"
BINDING_SOURCE_CONFIG = "config"
BINDING_SOURCE_UNBOUND = "unbound"


@dataclass(frozen=True, slots=True)
class EffectiveBinding:
    """Which Hermes profile a persona is ACTUALLY bound to, and who decided."""

    persona_id: str
    config_profile: str | None
    store_profile: str | None
    config_declared: bool
    store_row_present: bool
    effective_profile: str | None
    source: str
    diverged: bool

    def as_row(self) -> dict[str, Any]:
        return {
            "persona_id": self.persona_id,
            "config_profile": self.config_profile,
            "store_profile": self.store_profile,
            "config_declared": self.config_declared,
            "store_row_present": self.store_row_present,
            "effective_profile": self.effective_profile,
            "binding_source": self.source,
            "binding_diverged": self.diverged,
        }


def resolve_effective_binding(
    persona_id: str,
    *,
    config_profile: str | None,
    store_profile: str | None,
    config_declared: bool,
    store_row_present: bool,
) -> EffectiveBinding:
    """PURE: resolve ``(config says X, store says Y) -> effective binding``.

    A stored record wins **wholesale**, not per field: a persisted row with an EMPTY
    ``hermes_profile`` still beats a config that names one (the persona then inherits
    the active Harness profile), which is why ``store_row_present`` is its own input.
    ``diverged`` needs BOTH sides to hold an opinion: a store-only persona is simply
    store-owned, not a disagreement.
    """

    config_value = optional_text(config_profile)
    if store_row_present:
        store_value = optional_text(store_profile)
        effective, source = store_value, BINDING_SOURCE_STORE
        diverged = bool(config_declared) and config_value != store_value
    else:
        store_value, effective, diverged = None, config_value, False
        source = BINDING_SOURCE_CONFIG if config_value else BINDING_SOURCE_UNBOUND
    return EffectiveBinding(
        persona_id=str(persona_id),
        config_profile=config_value,
        store_profile=store_value,
        config_declared=bool(config_declared),
        store_row_present=bool(store_row_present),
        effective_profile=effective,
        source=source,
        diverged=diverged,
    )


def binding_index(cfg=None) -> dict[str, EffectiveBinding]:
    """Every persona id the runtime can resolve → its effective binding.

    Reads the config catalog (``persona_records_from_config``, supervisor head-profile
    override included) and the persisted agent store once each. A read failure is NOT
    swallowed: an empty index and a failed read look the same, and "no divergences"
    would then be a lie. Callers that can degrade catch it themselves.
    """

    from agent_runtime.runtime_config import load_agent_runtime_config, persona_records_from_config
    from agent_runtime.agents.identity.agent_store import AgentStore

    cfg = cfg or load_agent_runtime_config()
    config_rows = {persona.id: persona for persona in persona_records_from_config(cfg)}
    store_rows = {persona.id: persona for persona in AgentStore().list_all()}
    return {
        persona_id: _binding_for(persona_id, config_rows.get(persona_id), store_rows.get(persona_id))
        for persona_id in sorted({*config_rows, *store_rows})
    }


def _binding_for(persona_id: str, config_row: Any, store_row: Any) -> EffectiveBinding:
    return resolve_effective_binding(
        persona_id,
        config_profile=getattr(config_row, "hermes_profile", None),
        store_profile=getattr(store_row, "hermes_profile", None),
        config_declared=config_row is not None,
        store_row_present=store_row is not None,
    )


__all__ = [
    "BINDING_SOURCE_CONFIG",
    "BINDING_SOURCE_STORE",
    "BINDING_SOURCE_UNBOUND",
    "EffectiveBinding",
    "binding_index",
    "resolve_effective_binding",
]
