"""Which model an agent runs on: the plain value one tier of the model cascade names."""

from __future__ import annotations

from dataclasses import dataclass

__layer__ = "models"

__all__ = ["MODEL_SELECTION_KEYS", "ModelChoice"]

#: The ``model:`` block keys that make one model pick: which model, through which provider and endpoint, spoken
#: how. Never a credential key: a copy carries these, "use the default" clears them.
MODEL_SELECTION_KEYS: tuple[str, ...] = ("default", "provider", "base_url", "api_mode")


@dataclass(frozen=True, slots=True)
class ModelChoice:
    """Which model, through which provider, spoken how: what one tier of the model cascade names
    (an agent's profile, an instance override, the turn's folded answer). ``None`` = that tier names none."""

    provider: str | None = None
    model: str | None = None
    api_mode: str | None = None
