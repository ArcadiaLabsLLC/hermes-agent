"""Repo slots — the workspace declares, the machine fills, the agent is assigned (OWNER 2026-10-04).

Plan ``docs/agent-runtime-harness/archive/build-running-work-2026-10-04.md`` §3.

A WORKSPACE declares named **repo slots** (``launcher``, ``backend``, ``hermes``) — the
portable identity that travels with the realm: clone URL, default branch, the toolchain
kind, its context files (tools, keys and the ``.env`` are the repository's own setup recipe,
``workspace_slot_repo_recipe``). Each MACHINE fills each slot: the
local PATH (a workspace-scoped machine root, ``workspace_roots.<workspace>.<slot>``, through
the existing single write site ``write_machine_roots``) and the environment
(``workspace_slot_env``), both private and never synced, but ACCOUNTED FOR in this
document's ``machines.<id>`` block — set / missing / unknown per key, never a value and
never a path.

**The fill is per workspace** (plan ``work-slot-roots-per-workspace-2026-10-21.md``): two
workspaces that both declare ``brain`` bind two paths. A binding never writes a config root:
``${roots.launcher}`` expands to the slot folder of the config's own workspace, or — read with no
workspace — the one folder every binding agrees on, else a typed ``root_ambiguous``
(``root_tokens._resolve_root``). A slot the first report finds already bound here is marked
``adopted_existing_root`` (call 8g).

**No hard limits anywhere** (owner refinement 2026-10-04): no cap on slots, keys, tools or
machines. The document lives at ``workspace_slots_path`` (``store/workspace_slots/
<token>.json``), beside the workspace record and not inside it — the record syncs by
generic overwrite, this document merges key-wise (``workspace_slots_sync``).

This module is the document itself: its load and write, the declaration's validation and the
stale-write refusal. This machine's fill is ``workspace_slot_fills``; the key its report is filed
under is ``workspace_slot_machine``.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, UTC
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple

from utils import atomic_json_write

from agent_runtime.workspaces.announcements import SLOTS_WRITTEN
from agent_runtime.workspaces.locations import workspace_slots_dir, workspace_slots_path
from agent_runtime.store import workspace_path
from agent_runtime.install_roots import ROOT_NAME_RE
from agent_runtime.vocabulary import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND, Refusal
from agent_runtime.workspaces.slots.workspace_slot_recipe import text_carries_credential, url_carries_credential

__layer__ = "stores"

SLOTS_SCHEMA_VERSION = 1

REASON_INVALID_SLOT_NAME = "invalid_slot_name"
REASON_INVALID_CLONE_URL = "invalid_clone_url"
REASON_INVALID_DECLARATION = "invalid_declaration"
REASON_SLOT_NOT_DECLARED = "slot_not_declared"
REASON_INVALID_PATH = "invalid_path"
REASON_PATH_NOT_FOUND = "path_not_found"
REASON_STALE_REVISION = "stale_revision"
REASON_WORKSPACE_NOT_FOUND = "workspace_not_found"
REASON_REALM_PUBLISH_DENIED = "realm_publish_denied"
REASON_MACHINE_UNIDENTIFIED = "machine_identity_unavailable"
#: A declared clone URL never carries userinfo: no credential enters a synced record (call 8b).
REASON_CLONE_URL_CARRIES_CREDENTIAL = "clone_url_carries_credential"

#: A branch's plain name: never an option of git's.
BRANCH_RE = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._/-]*$")
_CLONE_URL_RE = re.compile(r"^(https?://\S+|ssh://\S+|[\w.-]+@[\w.-]+:\S+)$")


class SlotRefused(Refusal, ValueError):
    """A slot request this store will not apply; ``reason`` is the wire word."""

    wire_codes = {
        **dict.fromkeys(("unknown_step", "clone_url_carries_credential", "step_not_runnable",
                         "slot_has_repository", "unknown_category",
                         "category_not_source_controlled"), ERR_INVALID_PARAMS),
        **dict.fromkeys(("recipe_blank", "no_script", "slot_not_declared"), ERR_NOT_FOUND),
        **dict.fromkeys(("realm_publish_denied", "git_unavailable"), ERR_HANDLER_FAILED),
    }

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def stamp_epoch(text: Any) -> float | None:
    """Epoch seconds for an ISO stamp (naive read as UTC); None when unusable."""

    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw[:-1] + "+00:00" if raw.endswith("Z") else raw)
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).timestamp()


#: How far ahead of THIS machine's clock a stamp may run and still be believed, in seconds. Two
#: machines' clocks disagree by seconds, not minutes; a stamp past this bound is a broken clock
#: or a forged one, and believing it would let it outrank every honest write made until then.
STAMP_SKEW_SECONDS = 300.0


def stamp_horizon(now: float | None = None) -> float:
    """The latest epoch this machine believes: its own clock plus :data:`STAMP_SKEW_SECONDS`."""

    return (time.time() if now is None else now) + STAMP_SKEW_SECONDS


def stamp_in_future(text: Any, *, now: float | None = None) -> bool:
    """True when ``text`` parses and runs past :func:`stamp_horizon` (an unparseable stamp is not "future")."""

    epoch = stamp_epoch(text)
    return epoch is not None and epoch > stamp_horizon(now)


# ── the document ─────────────────────────────────────────────────────────────


def empty_document(workspace_id: str) -> dict[str, Any]:
    return {"schema_version": SLOTS_SCHEMA_VERSION, "workspace_id": workspace_id, "issued_at": "", "slots": {}, "machines": {}}


def load_document(workspace_id: str) -> dict[str, Any]:
    """The slot document, or an empty one. An unreadable file reads as empty — and is overwritten only by a declare."""

    try:
        payload = json.loads(workspace_slots_path(workspace_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty_document(workspace_id)
    if not isinstance(payload, dict) or payload.get("schema_version") != SLOTS_SCHEMA_VERSION:
        return empty_document(workspace_id)
    payload.setdefault("slots", {})
    payload.setdefault("machines", {})
    return payload


def write_document(workspace_id: str, document: dict[str, Any]) -> None:
    target = workspace_slots_path(workspace_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_json_write(target, document, indent=2, sort_keys=True)
    from agent_runtime.store import EventLog, emit_store_event

    emit_store_event(EventLog(), SLOTS_WRITTEN, {"workspace_id": workspace_id}, domain="workspaces")


def live_slots(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The declared slots that are not tombstoned."""

    return {name: slot for name, slot in (document.get("slots") or {}).items()
            if isinstance(slot, dict) and not slot.get("removed_at")}


