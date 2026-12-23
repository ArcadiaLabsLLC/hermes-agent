"""The skill verbs: catalog, publishable, link-external, inventory and delete.

``link-external`` records a pointer; ``delete`` archives a package of this machine's shared skills folder
(never deleting it). The rest only read.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime.vocabulary import emit_json
from agent_runtime.install_roots import attach_root_observability
from hermes_cli.harness_parts.errors import exit_code_for, error_envelope
from agent_runtime.vocabulary import list_envelope, object_envelope
from hermes_cli.harness_parts.operation_result import emit_envelope

__layer__ = "lanes"
__all__ = [
    "_canonical_packages_covered",
    "_cmd_skills_catalog",
    "_cmd_skills_delete",
    "_cmd_skills_inventory",
    "_cmd_skills_link_external",
    "_cmd_skills_publishable",
    "_rel_to_shared_skills",
    "_skill_delete_archive",
    "_skill_delete_payload",
    "_skill_delete_refusal",
    "_skill_package_hashes",
]


def _cmd_skills_catalog(args) -> int:
    """S8: resolve one content-addressed skills catalog by hash (frame-evicted)."""

    from agent_runtime.prompt_observability import materialize_prompt_skills_catalogs, skills_catalog_by_hash

    content_hash = str(getattr(args, "content_hash", "") or "").strip()
    catalog = skills_catalog_by_hash(content_hash, materialize=materialize_prompt_skills_catalogs)
    payload = {
        "hash": content_hash,
        "found": catalog is not None,
        "skills": catalog or [],
    }
    if getattr(args, "json", False):
        print(emit_json(payload))
        return 0
    if catalog is None:
        print(f"skills catalog {content_hash}: (not resolvable from persisted contexts)")
        return 0
    print(f"skills catalog {content_hash}: {len(catalog)} skill(s)")
    for skill in catalog:
        if isinstance(skill, dict):
            print(f"  {skill.get('name')} — {skill.get('status', 'accessible')}")
    return 0


def _rel_to_shared_skills(path) -> str | None:
    """Render a shared-skills path relative to the shared root (never leak the
    absolute runtime root). Falls back to the basename for outside paths."""

    if path is None:
        return None
    from agent_runtime.install_roots import get_shared_skills_dir

    path = Path(path)
    try:
        return path.relative_to(get_shared_skills_dir()).as_posix()
    except ValueError:
        return path.name


def _cmd_skills_publishable(args) -> int:
    """Read-only: every resolvable skill package, whether it can reach a realm,
    and — when Share may not take it to a realm — the typed reason.

    Names ALL offenders in one listing with a per-row typed code; a surface that
    reported only the shared root is exactly how "resolvable but structurally
    unable to travel" stayed invisible."""

    from agent_runtime.skills import build_publishability_rows

    source_kind = str(getattr(args, "source_kind", "") or "").strip() or None
    unpublishable_only = bool(getattr(args, "unpublishable_only", False))

    rows = build_publishability_rows()
    if source_kind is not None:
        rows = [row for row in rows if row["source_kind"] == source_kind]
    if unpublishable_only:
        rows = [row for row in rows if not row["publishable"]]
    emit_envelope(list_envelope("skill_publishability", rows), args=args, default_output="json")
    return 0


def _cmd_skills_link_external(args) -> int:
    from agent_runtime.skills import format_report, link_shared_skills_into_external_harnesses

    report = link_shared_skills_into_external_harnesses()
    if getattr(args, "json", False):
        # The shared skills root being linked is resolved from the runtime root,
        # so the envelope states which root answered.
        print(emit_json(attach_root_observability(report.to_dict())))
    else:
        print(format_report(report))
    return 0


def _cmd_skills_inventory(args) -> int:
    from agent_runtime.agents import ensure_persisted_personas
    from agent_runtime.realm_sync import build_realm_publish_states
    from agent_runtime.skills import build_skills_inventory

    payload = build_skills_inventory(personas=ensure_persisted_personas(), realms=build_realm_publish_states())
    if getattr(args, "json", False):
        print(emit_json(payload))
        return 0

    root = payload["shared_root"] or "(none)"
    print(f"Shared skills root: {root}")
    if not payload["skills"]:
        print("  (no shared skills)")
    for skill in payload["skills"]:
        count = skill["file_count"]
        files = f"{count} file" + ("" if count == 1 else "s")
        shadow = f"  shadowed by {', '.join(skill['shadowed_by'])}" if skill["shadowed_by"] else ""
        category = f"  in {skill['category']}" if skill["category"] else ""
        print(f"  {skill['slug']:<28} {files}{category}{shadow}")
        if skill["duplicates"]:
            print(f"      used more than once, so no turn loads it: {', '.join(skill['duplicates'])}")
        if skill["description"]:
            print(f"      {skill['description']}")
    print("Personas:")
    for persona in payload["personas"]:
        print(f"  {persona['id']:<16} {len(persona['skills'])} skills")
    print("Realms:")
    for realm in payload["realms"]:
        bound = "server" if realm["server_bound"] else "local"
        state = realm["sync_state"] or "not checked"
        print(f"  {realm['realm_id']:<20} [{bound}] {state}")
    return 0


# ── skills delete (canon: docs/agent-runtime-harness/01-system-architecture.md §Skills) ──


