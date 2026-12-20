"""Which model an agent runs on: the plain value one tier of the model cascade names."""

from __future__ import annotations

from dataclasses import dataclass

__layer__ = "models"

__all__ = ["ModelChoice"]


@dataclass(frozen=True, slots=True)
class ModelChoice:
    """Which model, through which provider, spoken how: what one tier of the model cascade names
    (an agent's profile, an instance override, the turn's folded answer). ``None`` = that tier names none."""

    provider: str | None = None
    model: str | None = None
    api_mode: str | None = None