def secret_keys(recipe: Any) -> frozenset[str]:
    """Every key the repository's setup recipe marks ``secret`` (env keys and ``.env`` keys alike).

    ``recipe`` is this computer's read of the slot's checkout (``workspace_slot_repo_recipe.slot_recipe``);
    a slot with no recipe has no secret keys.
    """

    return frozenset(getattr(recipe, "secret_keys", None) or ())


# ── declare ──────────────────────────────────────────────────────────────────


def _toolchain(value: Any) -> dict[str, Any]:
    """The declaration keeps only what the slot IS: ``toolchain.kind``.

    Tools, keys and the ``.env`` live in the repository's own setup recipe
    (03-transport-and-wire § Workspace slot methods): an older writer's ``tools`` / ``env_keys`` / ``dotenv`` are
    dropped here, never stored.
    """

    value = value or {}
    if not isinstance(value, dict):
        raise SlotRefused(REASON_INVALID_DECLARATION, "toolchain must be an object")
    return {"kind": str(value.get("kind") or "")}


def _context(value: Any) -> dict[str, Any]:
    value = value or {}
    files = value.get("files") if isinstance(value, dict) else None
    if files is not None and (not isinstance(files, list) or not all(_inside_checkout(f) for f in files)):
        raise SlotRefused(REASON_INVALID_DECLARATION, "context.files are relative paths inside the checkout")
    # None (or []) is the one-file default, resolved per turn; never materialized, so a later
    # change to the default reaches every declaration that did not choose.
    held = {"role": str((value or {}).get("role") or ""), "files": list(files) if files else None}
    brain_dir = value.get("brain_dir") if isinstance(value, dict) else None
    if brain_dir is not None:
        # The Work board's pinned queue directory (work-on-markdown §6.1).
        if not _inside_checkout(brain_dir):
            raise SlotRefused(REASON_INVALID_DECLARATION, "context.brain_dir is a relative path inside the checkout")
        held["brain_dir"] = brain_dir
    for key in ("document_dirs", "adr_dirs"):
        # A slot's document and ADR folders (the documents category reads them).
        dirs = value.get(key) if isinstance(value, dict) else None
        if dirs is not None:
            if not isinstance(dirs, list) or not all(_inside_checkout(d) for d in dirs):
                raise SlotRefused(REASON_INVALID_DECLARATION, f"context.{key} are relative paths inside the checkout")
            held[key] = list(dirs)
    gate = value.get("gate") if isinstance(value, dict) else None
    if gate is not None:
        # The batch landing gate's commands for this slot (p10-work §3, RT-BATCH-GATE-PER-SLOT-COMMAND).
        if not isinstance(gate, list) or not all(isinstance(c, str) and c.strip() for c in gate):
            raise SlotRefused(REASON_INVALID_DECLARATION, "context.gate is a list of non-empty command strings")
        if any(text_carries_credential(c) for c in gate):
            raise SlotRefused(REASON_INVALID_DECLARATION, "context.gate names no credential")
        held["gate"] = [c.strip() for c in gate]
    return held


