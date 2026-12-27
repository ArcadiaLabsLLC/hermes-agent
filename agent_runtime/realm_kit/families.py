"""Which sync family a published path belongs to, and where the generic pull may write it.

Pure path policy: ``_destination_for_sync_path`` (``None`` = an applier owns the
family), ``_kind_for_sync_path``, the secret/hard-excluded path predicates, and
the profile-file destination vocabulary (``PROFILE_FILES_ROOT``,
``classify_destination``, ``entity_key``, ``published_relative_path``,
``content_hash``) that ``profile_artifact_sync``'s applier and the publish side
both read. The per-profile home a token maps to (``profile_home_for_token``) needs the
active profile, so it lives in ``profile_context`` (stores). Separate from ``pull`` so the importers that
read these (``profile_artifact_sync``, ``sync_admission``) reach a module that
imports no applier.
"""

from __future__ import annotations

import fnmatch
import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Final

from agent_runtime.store import realms_dir, workspaces_dir
from agent_runtime.realm_kit.models import HARD_EXCLUDED_PATH_PARTS, SECRET_PATH_MARKERS

__layer__ = "policy"
__all__ = [
    "CORE_CONTEXT_FILENAMES",
    "GENERIC_PULL",
    "KIND_CORE_CONTEXT",
    "KIND_PERSONA_PROMPT",
    "KIND_PROFILE_MEMORY",
    "MEMORY_DESTINATION",
    "PROFILE_FILES_ROOT",
    "REALM_MANIFEST_FILENAME",
    "SYNC_PATH_FAMILIES",
    "SyncFamily",
    "SyncPathFamily",
    "_destination_for_sync_path",
    "_exactly",
    "_is_hard_excluded_path",
    "_kind_for_sync_path",
    "_prefix",
    "_profile_file_kind",
    "_store_record",
    "classify_destination",
    "content_hash",
    "entity_key",
    "is_realm_bookkeeping_path",
    "is_secret_file_name",
    "is_secretish_path",
    "published_relative_path",
    "split_entity_key",
]


class SyncFamily(StrEnum):
    """ONE vocabulary for realm sync's families: every artifact kind a published
    path resolves to, and every store-drift family a revert row addresses.

    The values ARE wire contracts — artifact rows, publish notification counts,
    ``store_drift.items[].family`` and ``realm sync revert --item`` specs all
    carry them — so no value may change. That is why the office surface has two
    members: its artifact kind has always been ``office`` and its drift family
    ``office_surface``, and both spellings are on the wire. One enum holds both
    so neither is a free string any more.
    """

    SKILL = "skill"
    REALM = "realm"
    WORKSPACE = "workspace"
    OFFICE = "office"
    OFFICE_SURFACE = "office_surface"
    OFFICE_ACTOR = "office_actor"
    PERSONA_CONFIG = "persona_config"
    #: The persona-DEFINITION drift family (2026-09-28): one row per persona id,
    #: where ``persona_config`` above is the ONE artifact carrying them all — the
    #: office surface's two-member precedent (artifact ``office``, drift
    #: ``office_surface``).
    PERSONA_DEFINITION = "persona_definition"
    PERSONA_INSTANCE_CONFIG = "persona_instance_config"
    PERSONA_INSTANCE = "persona_instance"
    FLOW_GRAPH_CONFIG = "flow_graph_config"
    FLOW_GRAPH = "flow_graph"
    LEVEL = "level"
    MAP = "map"
    PREFAB = "prefab"
    #: A workspace's SHARED Lens recipes (``lens/recipe_shelf.py``): the shelf, never a monitor.
    LENS_RECIPE = "lens_recipe"
    #: The repo-slot documents (build plan §3.1): key-wise at three depths.
    WORKSPACE_SLOTS = "workspace_slots"
    PROFILE_FILE = "profile_file"
    ARTIFACT = "artifact"


#: The loop in ``pull.pull_realm_sync`` that writes the two store-record families'
#: destinations. It no longer overwrites wholesale: each record is merged field-wise
#: against its never-synced baseline first (``record_merge.merge_record_pull``,
#: RT-A-TEAM-PULL-PUTS-BACK-A-WORKSPACE-OR-REALM-CHANGED-HERE); every other family's
#: pull is owned by an applier that merges against a baseline of its own.
GENERIC_PULL = "pull.pull_realm_sync (generic loop, record_merge.merge_record_pull)"