def _canonical_packages_covered(slug: str) -> list[tuple[str, Path]]:
    """Every package in this machine's shared skills folder ``slug`` names: the slug itself, or — for a bare
    name — a categorized ``<cat>/<slug>`` package too. Plural by construction: a bare-name delete can cover a
    top-level AND a categorized package."""

    from agent_runtime.skills import iter_skill_packages
    from agent_runtime.install_roots import get_shared_skills_dir

    return [
        (pkg_slug, pkg_dir)
        for pkg_slug, pkg_dir in iter_skill_packages(get_shared_skills_dir())
        if pkg_slug == slug or ("/" in pkg_slug and pkg_slug.split("/", 1)[1] == slug)
    ]


def _cmd_skills_delete(args) -> int:
    """Delete a skill from this machine's shared skills folder: archive its package (never-delete; moving the
    archived folder back restores it).

    A realm's skills are not here: they live in each realm's skills folder, and deleting a realm skill is
    deleting its folder there — the next publish commits the deletion and every member's pull removes it
    (RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES).
    """

    slug = str(getattr(args, "skill", "") or "").strip()
    dry_run = bool(getattr(args, "dry_run", False))
    refused = _skill_delete_refusal(slug, args)
    if refused is not None:
        return refused

    covered = _canonical_packages_covered(slug)
    hashes = _skill_package_hashes(covered)
    deleted_hash = hashes.get(covered[0][0]) if covered else None
    warnings: list[dict] = []
    archived_rows = _skill_delete_archive(covered, hashes, dry_run, warnings)
    if not covered:
        warnings.append({"code": "skill_unknown", "skill": slug,
                         "message": "No package with this slug in this machine's shared skills folder — nothing was written."})
    # The root-observability gate's defect class exactly: a delete resolved against the WRONG shared root
    # finds no package and reports a well-formed ``skill_unknown``, so the envelope says which root answered.
    envelope = attach_root_observability(
        object_envelope(
            "skill_delete",
            _skill_delete_payload(slug, archived_rows, deleted_hash, dry_run),
            warnings=warnings or None,
        )
    )
    emit_envelope(envelope, args=args, default_output="json")
    return 0


def _skill_delete_refusal(slug: str, args) -> int | None:
    """The exit code of a refusal printed before anything is written, or None."""
    from agent_runtime.store import validate_skill_slug
    from agent_runtime.install_roots import CANONICAL_SHARED_SKILL_IDS

    # Refuse BEFORE anything is written, reading the one slug shape check and the
    # installer-owned constant rather than re-spelling either.
    reason = validate_skill_slug(slug)
    if reason is not None:
        emit_envelope(
            error_envelope(
                "skill_slug_invalid",
                f"{slug!r} is not a valid skill slug: {reason}",
                safe_details={"skill": slug},
            ),
            args=args,
            default_output="json",
        )
        return exit_code_for("skill_slug_invalid")
    if slug in CANONICAL_SHARED_SKILL_IDS:
        emit_envelope(
            error_envelope(
                "skill_installer_owned",
                (
                    f"{slug!r} is a hermes-installed harness skill: every realm pull "
                    "reinstalls it from repo source, so a delete here can never "
                    "hold. Delete it from agent_runtime.install_roots.profile_home.CANONICAL_SHARED_SKILL_IDS "
                    "and docs/agent-runtime-harness/harness-skills/ instead."
                ),
                safe_details={"skill": slug},
            ),
            args=args,
            default_output="json",
        )
        return exit_code_for("skill_installer_owned")
    return None


def _skill_package_hashes(covered) -> dict[str, str | None]:
    from agent_runtime.skills import skill_package_content_hash

    hashes: dict[str, str | None] = {}
    for pkg_slug, pkg_dir in covered:
        try:
            hashes[pkg_slug] = skill_package_content_hash(pkg_dir, pkg_dir / "SKILL.md")
        except Exception:  # evidence, never a reason to refuse
            hashes[pkg_slug] = None
    return hashes


def _skill_delete_archive(covered, hashes: dict, dry_run: bool, warnings: list[dict]) -> list[dict]:
    """Archive each covered local package; a failure is a warning, never silent."""
    from agent_runtime.skills import archive_package

    archived_rows: list[dict] = []
    for pkg_slug, pkg_dir in covered:
        if dry_run:
            archived_rows.append(
                {"slug": pkg_slug, "archived_to": None, "deleted_hash": hashes.get(pkg_slug)}
            )
            continue
        try:
            dest = archive_package(pkg_dir, pkg_slug)
        except Exception as exc:  # accounted, never silent
            warnings.append(
                {"code": "skill_archive_failed", "skill": pkg_slug, "message": str(exc)}
            )
            continue
        archived_rows.append(
            {
                "slug": pkg_slug,
                "archived_to": _rel_to_shared_skills(dest),
                "deleted_hash": hashes.get(pkg_slug),
            }
        )
    return archived_rows


def _skill_delete_payload(slug: str, archived_rows, deleted_hash, dry_run: bool) -> dict:
    payload = {
        "skill": slug,
        # ``archived`` is the truth; ``archived_to`` is the single-package convenience (a bare-name delete
        # can cover a top-level AND a categorized package).
        "archived": archived_rows,
        "archived_to": archived_rows[0]["archived_to"] if archived_rows else None,
        "deleted_hash": deleted_hash,
    }
    if dry_run:
        payload["dry_run"] = True
    return payload
