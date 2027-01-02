"""What stays this computer's of an agent it shares with a realm: its profile and settings, and raised budgets.

A pull never writes them over an agent held here (``persona_config_pull``). What the realm has for them is noted beside
what stands here, so that this computer's copy still compares and publishes as the realm has it until the person changes
one here. A placed agent keeps the folders it works in, too, where the realm's choice would put it in another of this
person's (:func:`note_folders`). A new shared agent stands in a profile made for it, marked as the realm's; the realm may call it by another
name, which is translated both ways. The note is per realm, never synced and never published.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.realm_kit import persona_config_baseline_path, persona_kept_here_path
from agent_runtime.store import read_sync_baseline

__layer__ = "stores"
__all__ = ["BUDGET_KEYS", "FOLDER_KEYS", "KEPT_KEYS", "as_the_realm_has_it", "files_as_the_realm_has_them",
           "folders_as_the_realm_has_them", "folders_waiting", "is_the_realms_profile", "lower_budget", "make_realm_profile",
           "name_portrait", "names_here", "names_in_the_realm", "note_folders", "note_own_config_agents",
           "note_what_the_realm_has", "own_config_agents", "profile_here", "shared_agent_uses"]

KEPT_KEYS = frozenset({"hermes_profile", "autonomy", "include_profile_memory", "include_core_context_files",
                       "required_mcp_servers", "chat_lane_restore_toolsets"})
#: Taken from the realm only when lower than what stands here.
BUDGET_KEYS = frozenset({"iteration_budget", "max_wall_seconds", "max_api_calls", "max_total_tokens"})

#: A placed agent's folders: which slots of its workspace, which first, which of their files it reads, since when.
FOLDER_KEYS = ("assigned_slots", "primary_slot", "slot_context_files", "slots_issued_at")

Notes = dict[str, dict[str, dict[str, Any]]]


def _kept_notes(realm_id: str, kind: str = "agents") -> Notes:
    try:
        noted = json.loads(persona_kept_here_path(realm_id).read_text(encoding="utf-8"))[kind]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return noted if isinstance(noted, dict) else {}


def _write_notes(realm_id: str, **changed: Notes) -> None:
    from utils import atomic_json_write

    held = {kind: _kept_notes(realm_id, kind) for kind in ("agents", "own", "placed")}
    atomic_json_write(persona_kept_here_path(realm_id), {"schema_version": 1, **held, **changed}, indent=2, sort_keys=True)


def note_what_the_realm_has(realm_id: str, theirs: Mapping[str, Mapping[str, Any]],
                            mine: Mapping[str, Mapping[str, Any]]) -> None:
    """Note, for each agent of ``theirs``, every kept value that differs from the one that stands here."""

    before = _kept_notes(realm_id)
    after = dict(before)
    for persona_id, body in theirs.items():
        here = mine.get(persona_id) or {}
        after[persona_id] = {key: {"realm": body.get(key), "here": here.get(key)}
                             for key in sorted(KEPT_KEYS | BUDGET_KEYS) if body.get(key) != here.get(key)}
        if not after[persona_id]:
            del after[persona_id]
    if after != before:
        _write_notes(realm_id, agents=after)


def as_the_realm_has_it(persona_id: str, body: dict[str, Any], realm_id: str) -> dict[str, Any]:
    """``body`` with the realm's own value for each kept one nobody changed here since it was noted."""

    seen = name_portrait(body, names_in_the_realm(realm_id))
    for key, note in _kept_notes(realm_id).get(persona_id, {}).items():
        # MUTATION: skip this and test_a_taken_profile_name_is_left_alone reddens.
        if seen.get(key) == note["here"]:
            seen = {name: value for name, value in seen.items() if name != key}
            if note["realm"] is not None:
                seen[key] = note["realm"]
    return seen


def files_as_the_realm_has_them(persona: Any, realm_id: str) -> frozenset[str]:
    """Which of the two file settings the realm has on and this computer keeps off for ``persona``."""

    notes = _kept_notes(realm_id).get(persona.id, {})
    return frozenset(key for key in ("include_profile_memory", "include_core_context_files")
                     if notes.get(key) == {"realm": True, "here": False} and not getattr(persona, key))


def note_own_config_agents(realm_id: str, persona_ids: Iterable[str]) -> None:
    """Note agents of the person's that live in ``config.yaml`` and first reached the realm from here. Once published
    they look the same as one an earlier pull left there, which is why the note is made then."""

    before = _kept_notes(realm_id, "own")
    after = {**before, **{persona_id: {} for persona_id in persona_ids}}
    if after != before:
        _write_notes(realm_id, own=after)


def own_config_agents(realm_id: str) -> frozenset[str]:
    return frozenset(_kept_notes(realm_id, "own"))


def _folders(body: Mapping[str, Any]) -> dict[str, Any]:
    return {key: body[key] for key in FOLDER_KEYS if body.get(key)}


def note_folders(realm_id: str, instance_id: str, theirs: Mapping[str, Any], mine: Mapping[str, Any]) -> None:
    """Note the folders the realm has a placed agent in beside the ones that stand here, where they differ."""

    before = _kept_notes(realm_id, "placed")
    after = {key: note for key, note in before.items() if key != instance_id}
    if _folders(theirs) != _folders(mine):
        after[instance_id] = {"realm": _folders(theirs), "here": _folders(mine)}
    if after != before:
        _write_notes(realm_id, placed=after)