@dataclass(frozen=True, slots=True)
class SyncPathFamily:
    """One family's claim on a published path.

    ``match`` answers "is this path mine"; the FIRST matching row names the
    path's kind (``derive_kind`` when the kind is read off the path, else
    ``kind``, else the family itself). ``destination`` is where the generic pull
    loop may write the path — ``None`` for every family an applier owns, and
    ``owner`` names that applier, which is what the ``None`` means.
    """

    family: SyncFamily
    match: Callable[[str], bool]
    owner: str
    kind: str | None = None
    derive_kind: Callable[[str], str] | None = None
    destination: Callable[[tuple[str, ...]], Path | None] | None = None

    def kind_of(self, rel: str) -> str:
        if self.derive_kind is not None:
            return self.derive_kind(rel)
        return self.kind or self.family


def _prefix(prefix: str) -> Callable[[str], bool]:
    return lambda rel: rel.startswith(prefix)


def _exactly(path: str) -> Callable[[str], bool]:
    return lambda rel: rel == path


def _store_record(directory: Callable[[], Path], name: str) -> Callable[[tuple[str, ...]], Path | None]:
    """``store/<name>/<file>`` -> ``<directory>/<file>``: the one generic destination shape."""

    def destination(parts: tuple[str, ...]) -> Path | None:
        if len(parts) == 3 and parts[0] == "store" and parts[1] == name:
            return directory() / parts[2]
        return None

    return destination

# --- contract ---------------------------------------------------------------

#: Root of the published profile-file family. Unknown to every older client.
PROFILE_FILES_ROOT = "store/profile_files"

KIND_PROFILE_MEMORY = "profile_memory"
KIND_CORE_CONTEXT = "core_context"
KIND_PERSONA_PROMPT = "persona_prompt"
KIND_PROFILE_PORTRAIT = "profile_portrait"

MEMORY_DESTINATION = "memories/MEMORY.md"
CORE_CONTEXT_FILENAMES: tuple[str, ...] = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")

#: Bound on an untrusted remote destination depth (a realm cannot make a member
#: materialize an arbitrarily deep tree).
_MAX_DESTINATION_DEPTH = 8

#: A prompt/overlay destination must be a text document. This — not a directory
#: prefix — is what keeps the prompt lane from reaching anything dangerous in a
#: profile home: ``config.yaml``, ``.env``, ``*.db``, ``plugins/**/*.py``,
#: ``skins/*.yaml`` all fail it. Restricting prompts to ``personas/**`` instead
#: was WRONG and shipped a silent one-way loss: the agent's prompt is the
#: profile-root ``SOUL.md``, so a ``personas/**``-only pull refused it as
#: ``destination_not_allowed``. Caught 2026-07-25 by the
#: rebind-delta suite; ``test_publish_and_pull_agree_on_every_destination`` is
#: the standing guard that the two sides can never disagree again.
_PROMPT_SUFFIXES: frozenset[str] = frozenset({".md", ".txt"})


def classify_destination(dest_rel: str) -> str | None:
    """The artifact kind a profile-relative destination denotes, or ``None`` when
    the destination is not admissible.

    This is the whole safety story for an untrusted remote path: without it a
    realm could publish ``config.yaml`` or ``.env`` into a member's profile home
    — the exact clobber class this module retires.

    Member-accumulated state is a CLOSED set of exactly four destinations
    (``memories/MEMORY.md`` + the three core-context files at the profile root),
    which is what makes the classification unambiguous without a kind marker in
    the path. Everything else is a prompt/overlay, admitted only as a text
    document (:data:`_PROMPT_SUFFIXES`) that is not shadowing a member-state
    destination and carries no hidden/dot component.
    """

    text = str(dest_rel or "").replace("\\", "/").strip("/")
    if not text:
        return None
    parts = tuple(text.split("/"))
    if len(parts) > _MAX_DESTINATION_DEPTH:
        return None
    if any(not part or part.startswith(".") for part in parts):
        return None
    if re.fullmatch(r"assets/portraits/[0-9a-f]{64}\.png", text):
        return KIND_PROFILE_PORTRAIT
    if text == MEMORY_DESTINATION:
        return KIND_PROFILE_MEMORY
    if len(parts) == 1 and parts[0] in CORE_CONTEXT_FILENAMES:
        return KIND_CORE_CONTEXT
    # A prompt may not shadow a member-state destination: ``memories/anything``
    # and a core-context filename at the root belong to the closed set above, and
    # a prompt-kind write must never be able to reach them.
    if parts[0] == "memories" or (len(parts) == 1 and parts[0] in CORE_CONTEXT_FILENAMES):
        return None
    if Path(parts[-1]).suffix.lower() in _PROMPT_SUFFIXES:
        return KIND_PERSONA_PROMPT
    return None


