"""What a persona's binding resolves to: its files, and the realm artifacts a rebind moves.

Read-only. :func:`binding_files` reports the files a binding loads, with existence;
:func:`persona_realm_artifacts` measures what each realm publishes for the persona;
:func:`measured_artifact_delta` and :func:`projected_artifact_delta` turn that into
the ``agent set-profile`` confirmation's per-realm "disappears / appears" lists.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.install_roots import paths
from agent_runtime.vocabulary import AgentPersona

__layer__ = "lanes"

_CORE_CONTEXT_NAMES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")


def binding_files(persona: AgentPersona) -> dict[str, Any]:
    """The files a persona's binding resolves to, with existence, not guesses.

    ``profile_memory`` / ``core_context`` are only reported when the persona opts into
    them (``include_profile_memory`` / ``include_core_context_files``) — reporting a
    path the runtime will never load would be a fake affordance.
    """

    from agent_runtime.agents.profiles.profile_context import resolve_persona_profile
    from agent_runtime.prompt_sources import resolve_persona_system_prompt_path

    binding = resolve_persona_profile(persona)
    home = binding.profile_home
    files: dict[str, Any] = {
        "hermes_profile": binding.hermes_profile,
        "profile_home": _path_text(home),
        "readiness": binding.readiness,
        "system_prompt": _file_entry(resolve_persona_system_prompt_path(persona)),
        "soul_overlay": _file_entry(_profile_relative(home, persona.soul_overlay_path)),
        "profile_memory": (
            _file_entry(home / "memories" / "MEMORY.md")
            if persona.include_profile_memory and home is not None
            else None
        ),
    }
    if persona.include_core_context_files and home is not None:
        files["core_context"] = [_file_entry(home / name) for name in _CORE_CONTEXT_NAMES]
    return files


def persona_realm_artifacts(persona_id: str) -> list[dict[str, Any]]:
    """Per realm, the profile-file artifacts this persona currently publishes.

    Read-only consumption of ``realm_sync.resolve_realm_sync_artifacts`` (the single
    authority for "what does this realm publish"); a realm that fails to resolve is
    reported with its error, never silently dropped. Selection is on the artifact's
    EXPLICIT ``persona_id`` attribution, never on a path substring: the publish grammar
    moved once (to ``store/profile_files/<profile>/<destination>``) and a substring
    match turned this confirmation blank on both the dry run and the apply.
    """

    from agent_runtime.realm_sync import resolve_realm_sync_artifacts
    from agent_runtime.store import RealmStore

    try:
        catalog = RealmStore().list_all(include_archived=False)
    except Exception as exc:  # a broken realm store must not block a rebind
        return [{"realm_id": None, "error": one_line_text(exc)}]
    realms: list[dict[str, Any]] = []
    for realm in catalog:
        row = _realm_artifacts_row(realm, persona_id, resolve_realm_sync_artifacts)
        if row is not None:
            realms.append(row)
    return realms


def _realm_artifacts_row(realm: Any, persona_id: str, resolve: Any) -> dict[str, Any] | None:
    """One realm's row: its error, its artifacts for ``persona_id``, or None when it has none."""

    name = getattr(realm, "name", None)
    try:
        artifacts = resolve(realm.id)
    except Exception as exc:  # report, never swallow
        return {"realm_id": realm.id, "name": name, "error": one_line_text(exc)}
    entries = [
        {"kind": artifact.kind, "relative_path": artifact.relative_path, "source": _path_text(artifact.source)}
        for artifact in artifacts
        if getattr(artifact, "persona_id", None) == persona_id
    ]
    if not entries:
        return None
    return {"realm_id": realm.id, "name": name, "artifacts": sorted(entries, key=lambda entry: entry["relative_path"])}