def folders_as_the_realm_has_them(instance_id: str, body: dict[str, Any], realm_id: str) -> dict[str, Any]:
    """``body`` with the realm's folders for the ones kept here, until the person assigns others."""

    note = _kept_notes(realm_id, "placed").get(instance_id)
    # MUTATION: answer ``body`` and test_a_pull_puts_no_agent_in_another_folder reddens.
    if note is None or _folders(body) != note["here"]:
        return body
    return {**{key: value for key, value in body.items() if key not in FOLDER_KEYS}, **note["realm"]}


def folders_waiting(realm_id: str, seats: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The placed agents of ``seats`` (their bodies as they stand here) whose folders wait for the person."""

    noted = _kept_notes(realm_id, "placed")
    return [{"key": key, "slots": note["realm"].get("assigned_slots", [])} for key, note in sorted(noted.items())
            if key in seats and _folders(seats[key]) == note["here"]]


def lower_budget(theirs: Any, mine: Any) -> bool:
    return theirs is not None and (mine is None or theirs < mine)


# --- profiles ----------------------------------------------------------------


def _profile_token(profile: Any) -> str | None:
    from hermes_cli.profiles import normalize_profile_name

    try:
        return roots.safe_path_token(normalize_profile_name(profile)) if isinstance(profile, str) and profile else None
    except ValueError:
        return None


def names_in_the_realm(realm_id: str) -> dict[str, str]:
    """``{profile here: what the realm calls it}``, the differing ones only."""

    pairs = [note.get("hermes_profile") or {} for note in _kept_notes(realm_id).values()]
    named = {_profile_token(pair.get("here")): _profile_token(pair.get("realm")) for pair in pairs}
    return {here: theirs for here, theirs in named.items() if here and theirs and here != theirs}


def names_here(realm_id: str) -> dict[str, str]:
    """``{what the realm calls it: profile here}``; one the realm made here comes before one of the person's."""

    pairs = sorted(names_in_the_realm(realm_id).items(), key=lambda pair: is_the_realms_profile(realm_id, pair[0]))
    return {theirs: here for here, theirs in pairs}


def profile_here(realm_id: str, token: str) -> str:
    return names_here(realm_id).get(token, token)


def name_portrait(body: dict[str, Any], names: Mapping[str, str]) -> dict[str, Any]:
    """``body`` with the profile its portrait lies in called as ``names`` says."""

    choice = body.get("character_assignment")
    portrait = choice.get("portrait") if isinstance(choice, dict) else None
    named = names.get(portrait.get("profile")) if isinstance(portrait, dict) else None
    if named is None:
        return body
    return {**body, "character_assignment": {**choice, "portrait": {**portrait, "profile": named}}}


def _mark(realm_id: str) -> str:
    return f"realm:{realm_id}"


def is_the_realms_profile(realm_id: str, token: str) -> bool:
    """Whether the profile was made here for an agent of this realm; never one of the person's own."""

    from agent_runtime.agent_readiness import profile_home_for_token
    from agent_runtime.agents import AGENT_OWNER_FILE

    home = profile_home_for_token(token)
    if home is None or home.is_symlink():
        return False
    try:
        return (home / AGENT_OWNER_FILE).read_text(encoding="utf-8") == _mark(realm_id)
    except (OSError, UnicodeDecodeError):
        return False


def _used_by(persona_id: str | None) -> set[str | None]:
    """The profiles the agents here run in, ``persona_id``'s aside."""

    from agent_runtime.agents import persona_profiles

    return {_profile_token(profile) for owner, profile in persona_profiles().items() if owner != persona_id}


def shared_agent_uses(realm_id: str, token: str) -> bool:
    """Whether an agent this computer shares with the realm runs in the profile."""

    from agent_runtime.agents import persona_profiles
    from agent_runtime.install_roots import active_profile_name

    shared: Iterable[str] = read_sync_baseline(persona_config_baseline_path(realm_id))
    profiles = persona_profiles()
    ambient = active_profile_name() or "default"  # where an agent bound to none keeps its files
    return any(_profile_token(profiles[persona_id] or ambient) == token for persona_id in shared if persona_id in profiles)


def make_realm_profile(realm_id: str, persona_id: str, asked: Any, soul: bytes | None) -> str:
    """The profile a new shared agent runs in: its own, under the realm's name when that is free here."""

    from agent_runtime.agent_lifecycle import create_agent_profile, free_profile_name
    from agent_runtime.agents import shipped_profile_tokens

    token = _profile_token(asked) or _profile_token(persona_id) or "shared-agent"
    used = _used_by(persona_id)
    # A pull that stopped half way left the profile it had made.
    if is_the_realms_profile(realm_id, here := profile_here(realm_id, token)) and here not in used:
        return here
    slug = re.sub(r"[^a-z0-9_-]+", "-", token.lower()).strip("-_")[:48] or "shared-agent"
    # MUTATION: take ``token`` whatever stands there and test_a_taken_profile_name_is_left_alone reddens.
    name = free_profile_name(f"{slug}-shared" if slug in used | shipped_profile_tokens() else slug)
    text = None if soul is None else soul.decode("utf-8")
    home: Path = create_agent_profile(name, owner=_mark(realm_id), config={}, soul=text)
    if soul is None:  # the creator's own stand-in would go out as this person's change
        (home / "SOUL.md").unlink(missing_ok=True)
    return home.name