def entity_key(profile_token: str, dest_rel: str) -> str:
    """The merge unit: one DESTINATION on one profile home.

    Keyed on the destination — not on the persona — on purpose. Several personas
    on one profile publish the SAME ``MEMORY.md``/``AGENTS.md`` file; they must
    reconcile as one entity, not race each other. And two personas whose prompts
    would land on one path are then structurally visible as a collision rather
    than a silent last-write-wins.
    """

    return f"{profile_token}:{str(dest_rel).replace(chr(92), '/')}"


def split_entity_key(key: str) -> tuple[str, str] | None:
    profile, sep, dest = str(key or "").partition(":")
    if not sep or not profile or not dest:
        return None
    return profile, dest


def published_relative_path(profile_token: str, dest_rel: str) -> str:
    return f"{PROFILE_FILES_ROOT}/{profile_token}/{str(dest_rel).replace(chr(92), '/')}"


def content_hash(data: bytes) -> str:
    """Semantic content hash: EOL-canonical so a member's CRLF file and a
    publisher's LF artifact converge instead of conflicting forever."""

    from agent_runtime.vocabulary import canonicalize_text_bytes

    return hashlib.sha256(canonicalize_text_bytes(data)).hexdigest()


def _profile_file_kind(rel: str) -> str:
    """Kind is derived from the DESTINATION the published tail names — the
    same authority the pull applier uses, never a second spelling."""

    tail = rel.split("/", 3)
    return (classify_destination(tail[3]) if len(tail) > 3 else None) or SyncFamily.ARTIFACT


#: Every published path's family, in match order. Rule 12's table for the two
#: ladders that used to answer this (``_destination_for_sync_path``,
#: ``_kind_for_sync_path``): the ownership comments those ladders carried are
#: the ``owner`` column now, and the only generic destinations are the two rows
#: that have one.
SYNC_PATH_FAMILIES: Final[tuple[SyncPathFamily, ...]] = (
    # Skills have no destination: the realm's skills folder in the clone IS their
    # home (``sync_repo.realm_skills_dir``), so the pull's merge updates them in place and
    # every ``realm/<realm>/<skill>`` pointer reads the new version
    # (RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES).
    SyncPathFamily(SyncFamily.SKILL, _prefix("skills/"), owner="sync_repo.realm_skills_dir (the merge updates the folder in place)"),
    SyncPathFamily(
        SyncFamily.WORKSPACE,
        _prefix("store/workspaces/"),
        owner=GENERIC_PULL,
        destination=_store_record(workspaces_dir, "workspaces"),
    ),
    SyncPathFamily(
        SyncFamily.REALM,
        _prefix("store/realms/"),
        owner=GENERIC_PULL,
        destination=_store_record(realms_dir, "realms"),
    ),
    # store/office/* is a 3-way baseline merge; the generic loop never touches it.
    SyncPathFamily(
        SyncFamily.OFFICE_ACTOR,
        lambda rel: rel.startswith("store/office/") and "/actors/" in rel,
        owner="office_sync.apply_office_pull",
    ),
    SyncPathFamily(SyncFamily.OFFICE, _prefix("store/office/"), owner="office_sync.apply_office_pull"),
    # The portable persona-definition projection: a key-wise merge against a
    # never-synced baseline.
    SyncPathFamily(
        SyncFamily.PERSONA_CONFIG,
        _exactly("store/personas.yaml"),
        owner="persona_config_pull.apply_persona_config_pull",
    ),
    # The persona-INSTANCE projection: the mint door plus the 3-way merge. A raw
    # write would produce replicas no live consumer ever heard about.
    SyncPathFamily(
        SyncFamily.PERSONA_INSTANCE_CONFIG,
        _exactly("store/persona_instances.yaml"),
        owner="persona_instance_sync.apply_persona_instance_pull",
    ),
    # The CANVAS projection: adopt-or-hold per document. A raw write would put a
    # multi-graph YAML where the store expects one JSON per graph id, bypassing
    # ``parse_flow_graph_doc``.
    SyncPathFamily(
        SyncFamily.FLOW_GRAPH_CONFIG,
        _exactly("store/flow_graphs.yaml"),
        owner="flow_graph_sync.apply_flow_graph_pull",
    ),
    # The workspace LEVEL and the MAP CATALOGUE: whole-document adopt-or-hold. A
    # raw write would land a peer's document without its store door's validation,
    # last-write-wins over one this operator may have authored or renamed.
    SyncPathFamily(SyncFamily.LEVEL, _prefix("store/levels/"), owner="level_sync.apply_level_pull"),
    SyncPathFamily(SyncFamily.MAP, _prefix("store/maps/"), owner="map_sync.apply_map_pull"),
    # SHARED PREFABS: the same whole-document class (``office.prefabs.SHARED_PREFAB_FAMILY``), nested ``<realm>/<prefab>.json``.
    SyncPathFamily(SyncFamily.PREFAB, _prefix("store/shared_prefabs/"), owner="prefab_store.apply_prefab_pull"),
    # SHARED LENS RECIPES: the same whole-document class (``lens.recipe_shelf.LENS_RECIPE_FAMILY``),
    # nested ``<workspace>/<recipe>.json`` and scoped to this realm's workspaces. A raw write would
    # put a peer's recipe on the shelf without its checks; nothing here ever reaches a monitor.
    SyncPathFamily(
        SyncFamily.LENS_RECIPE,
        _prefix("store/lens_recipes/"),
        owner="lens.recipe_shelf.apply_lens_recipe_pull",
    ),
    # The repo-slot documents: a key-wise merge (slot names union, tombstones by
    # issued_at, machines disjoint by id). A raw write would drop another machine's
    # accounting or resurrect a slot a newer declaration removed.
    SyncPathFamily(
        SyncFamily.WORKSPACE_SLOTS,
        _prefix("store/workspace_slots/"),
        owner="workspace_slots_sync.apply_workspace_slots_pull",
    ),
    SyncPathFamily(
        SyncFamily.PROFILE_FILE,
        _prefix("store/profile_files/"),
        owner="profile_artifact_sync.apply_profile_artifact_pull",
        derive_kind=_profile_file_kind,
    ),
)


