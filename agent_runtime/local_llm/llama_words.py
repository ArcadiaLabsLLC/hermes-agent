"""The words the local-llm modules share: the provider id and its display name, the floor-exemption turn marker,
the contract schemas and the router alias of a saved model."""

__layer__ = "policy"

PROVIDER_ID = "llamacpp"
# "Hermes" alone names upstream (owner naming ruling 2026-09-29); this is the fork's.
DISPLAY_NAME = "Eternia Harness local llama"
# The ``requested_provider`` a managed local turn is built with. The two sub-64K floor
# exemption seams (``agent/agent_init.py``, ``agent/conversation_compression.py``) read this
# name, never a copy of its value; it is a turn marker, never a provider id a client sees.
FLOOR_EXEMPTION_REQUESTED_PROVIDER = "local-llama-hermes"
SCHEMA = "hermes.local_llama/v1"
SETUP_SCHEMA = "hermes.local_llama.setup/v1"
MODEL_ALIAS_PREFIX = "hermes-local-"


def is_local_llama_provider(provider) -> bool:
    """The one chokepoint for "is this persona on the managed local model": ``PROVIDER_ID`` (``llamacpp``)."""
    return provider == PROVIDER_ID


def model_alias(model_id: str) -> str:
    return MODEL_ALIAS_PREFIX + model_id


def saved_model_id(model: str) -> str:
    """The saved model a chat's or an agent's ``model`` names: its id, or its router alias."""
    return str(model).removeprefix(MODEL_ALIAS_PREFIX)