def load_shareable(root: Path | str, file: str, load: Any) -> Any:
    """``file`` of the bound folder ``root`` through the turn's loader ``load``, when it is one the person could share
    anyway: inside the folder, behind no link that leaves it, and no key or credential file. Otherwise a receipt that
    says ``not_shareable``. The names come from a declaration, which a realm's copy may have written."""

    from agent.file_safety import get_read_block_error
    from agent_runtime.realm_kit import is_secret_file_name, is_secretish_path

    def named_so(rel: str) -> bool:
        return ".git" in Path(rel).parts or is_secret_file_name(rel) or is_secretish_path(rel)

    folder = Path(root).resolve()
    path = folder / file
    if path.exists():
        target = path.resolve()
        # MUTATION: drop this test and test_a_slots_context_files_are_ones_the_person_could_share reddens.
        if (named_so(file) or not target.is_relative_to(folder) or named_so(target.relative_to(folder).as_posix())
                or get_read_block_error(str(target)) is not None):
            return SimpleNamespace(content=None, receipt={"path": str(path), "name": path.name, "included": False,
                                                          "status": "not_shareable"})
        path = target
    return load(str(path), allowed_names=None)


def _inside_checkout(value: Any) -> bool:
    return (isinstance(value, str) and bool(value) and ".." not in value.replace("\\", "/").split("/")
            and not Path(value).is_absolute())


def normalize_declaration(entry: Any) -> tuple[str, dict[str, Any]]:
    """``(name, {repo, toolchain, context})`` for one declared slot, or :class:`SlotRefused`."""

    if not isinstance(entry, dict):
        raise SlotRefused(REASON_INVALID_DECLARATION, "every slot is an object")
    name = str(entry.get("name") or "")
    if not ROOT_NAME_RE.match(name):
        raise SlotRefused(REASON_INVALID_SLOT_NAME, f"{name!r} is not a root name ([A-Za-z0-9_]+)")
    repo = entry.get("repo") or {}
    clone_url = str(repo.get("clone_url") or "") if isinstance(repo, dict) else ""
    if not clone_url and isinstance(repo, dict) and repo.get("local") is True:
        # A LOCAL slot (the Work default brain, work-on-markdown §4): no remote until one is declared.
        return name, {
            "repo": {"clone_url": None, "default_branch": _declared_branch(repo), "local": True},
            "toolchain": _toolchain(entry.get("toolchain")),
            "context": _context(entry.get("context")),
        }
    if not _CLONE_URL_RE.match(clone_url):
        raise SlotRefused(REASON_INVALID_CLONE_URL, f"{clone_url!r} is not an http(s) or ssh clone URL")
    if url_carries_credential(clone_url):
        raise SlotRefused(REASON_CLONE_URL_CARRIES_CREDENTIAL, "a clone URL names no userinfo; the machine's git authenticates")
    return name, {
        "repo": {"clone_url": clone_url, "default_branch": _declared_branch(repo)},
        "toolchain": _toolchain(entry.get("toolchain")),
        "context": _context(entry.get("context")),
    }


#: The parts of a slot record a declaration decides.
_DECLARED_PARTS = ("repo", "toolchain", "context")


def slot_revision(slot: dict[str, Any]) -> int:
    """The slot record's edit counter: ``revision``, else an older writer's ``recipe.revision`` (read old, write new).

    The realm merge ranks a slot by it first (``workspace_slots_sync``): a changed declaration or
    a removal advances it, so neither loses to an older decision on a peer.
    """

    value = slot.get("revision")
    if value is None:
        value = (slot.get("recipe") or {}).get("revision") if isinstance(slot.get("recipe"), dict) else 0
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError):
        return 0


def _declared_branch(repo: dict[str, Any]) -> str:
    """The declared branch, ``main`` when none; only a branch's plain name, which is all git is ever given it as."""

    branch = str(repo.get("default_branch") or "main")
    # MUTATION: answer ``branch`` at once and test_a_declared_branch_is_a_plain_name reddens.
    if not BRANCH_RE.match(branch) or ".." in branch:
        raise SlotRefused(REASON_INVALID_DECLARATION, "default_branch is not a branch name")
    return branch