def measured_artifact_delta(
    before: list[dict[str, Any]],
    after: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """MEASURED delta: per realm, which relative paths disappeared / appeared."""

    by_realm: dict[str | None, dict[str, Any]] = {}
    for side, rows in (("before", before), ("after", after)):
        for row in rows:
            entry = by_realm.setdefault(
                row.get("realm_id"),
                {"realm_id": row.get("realm_id"), "name": row.get("name"), "before": set(), "after": set()},
            )
            if row.get("error"):
                entry["error"] = row["error"]
            entry[side] = {item["relative_path"] for item in row.get("artifacts") or []}
    return [
        _delta_row(entry, disappears=entry["before"] - entry["after"], appears=entry["after"] - entry["before"])
        for entry in (by_realm[key] for key in sorted(by_realm, key=lambda value: str(value or "")))
    ]


def projected_artifact_delta(
    before: list[dict[str, Any]],
    *,
    old_home: Path | None,
    new_home: Path | None,
    old_profile: str | None,
    new_profile: str,
) -> list[dict[str, Any]]:
    """PROJECTED delta for ``--dry-run``, derived from MEASURED artifacts.

    The publish grammar is ``store/profile_files/<profile>/<destination>`` with the
    destination relative to the profile home, so a rebind moves exactly one segment.
    The projection is a transform on the measured ``relative_path``s, both prefixes from
    ``realm_sync.families.published_relative_path`` so the grammar is spelled once.

    Homes mirror ``realm_sync._persona_artifacts``: an unresolvable profile home falls
    back to the active one. An artifact sourced under the old home only reappears if
    the equivalent file exists under the new one; sources outside the profile home (a
    repo-bundled role prompt) always reappear.
    """

    from agent_runtime.realm_sync.families import published_relative_path

    old_prefix = published_relative_path(paths.safe_path_token(old_profile), "") if old_profile else None
    new_prefix = published_relative_path(paths.safe_path_token(new_profile), "")
    old_home = old_home or _active_home()
    new_home = new_home or _active_home()
    delta: list[dict[str, Any]] = []
    for row in before:
        relatives = [str(artifact["relative_path"]) for artifact in row.get("artifacts") or []]
        appears = [
            new_prefix + str(artifact["relative_path"])[len(old_prefix) :]
            for artifact in row.get("artifacts") or []
            if old_prefix is not None
            and str(artifact["relative_path"]).startswith(old_prefix)
            and _reproject_source(artifact.get("source"), old_home=old_home, new_home=new_home) is not None
        ]
        delta.append(_delta_row(row, disappears=relatives, appears=appears))
    return delta


def _delta_row(row: dict[str, Any], *, disappears: Any, appears: Any) -> dict[str, Any]:
    entry = {
        "realm_id": row.get("realm_id"),
        "name": row.get("name"),
        "disappears": sorted(disappears),
        "appears": sorted(appears),
    }
    if row.get("error"):
        entry["error"] = row["error"]
    return entry


def _reproject_source(source: str | None, *, old_home: Path | None, new_home: Path | None) -> str | None:
    """The artifact's source under the new binding, or None when it stops existing."""

    if not source:
        return None
    if old_home is None or new_home is None:
        return source
    try:
        relative = Path(source).relative_to(old_home)
    except ValueError:
        return source  # repo-bundled / absolute source — the binding does not move it
    candidate = new_home / relative
    return str(candidate) if candidate.exists() else None


def one_line_text(value: Any, *, limit: int = 320) -> str:
    """``str(value)`` on one line, stripped and cut to ``limit``: operator-safe error text."""

    return str(value).replace("\n", " ").strip()[:limit]


def _path_text(value: Any) -> str | None:
    return str(value) if value is not None else None


def _file_entry(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    try:
        exists = path.is_file()
    except OSError:
        exists = False
    return {"path": str(path), "exists": exists}


def _profile_relative(profile_home: Path | None, raw: str | None) -> Path | None:
    """Profile-relative overlay path, mirroring ``realm_sync._profile_relative_file``:
    absolute or escaping paths are not profile-owned and resolve to nothing."""

    if not raw or profile_home is None:
        return None
    path = Path(str(raw))
    if path.is_absolute() or ".." in path.parts:
        return None
    return profile_home / path


def _active_home() -> Path | None:
    try:
        from hermes_constants import get_hermes_home

        return get_hermes_home()
    except Exception:
        return None


__all__ = [
    "binding_files",
    "measured_artifact_delta",
    "one_line_text",
    "persona_realm_artifacts",
    "projected_artifact_delta",
]
