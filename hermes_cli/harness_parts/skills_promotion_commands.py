"""Skill promotion and delete: the verbs that move or archive a package.

Separate because these two write the shared skills root, and
share the source-resolution and archive helpers nothing else reads.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime.vocabulary import NotFound
from agent_runtime.install_roots import attach_root_observability
from agent_runtime.store import RealmStore
from hermes_cli.harness_support import (
    ERROR_EXIT_CODES,
    _error_envelope,
    _object_envelope,
    _print_stage42,
)

from .skills_commands import _rel_to_shared_skills

__layer__ = "lanes"
__all__ = [
    "_PROFILE_SOURCE_PROBES",
    "_PROMOTION_SOURCES",
    "_REFUSED_ACTION",
    "_PromotionSourceError",
    "_canonical_packages_covered",
    "_cmd_skills_delete",
    "_cmd_skills_promote",
    "_resolve_promotion_source",
    "_skill_delete_archive",
    "_skill_delete_payload",
    "_skill_delete_refusal",
    "_skill_package_hashes",
]


def _source_from_realm(realm_id: str, skill: str, args):
    from agent_runtime.realm_sync import realm_skills_dir

    try:
        realm = RealmStore().get(realm_id)
    except NotFound:
        raise _PromotionSourceError("not_found", "Realm not found.", {"skill": skill, "realm": realm_id}) from None
    source_dir = realm_skills_dir(realm).joinpath(*skill.split("/"))
    if not (source_dir / "SKILL.md").is_file():
        raise _PromotionSourceError("not_found", "Skill not present in that realm's skills folder.", {"skill": skill, "realm": realm_id})
    # The realm's folder is where its skills live — promotion copies from it and never moves it.
    return source_dir, {"kind": "realm", "realm_id": realm_id}, False


def _probe_profile_direct(skills_root: Path, skill: str) -> list[Path]:
    """``<skills>/<slug>/SKILL.md`` — the slug as written, categorized or not."""
    candidate = skills_root.joinpath(*skill.split("/"))
    return [candidate] if (candidate / "SKILL.md").is_file() else []


def _probe_profile_category(skills_root: Path, skill: str) -> list[Path]:
    """``<skills>/<category>/<slug>/SKILL.md`` — a BARE slug under any category."""
    if "/" in skill or not skills_root.is_dir():
        return []
    return [
        child / skill
        for child in sorted(skills_root.iterdir(), key=lambda p: p.name)
        if child.is_dir() and not child.name.startswith(".") and (child / skill / "SKILL.md").is_file()
    ]


#: Where a profile keeps a package, probed IN ORDER: the first probe that finds
#: one decides, so an exact slug beats a same-named package under a category.
_PROFILE_SOURCE_PROBES = (_probe_profile_direct, _probe_profile_category)


def _source_from_profile(profile: str, skill: str, args):
    from hermes_cli.profiles import get_profile_dir, normalize_profile_name

    skills_root = get_profile_dir(normalize_profile_name(profile)) / "skills"
    for probe in _PROFILE_SOURCE_PROBES:
        found = probe(skills_root, skill)
        if len(found) > 1:
            raise _PromotionSourceError("invalid_request", "Skill found under multiple categories in that profile — use <category>/<name>.", {"skill": skill, "profile": profile, "candidates": sorted(p.parent.name for p in found)})
        if found:
            # Promoting from a profile retires the duplicate (the collision guard).
            return found[0], {"kind": "profile", "profile": profile}, True
    raise _PromotionSourceError("not_found", "Skill not found in that profile's skills directory.", {"skill": skill, "profile": profile})


def _source_from_path(path: str, skill: str, args):
    # Resolved, so the provenance names a directory a later freshness check can still find
    # (``skill_promotion.promotion_source_path``); the documented spelling is relative.
    source_dir = Path(path).expanduser().resolve()
    if not (source_dir / "SKILL.md").is_file():
        raise _PromotionSourceError("not_found", "No SKILL.md at that path.", {"skill": skill})
    return source_dir, {"kind": "path", "path": str(source_dir)}, bool(getattr(args, "move_source", False))


#: The explicit promotion sources, in the order a refusal names them:
#: ``(flag, reader, resolver)``. Exactly one must be given. Each reader is
#: spelled as ``args.<dest>`` so the flag-reachability gate sees the read; a
#: ``getattr(args, attr)`` over the table's attribute name is invisible to it.
_PROMOTION_SOURCES = (
    ("--from-realm", lambda args: args.from_realm, _source_from_realm),
    ("--from-profile", lambda args: args.from_profile, _source_from_profile),
    ("--from-path", lambda args: args.from_path, _source_from_path),
)


def _resolve_promotion_source(args, skill: str):
    """Resolve exactly one promotion source.

    Returns ``(source_dir, source_meta, move_source)`` on success, or an
    ``(error_code, message, safe_details)`` triple wrapped in a
    :class:`_PromotionSourceError` on failure.
    """

    given = [
        (flag, value, resolve)
        for flag, read, resolve in _PROMOTION_SOURCES
        if (value := str(read(args) or "").strip())
    ]

    if len(given) > 1:
        raise _PromotionSourceError("invalid_request", "Provide exactly one of --from-realm / --from-profile / --from-path.", {"skill": skill, "provided": [flag for flag, _, _ in given]})

    if not given:
        raise _PromotionSourceError("invalid_request", "Provide one of --from-realm / --from-profile / --from-path.", {"skill": skill})
    _, value, resolve = given[0]
    return resolve(value, skill, args)


#: The ``PromotionResult.action`` the guarded door answers when it wrote
#: nothing (``agent_runtime.skills.promotion.execute_promotion``); the one
#: action ``skills promote`` exits non-zero on.
_REFUSED_ACTION = "refused"


class _PromotionSourceError(Exception):
    def __init__(self, code: str, message: str, safe_details: dict):
        super().__init__(message)
        self.code = code
        self.message = message
        self.safe_details = safe_details


def _cmd_skills_promote(args) -> int:
    """C4: hash-guarded promotion of a held / authored / profile-local package
    into the canonical shared root. Honors --dry-run (stage42 gate); never
    deletes (displaced content is archived)."""

    from agent_runtime.skills import classify_promotion, execute_promotion

    skill = str(getattr(args, "skill", "") or "").strip()
    dry_run = bool(getattr(args, "dry_run", False))
    adopt_divergent = bool(getattr(args, "adopt_divergent", False))

    try:
        source_dir, source_meta, move_source = _resolve_promotion_source(args, skill)
    except _PromotionSourceError as exc:
        _print_stage42(_error_envelope(exc.code, exc.message, safe_details=exc.safe_details), args=args, default_output="json")
        return ERROR_EXIT_CODES.get(exc.code, 1)

    plan = classify_promotion(skill, source_dir)

    # Installer-ownership policy, consulted BEFORE the divergence branch below.
    # The door enforces this too (``execute_promotion`` refuses without writing),
    # but reporting it here keeps the operator from being told "re-run with
    # --adopt-divergent" for a promotion that adopting could never make legal.
    # Same seam, one authority — the CLI adds only the exit code and hint.
    if plan.action in ("promote_new", "hold_divergent"):
        from agent_runtime.skills import promotion_refusal

        refusal = promotion_refusal(skill, source_dir)
        if refusal is not None:
            _print_stage42(
                _error_envelope(
                    "invalid_request",
                    refusal.message,
                    safe_details={
                        "skill": skill,
                        "reason_code": refusal.code,
                        "manifest_name": refusal.manifest_name,
                        "profile": refusal.profile,
                        "source_hash": plan.source_hash,
                        "canonical_hash": plan.canonical_hash,
                    },
                    hint=(
                        "The hermes installer owns this skill package. Promote a "
                        "package of your own under a distinct slug instead — see "
                        "`hermes harness skills publishable --json`."
                    ),
                ),
                args=args,
                default_output="json",
            )
            return ERROR_EXIT_CODES.get("invalid_request", 1)

    # A real (non-dry-run) divergent promotion without --adopt-divergent is a
    # hold: surface BOTH hashes in a typed payload and exit non-zero.
    if not dry_run and plan.action == "hold_divergent" and not adopt_divergent:
        _print_stage42(
            _error_envelope(
                "sync_conflict",
                "Canonical differs from source — re-run with --adopt-divergent to adopt (archives the previous copy).",
                safe_details={"skill": skill, "source_hash": plan.source_hash, "canonical_hash": plan.canonical_hash},
                hint="Re-run with --adopt-divergent to adopt the source over the divergent canonical (the previous copy is archived, never deleted).",
            ),
            args=args,
            default_output="json",
        )
        return ERROR_EXIT_CODES.get("sync_conflict", 1)

    result = execute_promotion(
        plan,
        source=source_meta,
        adopt_divergent=adopt_divergent,
        dry_run=dry_run,
        move_source=move_source,
    )

    envelope = _object_envelope(
        "skill_promotion",
        {
            "skill": skill,
            "source": source_meta,
            "classification": plan.action,
            "action": result.action,
            "source_hash": plan.source_hash,
            "canonical_hash": plan.canonical_hash,
            "archived_previous_to": _rel_to_shared_skills(result.archived_previous_to),
            "provenance_path": _rel_to_shared_skills(result.provenance_path),
            "reason": result.reason,
            # Machine-readable companion to ``reason`` when the guarded door
            # refuses on installer-ownership policy, so a UI branches on a code
            # instead of pattern-matching prose (None otherwise).
            "reason_code": result.reason_code,
            "dry_run": dry_run,
        },
    )
    _print_stage42(envelope, args=args, default_output="json")
    return 2 if result.action == _REFUSED_ACTION else 0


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
    """Delete a skill from this machine's shared skills folder: archive its package (never-delete; ``skills
    promote --from-path`` brings it back).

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
        _object_envelope(
            "skill_delete",
            _skill_delete_payload(slug, archived_rows, deleted_hash, dry_run),
            warnings=warnings or None,
        )
    )
    _print_stage42(envelope, args=args, default_output="json")
    return 0


def _skill_delete_refusal(slug: str, args) -> int | None:
    """The exit code of a refusal printed before anything is written, or None."""
    from agent_runtime.store import validate_skill_slug
    from agent_runtime.install_roots import CANONICAL_SHARED_SKILL_IDS

    # Refuse BEFORE anything is written, reading the one slug shape check and the
    # installer-owned constant rather than re-spelling either.
    reason = validate_skill_slug(slug)
    if reason is not None:
        _print_stage42(
            _error_envelope(
                "skill_slug_invalid",
                f"{slug!r} is not a valid skill slug: {reason}",
                safe_details={"skill": slug},
            ),
            args=args,
            default_output="json",
        )
        return ERROR_EXIT_CODES["skill_slug_invalid"]
    if slug in CANONICAL_SHARED_SKILL_IDS:
        _print_stage42(
            _error_envelope(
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
        return ERROR_EXIT_CODES["skill_installer_owned"]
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