def _record(held: dict[str, Any], **fields: Any) -> dict[str, Any]:
    """``held`` with ``fields`` written over it; the retired in-declaration ``recipe`` is dropped on the write."""

    return {k: v for k, v in {**held, **fields}.items() if k != "recipe"}


def _fresh_document(workspace_id: str, issued_at: str) -> dict[str, Any]:
    """The document a declare writes into, or ``stale_revision`` when ``issued_at`` is older than its last write."""

    document = load_document(workspace_id)
    refuse_stale(document.get("issued_at"), issued_at)
    return document


def refuse_stale(last_stamp: Any, issued_at: str) -> None:
    """``stale_revision`` when ``issued_at`` is older than ``last_stamp`` (the record's last write).

    A stored stamp past this machine's horizon (a broken or forged clock, pulled or local) is not
    believed, so it can never wedge every later declare as ``stale_revision``; the first honest
    declare replaces it and the check holds again from there. Shared with ``workspace_categories``.
    """

    last, issued = stamp_epoch(last_stamp), stamp_epoch(issued_at)
    if issued is None:
        raise SlotRefused(REASON_INVALID_DECLARATION, "issued_at must be an ISO-8601 stamp")
    if last is not None and last <= stamp_horizon() and issued < last:
        raise SlotRefused(REASON_STALE_REVISION, "a newer declaration already landed")


def apply_declared_set(document: dict[str, Any], slots: Any, *, issued_at: str,
                       machine: str) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """REPLACE ``document``'s declared set in place: ``(declared, tombstoned names)``.

    The one declare rule for a workspace slot document: names missing
    from ``slots`` are tombstoned (revision bumped), never deleted; a tombstoned name declared again
    comes back; a slot that stays keeps its revision. ``document["issued_at"]`` is stamped.
    """

    if not isinstance(slots, list):
        raise SlotRefused(REASON_INVALID_DECLARATION, "slots must be a list")
    declared = dict(normalize_declaration(entry) for entry in slots)
    current = document.setdefault("slots", {})
    for name, body in declared.items():
        current[name] = _declared_record(current.get(name) or {}, body, issued_at=issued_at, machine=machine)
    tombstoned = [name for name, slot in current.items() if name not in declared and not slot.get("removed_at")]
    for name in tombstoned:
        current[name] = _record(current[name], revision=slot_revision(current[name]) + 1,
                                toolchain=_toolchain(current[name].get("toolchain")), removed_at=issued_at, issued_at=issued_at)
    document["issued_at"] = issued_at
    return declared, tombstoned


def _declared_record(held: dict[str, Any], body: dict[str, Any], *, issued_at: str, machine: str) -> dict[str, Any]:
    changed = bool(held) and (bool(held.get("removed_at")) or any(held.get(k) != body[k] for k in _DECLARED_PARTS))
    return _record(body, revision=slot_revision(held) + (1 if changed else 0),
                   declared_at=issued_at, declared_by_machine=machine, issued_at=issued_at, removed_at=None)


def declare_one_slot(workspace_id: str, entry: Any, *, issued_at: str, machine: str) -> dict[str, Any]:
    """Declare ONE slot and leave every other slot as it is — nothing is tombstoned.

    The second write site beside ``workspace_slot_declare.declare`` (whose call REPLACES the set): the default brain's
    promotion (p10-work §2.5, ``work_store.brain_promotion._declare_brain_slot``) adds slot ``brain``
    without knowing the rest of the set. Same normalization, same ``stale_revision`` check, same
    revision bump when the slot's decision changed; the document's ``issued_at`` is stamped.
    """

    name, body = normalize_declaration(entry)
    document = _fresh_document(workspace_id, issued_at)
    current = document.setdefault("slots", {})
    current[name] = _declared_record(current.get(name) or {}, body, issued_at=issued_at, machine=machine)
    document["issued_at"] = issued_at
    unshared = enforce_share_rule(document)
    document["workspace_id"] = workspace_id
    write_document(workspace_id, document)
    return {"document": document, "declared": [name], "tombstoned": [], "categories_unshared": unshared}


class ResolvedSlot(NamedTuple):
    """A slot a reader named and its live declaration in the workspace's slot document."""

    slot: str
    declaration: dict[str, Any]


def resolve_slot(workspace_id: str | None, slot: str) -> ResolvedSlot | None:
    """The live declaration ``workspace_id``'s slot document holds for ``slot``; None when it declares none."""

    if workspace_id is None:
        return None
    body = live_slots(load_document(workspace_id)).get(slot)
    return ResolvedSlot(slot, body) if body is not None else None


