"""The bounded provider/model identity from one model execution, and the model an agent is set to run on."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypedDict

from agent_runtime.vocabulary import has_secret_value
from agent_runtime.vocabulary import safe_text

__layer__ = "models"

ACTIVE_MODEL_ROUTE = "active_model_route"
MODEL_ROUTE = "model_route"


class ModelRoute(TypedDict):
    provider: str
    model: str


@dataclass(frozen=True, slots=True)
class ModelChoice:
    """Which model, through which provider, spoken how: what one tier of the model cascade names
    (an agent's profile, an instance override, the turn's folded answer). ``None`` = that tier names none."""

    provider: str | None = None
    model: str | None = None
    api_mode: str | None = None


def execution_model_route(provider: object, model: object) -> ModelRoute | None:
    if not isinstance(provider, str) or not isinstance(model, str):
        return None
    provider = safe_text(provider, limit=120)
    model = safe_text(model, limit=200)
    if not provider or not model or has_secret_value(provider) or has_secret_value(model):
        return None
    return {"provider": provider, "model": model}


def read_model_route(value: object) -> ModelRoute | None:
    if not isinstance(value, dict):
        return None
    return execution_model_route(value.get("provider"), value.get("model"))
