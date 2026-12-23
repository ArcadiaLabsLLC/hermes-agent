"""Realm sync's value types and the constants every other module reads.

The error, the artifact, the membership boundary, the secret/state path sets and
the ``.gitattributes`` pin. A leaf: it imports nothing from this package, so the
appliers that import back into realm sync (``profile_artifact_sync``,
``realm_membership``, ``sync_admission``) land on a module that imports no applier.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from collections.abc import Mapping
from typing import Any

from hermes_constants import get_hermes_home

from agent_runtime.install_roots import roots
from agent_runtime.store import DERIVED_CACHE_DIRNAME
from agent_runtime.install_roots import MACHINE_ROOTS_FILENAME
from agent_runtime.vocabulary import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, Realm, Refusal, yaml_io

__layer__ = "models"
__all__ = [
    "projection_bytes",
    "read_projection",
    "BASE_PROFILE_NAME",
    "HARD_EXCLUDED_PATH_PARTS",
    "SECRET_PATH_MARKERS",
    "_REALM_SYNC_GITATTRIBUTES",
    "_REALM_SYNC_GITATTRIBUTES_MARKER",
    "MembershipDecision",
    "RealmMembershipProvider",
    "RealmSyncArtifact",
    "RealmSyncError",
    "_safe_display_path",
]


SECRET_PATH_MARKERS = {
    ".env",
    "auth.json",
    "credentials",
    "credential",
    "creds",
    "oauth",
    "private_key",
    "secret",
    "secrets",
    "state.db",
    "token",
    "tokens",
}
# The machine seed every free Hermes profile forks from. Its RAW settings never
# travel through realm sync (Office layout realm-sync plan §5.1) — only the
# allowlisted persona definitions bound to it do. Same spelling as
# the historical base persona id; kept as its own constant here because the guard
# is about the profile HOME, which is what the original persona-id guard missed.
BASE_PROFILE_NAME = "base"
HARD_EXCLUDED_PATH_PARTS = {
    "blueprints",
    "blueprint_runs",
    # The machine-root registry binds logical roots to absolute paths on THIS
    # box. It is the half of the portable-config split that must never travel —
    # publishing it would push one member's drive layout onto everyone else.
    MACHINE_ROOTS_FILENAME,
    # The other half of a repo slot's machine fill (build plan §3.2): this machine's
    # environment VALUES for each slot. Private like the roots; the slot document
    # carries only the set/missing/unknown accounting.
    "machine_slot_env.json",
    # This machine's setup runs (Clone / command steps, row H11): local paths and typed
    # endings of work that happened on one box.
    "machine_slot_runs.json",
    # Derived per-machine caches (D1.05 CF-2): parsed frontmatter keyed by THIS
    # box's file signatures; meaningless anywhere else (owner ruling 2026-10-10).
    DERIVED_CACHE_DIRNAME,
    "proofs",
    "runs",
    "state.db",
    "worker_sessions",
}
# ``SECRET_ASSIGNMENT_RE`` — the publish gate's secret rule — is imported from
# ``agent_runtime.vocabulary.redaction``, the ONE home for every spelling of "secret-ish
# key + separator + value". Read the header there for the JSON blind spot that
# consolidation retired (``{"token": "…"}`` matched none of the twelve
# copies). It stays re-exported from this module under its historical name, so
# ``office_store``/``sync_admission`` keep importing it from here; both may now
# do so eagerly if they wish, since ``redaction`` is stdlib-only and carries
# none of this module's weight.

# Canonical line-ending policy for the realm sync repo. The publisher already
# canonicalizes every artifact to LF (see ``vocabulary.canonicalize_text_bytes``); this
# repo-root ``.gitattributes`` makes member clones keep LF on checkout no matter
# what their local ``core.autocrlf`` is set to, so nobody re-flips the endings.
# ``text=auto`` leaves binary assets (skill PNG/JPG/… ) untouched. It is never an
# artifact, so it neither enters the artifact manifest nor the secret scanner.
_REALM_SYNC_GITATTRIBUTES = (
    "# Realm sync canonical line endings (managed by agent_runtime/realm_sync.py).\n"
    "# Published artifacts are written LF by the publisher; pin eol=lf so member\n"
    "# clones never re-flip endings on checkout regardless of local core.autocrlf.\n"
    "# text=auto leaves binary assets untouched.\n"
    "* text=auto eol=lf\n"
)
_REALM_SYNC_GITATTRIBUTES_MARKER = b"managed by agent_runtime/realm_sync.py"


class RealmSyncError(Refusal, RuntimeError):
    """A sync verb's typed refusal. ``code`` beside ``sync_conflict`` (unresolved
    merge in the repo), ``sync_behind`` and ``sync_push_rejected`` (another member
    published between our fetch and our push — the cure is a pull, which is why it is
    never ``sync_remote_unreachable``; RT-REALM-PUBLISH-RACE-SAYS-UNREACHABLE):
    ``sync_remote_moved`` — the host says the repository was renamed or moved
    (``realm_membership.host_refusal``; asking again cannot help);
    ``sync_remote_diverged`` — the personal
    repo a ``local:`` credential names holds an unrelated history that shares a path
    with this machine's (``safe_details.detail`` names them); ``sync_remote_mismatch``
    — the local repo's ``origin`` already names another remote (p10-work §2.6)."""

    wire_codes = {"confirmation_required": ERR_INVALID_PARAMS, "version_has_no_realm_subtree": ERR_NOT_FOUND,
                  "sync_remote_unreachable": ERR_HANDLER_FAILED}

    def __init__(self, code: str, message: str, *, retryable: bool = False, safe_details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.safe_details = safe_details or {}


@dataclass(frozen=True, slots=True)
class RealmSyncArtifact:
    kind: str
    source: Path
    relative_path: str
    destination: Path
    #: Synthesized published bytes. When set, THESE are what publish writes and
    #: ``source`` degrades to provenance (the file the projection was derived
    #: from). Added for the portable persona-config projection: the one artifact
    #: family that must never ship a raw file verbatim still rides the single
    #: publish lane — manifest, secret scan, EOL canonicalization, change
    #: detection — instead of growing a side channel.
    content: bytes | None = None
    #: The persona this artifact was resolved FOR, when it has one. Attribution
    #: only, never authority. ``sync_artifacts_for_workspace_agent`` used to
    #: infer it from a ``/<persona_token>/`` substring of the published path; the
    #: profile-file family publishes at a destination-shaped path
    #: (``store/profile_files/<profile>/…``) where that token no longer appears,
    #: so attribution is carried explicitly instead of guessed.
    persona_id: str | None = None

    def read_bytes(self) -> bytes:
        """The bytes this artifact publishes: synthesized content when present,
        otherwise the source file. Every publish-side reader MUST go through
        here — reading ``source`` directly would publish the raw file a
        synthesized artifact exists precisely to avoid."""

        if self.content is not None:
            return self.content
        return self.source.read_bytes()

    def row(self) -> dict[str, str]:
        return {
            "kind": self.kind,
            "path": self.relative_path.replace("\\", "/"),
            "destination": _safe_display_path(self.destination),
        }


@dataclass(frozen=True, slots=True)
class MembershipDecision:
    allowed: bool
    code: str | None = None
    message: str = ""


class RealmMembershipProvider:
    """Backend-authoritative realm sync authorization boundary.

    TODO(Stage 41 production wiring): replace this local allow stub with the
    Eternia backend route that maps server membership and server roles to
    pull/publish permissions, plus git credential brokering.
    """

    def authorize(self, realm: Realm, action: str) -> MembershipDecision:
        # ``realm`` is unused BY THIS IMPLEMENTATION and stays in the signature
        # deliberately: this is the authorization boundary, and the default
        # provider being realm-agnostic is a property of the default, not of
        # the contract. A real membership provider decides per realm, so
        # dropping the parameter here would force every future implementation
        # to widen the interface — and the 2026-08-19 dead-parameter sweep that
        # cut `build_snapshot`'s three pass-through stores deliberately left
        # this one, because "unused" and "not part of the question" are
        # different findings.
        if action not in {"pull", "publish", "status"}:
            return MembershipDecision(False, "invalid_request", f"unsupported sync action: {action}")
        return MembershipDecision(True)


def _safe_display_path(path: Path) -> str:
    try:
        return path.relative_to(get_hermes_home()).as_posix()
    except ValueError:
        try:
            return path.relative_to(roots.store_root()).as_posix()
        except ValueError:
            return path.name


def projection_bytes(document: Mapping[str, Any]) -> bytes:
    """A published projection's deterministic bytes: sorted keys, block style, LF. Republishing an unchanged
    projection is a byte-for-byte no-op, so the publish change-detector stays honest; lists keep their order."""

    text = yaml_io.dump(dict(document), sort_keys=True, default_flow_style=False, allow_unicode=True, width=4096)
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def read_projection(data: Any, kind: str, key: str) -> dict[str, dict[str, Any]] | None:
    """The bodies under ``key`` of a pulled projection document of ``kind``; ``None`` when the subtree carries
    no such projection (an older publisher). Absence is never a removal."""

    if not isinstance(data, dict) or data.get("kind") != kind:
        return None
    raw = data.get(key)
    if not isinstance(raw, dict):
        return {}
    return {str(k): value for k, value in raw.items() if isinstance(value, dict)}
