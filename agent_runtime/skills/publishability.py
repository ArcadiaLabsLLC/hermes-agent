"""Can a skill leave this machine for a realm? The one share check, and every resolvable package's row saying so.

The resolver (:func:`agent.skill_utils.get_all_skills_dirs`) walks three tiers,
already typed by :func:`agent_runtime.skills.policy.skill_source_kind`:

======================  ==========================================  ==============
``source_kind``         root                                        can be shared?
======================  ==========================================  ==============
``profile_local``       ``<profile_home>/skills`` (index 0, WINS)   **no**
``shared_core``         :func:`agent_runtime.install_roots.profile_home.get_shared_skills_dir`  **yes**
``external``            ``skills.external_dirs`` from config.yaml   **no**
======================  ==========================================  ==============

A realm's skills live in its own skills folder (``realm_sync.realm_skills_dir``), never in a profile or an
external root. Only a skill in this machine's shared skills folder (what a ``local/<skill>`` pointer names) can
go there: Share copies its folder into the realm's folder
(:func:`agent_runtime.realms.membership.skill_share.share_skill_into_realm`; row
``RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES``). A profile's own skill or an external one is
loadable but cannot travel as it stands, and its row says so with a typed reason, so every surface (the
``skills_inventory/v1`` contract, the per-persona prompt-observability skills catalog and the
``hermes harness skills`` verbs) agrees.

:func:`share_refusal` is the one check Share runs and every row reports. A local package stays on this machine
when it is a skill shipped with hermes (the installer keeps it in the shared folder and would put it back) or
when the realm admission scan refuses it (a forbidden path among its files: no member could load it).

Outside the shared folder a row's block is ``not_local``, or its installer-ownership class when the **bundled
hermes catalog** tracks it. ``profile_local`` on this machine is overwhelmingly that catalog (``apple``,
``data-science``, ``devops``, ``gaming`` …) which ``tools.skills_sync`` materializes into every profile and
tracks in ``<profile_home>/skills/.bundled_manifest``; pristine and operator-edited copies are distinct typed
classes (:func:`classify_installer_ownership`), because the remediation differs.

Bundled-state detection reuses ``tools.skills_sync``'s own primitives
(``dir_hash`` for the manifest's MD5 contract, ``read_skill_name`` for the
frontmatter-name key it records) rather than re-deriving them: a private copy of
a hash algorithm that must agree with a manifest written elsewhere is a silent
mis-classification waiting to happen. If those primitives ever move, the import
fails and every profile package classifies as
:data:`BLOCK_INSTALLER_STATE_UNKNOWN`: fail-closed and loudly typed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

logger = logging.getLogger(__name__)

BUNDLED_MANIFEST_FILENAME = ".bundled_manifest"
SKILLS_DIRNAME = "skills"

# ── Publishability reason codes (which tier a skill lives in, and whether that tier can travel) ──

REASON_SHARED_ROOT = "shared_root"
REASON_PROFILE_LOCAL_ONLY = "profile_local_only"
REASON_EXTERNAL_DIR_ONLY = "external_dir_only"
REASON_UNKNOWN_ROOT = "unknown_root"

# ── Share-block reason codes (why a package may not leave this machine for a realm) ──

SHARE_BLOCK_NOT_LOCAL = "not_local"
SHARE_BLOCK_SHIPPED = "shipped_with_hermes"
SHARE_BLOCK_REFUSED = "package_refused"
BLOCK_INSTALLER_OWNED_PRISTINE = "installer_owned_pristine"
BLOCK_INSTALLER_OWNED_EDITED = "installer_owned_edited"
BLOCK_INSTALLER_STATE_UNKNOWN = "installer_owned_state_unknown"

# The escape hatch every edited or unknown installer-owned refusal names: deliberate friction with an honest
# route, not a wall. A copy under a distinct slug in the shared folder is unambiguously the operator's own, and
# Share can take it to a realm while the installer keeps owning its catalog.
_ESCAPE_HATCH = (
    "To share your edits, copy the package to a distinct slug in this machine's "
    "shared skills folder, then share that copy: the installer keeps owning its "
    "catalog and your copy travels as your own skill."
)


# ── Typed records ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ShareRefusal:
    """Why a package may not leave this machine for a realm. ``code`` is one of the share-block codes above;
    ``message`` is the operator-facing text (never a bare bool forcing the UI to invent a generic string)."""

    code: str
    message: str
    manifest_name: str | None = None
    profile: str | None = None


@dataclass(frozen=True)
class SkillPublishability:
    """One resolvable skill package and whether it can be shared into a realm.

    ``root_label`` is a *label* (``shared`` / ``profile:<name>`` /
    ``external:<dirname>``), never an absolute path — the same discipline
    :func:`agent_runtime.skills.policy.skill_source_kind` follows so a runtime root is
    never leaked on the wire.
    """

    skill: str
    source_kind: str
    root_label: str
    publishable: bool
    publishable_reason: str
    publishable_detail: str
    shareable: bool
    share_block_reason: str | None
    share_block_detail: str | None
    installer_owned: bool
    installer_edited: bool
    content_hash: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "skill": self.skill,
            "source_kind": self.source_kind,
            "root_label": self.root_label,
            "publishable": self.publishable,
            "publishable_reason": self.publishable_reason,
            "publishable_detail": self.publishable_detail,
            "shareable": self.shareable,
            "share_block_reason": self.share_block_reason,
            "share_block_detail": self.share_block_detail,
            "installer_owned": self.installer_owned,
            "installer_edited": self.installer_edited,
            "content_hash": self.content_hash,
        }


# ── tools.skills_sync primitives (single source of truth, fail-closed) ──────


def _sync_primitives():
    """Return ``(dir_hash, read_skill_name)`` (:mod:`tools.skills_sync`, :mod:`tools.skill_usage`).

    Imported lazily and by name so the manifest's hash contract and its
    frontmatter-name key can never drift from a private copy here. Returns
    ``(None, None)`` when unavailable — callers then classify the package as
    :data:`BLOCK_INSTALLER_STATE_UNKNOWN` (fail-closed) instead of guessing.

    Note ``tools.skills_sync`` freezes ``HERMES_HOME`` into module-level
    constants at import time; only these two *pure* helpers are used here, never
    those constants, so a per-profile / per-test home is honoured.
    """

    try:
        from agent_runtime.upstream_doors import skills_sync_primitives

        return skills_sync_primitives()
    except Exception:  # any import failure means "unknown"
        logger.warning(
            "tools.skills_sync bundled-manifest primitives unavailable; "
            "installer-owned skill packages will classify as "
            "%s (fail-closed)",
            BLOCK_INSTALLER_STATE_UNKNOWN,
        )
        return None, None


# ── Caches (identity + mtime + size keyed, same contract as _RAW_CONFIG_CACHE) ──
# One per process on purpose: each key is a file's (or a package's files') path and stamps, so the same bytes
# parse or hash once whichever profile asks, and an edit misses. Each is cleared whole at ``_CACHE_MAX``.

_MANIFEST_CACHE: dict[tuple[str, int, int], dict[str, str]] = {}
_DIR_HASH_CACHE: dict[tuple[Any, ...], str] = {}
_CACHE_MAX = 2048


def cache_clear() -> None:
    """Drop the manifest / directory-hash caches; the next ask re-reads."""

    _MANIFEST_CACHE.clear()
    _DIR_HASH_CACHE.clear()


register_process_state(__name__, cache_clear, holds=("_MANIFEST_CACHE", "_DIR_HASH_CACHE"))


def read_bundled_manifest(manifest_path: Path) -> dict[str, str]:
    """Parse a ``.bundled_manifest`` into ``{skill_name: origin_hash}``.

    Mirrors ``tools.skills_sync._read_manifest`` (v2 ``name:hash`` lines, v1
    bare names → empty hash) but takes an explicit path: the upstream reader is
    hard-wired to the *current* profile's manifest and cannot read another
    profile's. Cached on ``(path, mtime_ns, size)``.
    """

    try:
        stat = manifest_path.stat()
        key: tuple[str, int, int] | None = (
            str(manifest_path),
            stat.st_mtime_ns,
            stat.st_size,
        )
    except OSError:
        return {}
    cached = _MANIFEST_CACHE.get(key)
    if cached is not None:
        return cached

    entries: dict[str, str] = {}
    try:
        text = manifest_path.read_text(encoding="utf-8")
    except OSError:
        return {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if ":" in line:
            name, _, origin = line.partition(":")
            entries[name.strip()] = origin.strip()
        else:
            # v1 format: no recorded origin hash → pristine/edited is unknowable.
            entries[line] = ""
    if len(_MANIFEST_CACHE) >= _CACHE_MAX:
        _MANIFEST_CACHE.clear()
    _MANIFEST_CACHE[key] = entries
    return entries


def _cached_dir_hash(package_dir: Path) -> str | None:
    """``tools.skills_sync.dir_hash`` with an mtime+size invalidation cache.

    The digest is byte-identical to the uncached call; the cache only skips
    re-reading files whose ``(relpath, mtime_ns, size)`` stamp is unchanged —
    the same invalidation contract as
    ``agent_runtime.skills.content_hash._CONTENT_HASH_CACHE``. Returns ``None`` when the
    upstream primitive is unavailable.
    """

    dir_hash, _ = _sync_primitives()
    if dir_hash is None:
        return None
    stamps: list[tuple[str, int | None, int | None]] = []
    try:
        for path in sorted(package_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = "/".join(path.relative_to(package_dir).parts)
            try:
                st = path.stat()
                stamps.append((rel, st.st_mtime_ns, st.st_size))
            except OSError:
                stamps.append((rel, None, None))
    except OSError:
        return None
    key = (str(package_dir), tuple(stamps))
    cached = _DIR_HASH_CACHE.get(key)
    if cached is not None:
        return cached
    value = dir_hash(package_dir)
    if len(_DIR_HASH_CACHE) >= _CACHE_MAX:
        _DIR_HASH_CACHE.clear()
    _DIR_HASH_CACHE[key] = value
    return value


def package_manifest_name(package_dir: Path) -> str:
    """The name ``tools.skills_sync`` records for this package in the manifest.

    The manifest is keyed on the SKILL.md frontmatter ``name`` (falling back to
    the directory name) — exactly what ``_discover_bundled_skills`` records — so
    a package under a category dir (``skills/mlops/axolotl``) is tracked as
    ``axolotl``, not by its path.
    """

    _, read_name = _sync_primitives()
    if read_name is None:
        return package_dir.name
    try:
        return read_name(package_dir / "SKILL.md", package_dir.name)
    except Exception:  # a malformed manifest degrades to the slug
        return package_dir.name


# ── Profile skills roots ───────────────────────────────────────────────────


from agent_runtime.skills.scan import resolved_path as _resolved


def profile_label_for_skills_root(skills_root: Path) -> str:
    """``default`` / ``<profile-name>`` for a ``<profile_home>/skills`` root."""

    home = Path(skills_root).parent
    name = home.name
    if home.parent.name == "profiles":
        return name
    return "default"


def owning_profile_skills_root(path: Path) -> Path | None:
    """The installer-managed ``<profile_home>/skills`` root containing ``path``.

    A root qualifies only when it is named ``skills`` AND carries a
    ``.bundled_manifest`` — the marker ``tools.skills_sync`` writes when it
    materializes the bundled catalog there. The canonical shared root is
    explicitly excluded (it is never installer-managed).
    Returns ``None`` when nothing above ``path`` is installer-managed.
    """

    from agent_runtime.install_roots import get_shared_skills_dir

    try:
        shared = _resolved(get_shared_skills_dir())
    except Exception:
        shared = None
    candidate = _resolved(Path(path))
    for parent in [candidate, *candidate.parents]:
        if parent.name != SKILLS_DIRNAME:
            continue
        if shared is not None and parent == shared:
            return None
        if (parent / BUNDLED_MANIFEST_FILENAME).is_file():
            return parent
    return None


# ── Installer ownership of one package ─────────────────────────────────────


def classify_installer_ownership(package_dir: Path) -> ShareRefusal | None:
    """Classify ``package_dir`` as installer-owned, or ``None`` when it is not.

    Pristine vs edited is decided by comparing the package's current
    ``dir_hash`` against the origin hash the manifest recorded at the last
    sync — the SAME test ``tools.skills_sync`` itself uses to decide what an
    update may overwrite. Both are refusals; they are distinct codes because the
    remediation differs: a pristine copy is a pure duplicate of what the
    installer already ships (nothing is lost by refusing), while an edited copy
    carries real operator work that deserves the named escape hatch.
    """

    package_dir = Path(package_dir)
    skills_root = owning_profile_skills_root(package_dir)
    if skills_root is None:
        return None
    manifest = read_bundled_manifest(skills_root / BUNDLED_MANIFEST_FILENAME)
    if not manifest:
        return None
    name = package_manifest_name(package_dir)
    if name not in manifest:
        return None

    profile = profile_label_for_skills_root(skills_root)
    current_hash = _cached_dir_hash(package_dir)
    code = _installer_state(manifest.get(name) or "", current_hash)
    unknown_because = ("no recorded origin hash" if current_hash is not None
                       else "the bundled-manifest hash primitive is unavailable")
    return ShareRefusal(code=code, message=_INSTALLER_REFUSAL_TEXT[code](name, profile, unknown_because),
                            manifest_name=name, profile=profile)


def _installer_state(origin_hash: str, current_hash: str | None) -> str:
    """Which installer-owned state a tracked package is in: unknown without both hashes, else pristine or edited."""

    if current_hash is None or not origin_hash:
        return BLOCK_INSTALLER_STATE_UNKNOWN
    return BLOCK_INSTALLER_OWNED_PRISTINE if current_hash == origin_hash else BLOCK_INSTALLER_OWNED_EDITED


#: code -> the operator-facing refusal for a package tracked as ``name`` in ``profile``'s bundled manifest
#: (``unknown_because`` says why the state cannot be told; only the unknown refusal names it).
_INSTALLER_REFUSAL_TEXT: dict[str, Callable[[str, str, str], str]] = {
    BLOCK_INSTALLER_STATE_UNKNOWN: lambda name, profile, unknown_because: (
        f"{name!r} is tracked by profile {profile!r}'s bundled manifest but "
        f"its installer state cannot be determined ({unknown_because}), so it "
        "stays on this machine. " + _ESCAPE_HATCH
    ),
    BLOCK_INSTALLER_OWNED_PRISTINE: lambda name, profile, _unknown_because: (
        f"{name!r} is an unmodified installer-owned skill (bundled with "
        f"hermes, materialized into profile {profile!r}). Every member already "
        "receives this package from the installer, so there is nothing to share."
    ),
    BLOCK_INSTALLER_OWNED_EDITED: lambda name, profile, _unknown_because: (
        f"{name!r} is an installer-owned skill (bundled with hermes) that you "
        f"have edited locally in profile {profile!r}; under the installer's own "
        "name it stays on this machine. " + _ESCAPE_HATCH
    ),
}


def share_refusal(skill: str, package_dir: Path) -> ShareRefusal | None:
    """Why the package ``package_dir`` in this machine's shared skills folder may not leave it for a realm, or
    None when Share may move it: a skill shipped with hermes stays (the installer keeps it here and would put it
    back), and so does a package with a file no realm takes for its name. A file that looks like it holds a key is not
    asked about here: Share names it with its line, and the person may say it holds none (``skill_share.refuse_keys``)."""

    from agent_runtime.skills.install import HARNESS_SKILLS

    if skill in HARNESS_SKILLS:
        return ShareRefusal(
            code=SHARE_BLOCK_SHIPPED,
            message=(f"{skill!r} ships with hermes: the installer keeps it in this machine's shared skills folder "
                     "and every member already has it, so it stays here."),
        )
    from agent_runtime.skills.pointers import package_admission_refusal

    refused = package_admission_refusal(skill, Path(package_dir))
    if refused is not None and refused.code != "secret_shaped_value":
        return ShareRefusal(
            code=SHARE_BLOCK_REFUSED,
            message=f"{skill!r} cannot go to a realm: {refused.message} ({refused.code}).",
        )
    return None


# ── Publishability of one package ──────────────────────────────────────────


def _root_label(root: Path, source_kind: str) -> str:
    if source_kind == "shared_core":
        return "shared"
    if source_kind == "profile_local":
        return f"profile:{profile_label_for_skills_root(root)}"
    return f"external:{Path(root).name}"


_PUBLISHABLE_DETAIL = {
    REASON_SHARED_ROOT: (
        "Lives in this machine's shared skills folder (a local/<skill> pointer): "
        "Share copies it into a realm's skills folder."
    ),
    REASON_PROFILE_LOCAL_ONLY: (
        "Lives only in a profile's own skills/ root. Only a skill in this "
        "machine's shared skills folder can be shared, so this package cannot "
        "reach a realm as it stands."
    ),
    REASON_EXTERNAL_DIR_ONLY: (
        "Lives only in a configured skills.external_dirs directory. Only a skill "
        "in this machine's shared skills folder can be shared, so this package "
        "cannot reach a realm as it stands."
    ),
    REASON_UNKNOWN_ROOT: (
        "Resolved from a root this machine does not recognize; it cannot reach "
        "a realm as it stands."
    ),
}

_NOT_LOCAL_DETAIL = (
    "Only a skill in this machine's shared skills folder can be shared into a "
    "realm; copy it there under a name of its own first."
)

_REASON_FOR_SOURCE_KIND = {
    "shared_core": REASON_SHARED_ROOT,
    "profile_local": REASON_PROFILE_LOCAL_ONLY,
    "external": REASON_EXTERNAL_DIR_ONLY,
}


def classify_publishability(
    skill: str,
    package_dir: Path,
    root: Path,
    *,
    source_kind: str | None = None,
    content_hash: str | None = None,
) -> SkillPublishability:
    """Full typed publishability and shareability for one resolvable package."""

    from agent_runtime.skills.policy import skill_source_kind

    if source_kind is None:
        try:
            source_kind = skill_source_kind(root)
        except Exception:
            source_kind = "external"
    reason = _REASON_FOR_SOURCE_KIND.get(source_kind, REASON_UNKNOWN_ROOT)
    publishable = reason == REASON_SHARED_ROOT

    owned: ShareRefusal | None = None
    if publishable:
        refusal = share_refusal(skill, package_dir)
    else:
        owned = classify_installer_ownership(package_dir)
        refusal = owned or ShareRefusal(code=SHARE_BLOCK_NOT_LOCAL, message=_NOT_LOCAL_DETAIL)

    return SkillPublishability(
        skill=skill,
        source_kind=source_kind,
        root_label=_root_label(root, source_kind),
        publishable=publishable,
        publishable_reason=reason,
        publishable_detail=_PUBLISHABLE_DETAIL[reason],
        shareable=refusal is None,
        share_block_reason=refusal.code if refusal else None,
        share_block_detail=refusal.message if refusal else None,
        installer_owned=owned is not None,
        installer_edited=bool(owned and owned.code == BLOCK_INSTALLER_OWNED_EDITED),
        content_hash=content_hash,
    )


# ── Machine-wide sweep ─────────────────────────────────────────────────────


def build_publishability_rows(roots: Iterable[Path] | None = None) -> list[dict[str, Any]]:
    """Every resolvable skill package across the resolver's roots, with its
    typed publishability and shareability.

    Names ALL offenders in one pass — a surface that shows only the shared root
    is exactly how "resolvable but structurally unable to travel" stayed
    invisible. Rows are sorted by ``(source_kind, skill)`` with the publishable
    tier first so the unpublishable set reads as a block.
    """

    from agent_runtime.skills.resolution import skill_search_roots
    from agent_runtime.skills.content_hash import skill_package_content_hash
    from agent_runtime.skills.policy import skill_source_kind

    from agent_runtime.skills.scan import iter_skill_packages

    search_roots = list(roots) if roots is not None else skill_search_roots()
    rows: list[dict[str, Any]] = []
    for root in search_roots:
        if not Path(root).is_dir():
            continue
        try:
            source_kind = skill_source_kind(root)
        except Exception:
            source_kind = "external"
        for slug, package_dir in iter_skill_packages(Path(root)):
            try:
                content_hash = skill_package_content_hash(
                    package_dir, package_dir / "SKILL.md"
                )
            except Exception:  # an unreadable package still reports
                content_hash = None
            category, _, name = slug.rpartition("/")
            row = classify_publishability(
                name, package_dir, Path(root), source_kind=source_kind, content_hash=content_hash).as_dict()
            rows.append({**row, "category": category or None})

    order = {"shared_core": 0, "profile_local": 1, "external": 2}
    rows.sort(key=lambda row: (order.get(row["source_kind"], 3), row["skill"], row["root_label"], row["category"] or ""))
    return rows
