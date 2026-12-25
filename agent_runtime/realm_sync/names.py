"""The names of what a status read talks about: an unpublished change and a pull's account name things by id only."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from agent_runtime.install_roots import roots

from .held_documents import DOCUMENT_FAMILIES, document_label

__layer__ = "stores"
__all__ = ["names_told"]


def names_told(*told: Any) -> dict[str, str]:
    """``{id: name}`` for each id in *told* that something on this computer has: a workspace, an agent, its definition
    or its canvas, a map, a prefab or a monitor recipe. What is gone from here has no name and is left out."""

    said = {text for value in told for text in _texts(value)}
    known = {**_documents(said), **_agents(), **_workspaces()}
    return {key: known[key] for key in sorted(said) if known.get(key)}


def _texts(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _texts(item)


def _workspaces() -> dict[str, str]:
    from agent_runtime.store import WorkspaceStore

    readable, _unreadable = WorkspaceStore().scan_all()
    return {key: item.name for item in readable for key in (item.id, roots.safe_path_token(item.id))}


def _agents() -> dict[str, str]:
    """An agent on a desk before its definition, where one id were to name both."""

    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.realm_families import graph_id_for_owner

    names = {persona.id: persona.display_name for persona in AgentStore().list_all()}
    for agent in PersonaInstanceStore().scan_all().instances:
        name = agent.display_name or names.get(agent.persona_id, "")
        names.update({agent.id: name, graph_id_for_owner(agent.id): name})
    return names


def _documents(said: set[str]) -> dict[str, str]:
    from agent_runtime.realm_kit import DocumentStore

    names: dict[str, str] = {}
    for kind, family_of in DOCUMENT_FAMILIES.items():
        if kind == "level":  # it is its workspace's, and has that name
            continue
        store = DocumentStore(family_of())
        for token in said.intersection(store.list_tokens()):
            name = document_label(store.read(token), token)
            if name != token.rpartition("/")[2]:
                names[token] = name
    return names
