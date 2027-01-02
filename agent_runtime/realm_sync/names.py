"""The names of what a status read talks about: an unpublished change, a hold and a pull's account name things by id."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from agent_runtime.install_roots import roots

from .held_documents import DOCUMENT_FAMILIES, document_label

if TYPE_CHECKING:
    from agent_runtime.store import RealmStore, WorkspaceStore

__layer__ = "stores"
__all__ = ["names_told"]


def names_told(*told: Any) -> dict[str, str]:
    """``{id: name}`` for each id in *told* that something on this computer has: a workspace, an agent, its definition
    or its canvas, a map, a prefab, a monitor recipe or a realm. An id inside a longer key (``workspace:<id>``,
    ``<workspace>:actor:<id>``, ``<id>.json``) is named by itself. What is gone from here has no name and is left out."""

    said = {key for value in told for text in _strings_in(value) for key in _ids_in(text)}
    known = {**_documents(said), **_realms(), **_agents(), **_workspaces()}
    return {key: known[key] for key in sorted(said) if known.get(key)}


def _strings_in(value: Any) -> Iterator[str]:
    match value:
        case str():
            yield value
        case dict():
            yield from _strings_in(list(value.values()))
        case list():
            for item in value:
                yield from _strings_in(item)


def _ids_in(text: str) -> set[str]:
    # MUTATION: answer ``{text}`` and test_a_status_names_what_it_tells_by_id reddens.
    return {text, *text.removesuffix(".json").split(":")}


def _workspaces() -> dict[str, str]:
    from agent_runtime.store import WorkspaceStore

    return _names_in(WorkspaceStore())


def _realms() -> dict[str, str]:
    from agent_runtime.store import RealmStore

    return _names_in(RealmStore())


def _names_in(store: RealmStore | WorkspaceStore) -> dict[str, str]:
    """Each record's name, under its id and under the name of its file."""

    readable, _unreadable = store.scan_all()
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