def _destination_for_sync_path(rel: str) -> Path | None:
    """Where the generic pull loop may write ``rel``: the one destination-bearing
    row that claims it, else ``None`` — which always means an applier owns the
    family (``SyncPathFamily.owner`` names it)."""

    parts = Path(rel).parts
    for family in SYNC_PATH_FAMILIES:
        if family.destination is not None:
            target = family.destination(parts)
            if target is not None:
                return target
    return None


#: The realm subtree's own bookkeeping file: ``sidecar._write_sync_metadata`` rewrites it on every
#: publish (its ``generated_at`` is volatile). It is never an artifact.
REALM_MANIFEST_FILENAME: Final = "manifest.json"


def is_realm_bookkeeping_path(rel: str) -> bool:
    """True when the realm-subtree-relative ``rel`` is the realm's own bookkeeping, not a shared
    artifact: no family claims it, the publish never compares or carries it as an artifact, the
    pull never applies it, and history and the incoming counts never name it. The ONE reader of
    that fact (RT-FU-A-REALM-PULL-PREVIEW-COUNTS-THE-REALM-MANIFEST-AS-AN-ARTIFACT): the publish
    compare, the subtree walk, the history rows and the incoming counts each read it here."""

    return Path(rel).name == REALM_MANIFEST_FILENAME


def _kind_for_sync_path(rel: str) -> str:
    """The kind of the first family whose ``match`` claims ``rel``, else ``artifact``."""

    for family in SYNC_PATH_FAMILIES:
        if family.match(rel):
            return family.kind_of(rel)
    return SyncFamily.ARTIFACT


def is_secretish_path(rel: str) -> bool:
    parts = {part.lower() for part in Path(rel).parts}
    return bool(parts & SECRET_PATH_MARKERS)


#: File-name globs (case-insensitive, matched against each path part) that never leave a folder, beside
#: ``SECRET_PATH_MARKERS``: the ruled ``.env*``, ``id_rsa*``, ``*.pem``, ``*.key`` and the usual key and
#: credential files. ``.env*`` only bites through a path the default skip does not hide; it stays as ruled.
_SECRET_NAME_PATTERNS = (
    ".env*",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "credentials.*",
    "*.credentials",
    "service-account*.json",
)


def is_secret_file_name(rel: str) -> bool:
    """A key or credential file by its name, or one filed under such a name."""

    # MUTATION: return False here and test_publishing_adds_its_own_secret_names reddens.
    return any(fnmatch.fnmatchcase(part.lower(), pattern) for part in PurePosixPath(rel).parts for pattern in _SECRET_NAME_PATTERNS)


def _is_hard_excluded_path(rel: str) -> bool:
    parts = {part.lower() for part in Path(rel).parts}
    return bool(parts & HARD_EXCLUDED_PATH_PARTS)