# ── what detection watches ───────────────────────────────────────────────────


def realm_workspace_ids() -> list[str]:
    """Every workspace of the ACTIVE realm (call 4c); with no active realm, every slot document."""

    from agent_runtime.store import RealmStore, WorkspaceStore

    realm_id = RealmStore().active_id()
    if not realm_id:
        directory = workspace_slots_dir()
        documents = sorted(directory.glob("*.json")) if directory.is_dir() else []
        return [load_document_from(path).get("workspace_id") or path.stem for path in documents]
    return sorted(ws.id for ws in WorkspaceStore().list_all(include_archived=False) if ws.realm_id == realm_id)


def load_document_from(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def require_workspace(workspace_id: Any) -> str:
    """``workspace_id`` when it names a workspace this store holds; else :class:`SlotRefused`
    (``invalid_declaration`` for a blank one, ``workspace_not_found``)."""

    if not isinstance(workspace_id, str) or not workspace_id.strip():
        raise SlotRefused(REASON_INVALID_DECLARATION, "workspace_id is required")
    if not workspace_path(workspace_id).exists():
        raise SlotRefused(REASON_WORKSPACE_NOT_FOUND, workspace_id)
    return workspace_id


def require_publish_right(workspace_id: str, credential: Any = None) -> None:
    """``slots.declare`` — whoever may PUBLISH the realm (call 8a).

    The realms door's answer (``realm_sync.may_publish``): a server-less realm answers the
    local allow stub; a server-bound realm needs the launcher-brokered credential and fails
    CLOSED without one. A workspace in no realm has nothing to publish, so its declaration is
    this machine's own.
    """

    from agent_runtime.realm_kit import RealmSyncError
    from agent_runtime.realm_membership import may_publish
    from agent_runtime.store import RealmStore, WorkspaceStore

    workspace = WorkspaceStore().get(workspace_id)
    if not workspace.realm_id:
        return
    try:
        may_publish(RealmStore().get(workspace.realm_id), credential)
    except RealmSyncError as exc:
        raise SlotRefused(REASON_REALM_PUBLISH_DENIED, exc.code) from exc


__all__ = [
    "CATEGORIES",
    "CHATS",
    "DOCUMENTS",
    "BOARDS",
    "ARTIFACTS",
    "source_controlled",
    "category",
    "enforce_share_rule",
    "ResolvedSlot",
    "SlotRefused",
    "declare_one_slot",
    "live_slots",
    "load_document",
    "require_publish_right",
    "require_workspace",
    "resolve_slot",
    "write_document",
]


# ── the workspace's categories in its slot document (pure) ──────────────────────

#: What a workspace shares, each a folder inside one of its slots.
CATEGORIES = ("chats", "documents", "boards", "artifacts")
CHATS, DOCUMENTS, BOARDS, ARTIFACTS = CATEGORIES
#: A fifth until 2026-12-25, with the workspace's description and instructions in the document; an older Hermes still
#: writes both.
RETIRED_CATEGORY = "guidance"


def source_controlled(record: dict[str, Any], slot: Any) -> bool:
    """True when ``slot`` is a live slot of the record with a clone URL (not ``repo.local``)."""

    held = live_slots(record).get(slot) if isinstance(slot, str) else None
    repo = (held or {}).get("repo") or {}
    return bool(repo.get("clone_url")) and not repo.get("local")


def category(record: dict[str, Any], name: str) -> dict[str, Any]:
    """The category's declaration, or the unset default (no folder, not shared)."""

    held = (record.get("categories") or {}).get(name)
    if isinstance(held, dict):
        return held
    return {"slot": None, "subpath": f".eternia/{name}", "shared": False,
            "issued_at": None, "revision": 0}


def enforce_share_rule(record: dict[str, Any]) -> list[str]:
    """Unshare every category whose slot is not source-controlled; drop :data:`RETIRED_CATEGORY` and its text.

    Runs after a declare (a slot made local or removed) and after a merge (a peer's share beside a
    local slot change), so the owner's rule holds for the record whatever wrote it. Returns the
    categories it unshared.
    """

    unshared = []
    for name, held in sorted((record.get("categories") or {}).items()):
        if name in CATEGORIES and isinstance(held, dict) and held.get("shared") \
                and not source_controlled(record, held.get("slot")):
            record["categories"][name] = {**held, "shared": False}
            unshared.append(name)
    record.pop(RETIRED_CATEGORY, None)
    (record.get("categories") or {}).pop(RETIRED_CATEGORY, None)
    return unshared
