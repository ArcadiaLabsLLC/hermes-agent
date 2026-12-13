"""The store epoch: the one integer an older edition compares before it opens a shared namespace.

Plan: ``EterniaLauncher/docs/archive/embedded_hermes/EDITION_SWITCH_NAMESPACE_STORE_2026-10-20.md`` §4
(row ``RT-STORE-EPOCH``). Owner ruling 2026-10-20: guard on a BREAKING-change epoch, never on the
version; an additive change never raises it. Both editions open one shared namespace, so the store
records which epoch last shaped it and a build that reads an older shape refuses to open a newer one.

* :data:`STORE_EPOCH` — the epoch THIS build reads and writes; always ``1 + count(breaking entries)``.
* :data:`MIGRATION_REGISTRY` — one entry per store-shape change: ``{id, date, store, breaking, reason}``,
  and a breaking entry also carries ``raises_to`` (the epoch it raised the store to).
* ``namespace.json`` carries ``epoch {value, raised_at, raised_by{commit, edition, hermes_version}}``
  and ``last_written_by {commit, edition, hermes_version, at}`` (provenance, never compared). A missing
  ``epoch`` block is epoch 0; a block this build cannot parse is NEWER (fail closed).
* :func:`decide` is the verdict table; :func:`guard` applies it to a manifest and stamps on an open.
* ``python -m agent_runtime.store_epoch`` prints ``{"schema": 1, "store_epoch": N}`` for the release lane.

Stdlib only and importable before any store I/O: ``hermes_cli.fork_install.namespace_bootstrap`` loads this file
without importing the ``agent_runtime`` package (whose ``__init__`` imports the models), so it must
never import from ``agent_runtime``.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

__layer__ = "stores"

CONSENT_ENV = "HERMES_STORE_EPOCH_CONSENT"
LAUNCHER_ENV = "HERMES_LAUNCHER_SPAWNED"
PRINT_SCHEMA = 1

#: Every store-shape change that landed, oldest first. Append; never rewrite an entry.
#: ``pins_sha256`` is :func:`pins_digest` of ``store_shape_pins.json`` AFTER the change: the newest
#: entry must name the pins in the tree, so re-pinning a changed shape forces a new entry
#: (``tests/agent_runtime/test_store_epoch_gate.py``, row RT-STORE-EPOCH-GATE).
MIGRATION_REGISTRY: tuple[dict[str, Any], ...] = (
    {
        "id": "store-epoch-baseline",
        "date": "2026-10-20",
        "store": "all",
        "breaking": False,
        "reason": "epoch 1 is the store shape the guard was introduced over; every older namespace reads it",
        "pins_sha256": "f4ecdffef54e3dcde754394adeaa4a6ae694f41b0de97b5f8edaad2030288aef",
    },
    {
        "id": "course-checkouts-dir",
        "date": "2026-10-21",
        "store": "all",
        "breaking": False,
        "reason": "additive: paths.course_dir / course_checkout_dir / course_worktrees_dir under a new "
                  "top-level courses/ (git course clones); no existing path moves, an older edition never reads it",
        "pins_sha256": "a79581ac1ebbd865f268c67c1488d502de738fd9309ed7bbefd741a9a51286ea",
    },
    {
        "id": "work-worktree-keyed-by-checkout",
        "date": "2026-10-21",
        "store": "all",
        "breaking": False,
        "reason": "paths.work_worktree_dir moves from worktrees/<slot> to worktrees/<slot>-<checkout_token> and "
                  "work_worktrees_dir names the parent (lane w1021j-work); a worktree is a derived cut of a slot "
                  "checkout, so an older edition re-cuts at its own path and the newer one reads the old as a "
                  "stale-worktree receipt; nothing is lost or misread",
        "pins_sha256": "446e0d76d5fdf603281ad3f747e1febc813ad6d7d625ffbe6f60e6af5ed5ebd7",
    },
    {
        "id": "upstream-v0.22.4-state-schema-32",
        "date": "2026-10-22",
        "store": "state.db",
        "breaking": False,
        "reason": "upstream v0.22.4 (#140315) bumps hermes_state SCHEMA_VERSION 31 -> 32 with no data migration: "
                  "the runtime_epoch / session_admissions / worker_executions / worker_receipts tables and three "
                  "columns are additive (executescript + _reconcile_columns on every writable open), and an older "
                  "edition only upgrades a lower schema_version, never refuses a higher one",
        "pins_sha256": "5b78d48e0911dd5107d144a6afda04a68463a92db5760b4f2b8bcf914ffd4dab",
    },
    {
        "id": "machine-roots-schema-3-named-halves",
        "date": "2026-10-26",
        "store": "machine_roots.json",
        "breaking": False,
        "reason": "additive: schema 3 writes config_roots + slot_folders beside the roots / workspace_roots "
                  "mirrors an older edition reads (roots still carries every slot bound to one folder), upgraded "
                  "once in workspace_slots.scoped_roots (plan machine-roots-two-halves-2026-10-26 §2.1, §2.4); "
                  "dropping the old keys is a later breaking entry",
        "pins_sha256": "5b78d48e0911dd5107d144a6afda04a68463a92db5760b4f2b8bcf914ffd4dab",
    },
    {
        "id": "slot-worktrees-and-assignment-store-retired",
        "date": "2026-10-26",
        "store": "all",
        "breaking": False,
        "reason": "two path-table moves, pinned together by lane w1026c-h-fork: paths.slot_worktrees_path is "
                  "additive (slot_worktrees/<workspace>/<slot>.json, 69b6dec1f0; an older edition never reads it), "
                  "and paths.persona_assignment_path left with PersonaAssignmentStore (72a4f8d3ba), whose residual "
                  "rows are archived byte-for-byte under persona_assignments_archive/; an older edition reads an "
                  "empty persona_assignments/ as no assignments, which is the live census (0), and mints none",
        "pins_sha256": "6c79a0aa3224ff2c50d9095abba03af719be6bcac551a7cf2a0dc962bee5f2f7",
    },
    {
        "id": "messaging-refused-senders-dir",
        "date": "2026-10-27",
        "store": "all",
        "breaking": False,
        "reason": "additive: paths.messaging_refused_dir names messaging/refused/<platform>.json, the last "
                  "refused strangers the bridge dropped (ab3f070f7d, RT-MESSAGING-REFUSED-RECENT); no existing "
                  "path moves and an older edition never reads it. Pinned late by lane w1028a-h-plan "
                  "(FH-BASELINE-PINS-AND-MUTATION-ANCHORS)",
        "pins_sha256": "aed485911d1280824f2e77e27a2ecd82687f773c360821ff4979c55073b7017d",
    },
    {
        "id": "events-journal-id",
        "date": "2026-10-29",
        "store": "all",
        "breaking": False,
        "reason": "additive: paths.events_journal_path names events_journal.json, the journal id "
                  "runtime.events.after mints once so a cursor from another store is never read as an offset "
                  "here (RT-LAUNCHER-EVENT-CURSOR, lane w1029a-h-rt-b); no existing path moves and an older "
                  "edition never reads it",
        "pins_sha256": "0b39ac4fc41732c7e78595bf6a1c3056a1e567b18e054fa63f3bb16720aaa5b1",
    },
    {
        "id": "launcher-supervision-state",
        "date": "2026-10-29",
        "store": "all",
        "breaking": False,
        "reason": "additive: paths.launcher_supervision_state_path names launcher_supervision/state.json, the "
                  "relaunch budget and last beat (RT-LAUNCHER-RELAUNCH, lane w1029a-h-rt-b); no existing path "
                  "moves and an older edition never reads it",
        "pins_sha256": "f0a749e771eccd3e88a99b559b53aa4bf24141f4139cfdf9b614caf79a8ca2cb",
    },
    {
        "id": "project-records-and-project-slot-fills",
        "date": "2026-10-29",
        "store": "all",
        "breaking": False,
        "reason": "additive (lane w1029a-h-proj, RT-PROJECT-RECORD-STORE / RT-PROJECT-SLOT-REKEY): paths.projects_dir / "
                  "project_path name store/projects/<id>.json (family project); machine_roots.json schema 4 adds "
                  "project_roots beside slot_folders and machine_slot_env.json a projects collection beside "
                  "workspaces; slot_worktrees_path's first segment may be a Project id. Each workspace slot document "
                  "migrates into Project ws-<workspace> and stays in place stamped migrated_to, and its fills, env fills "
                  "and worktree records are COPIED to the Project's keys, so an older edition still reads every "
                  "document and every workspace-keyed fill it wrote; nothing moves out from under it",
        "pins_sha256": "dd4409ded46ab00a47cfbe3ea4562647b696ad907e30a5bb4c58473ecd325501",
    },
    {
        "id": "project-chat-export-cursors",
        "date": "2026-10-29",
        "store": "all",
        "breaking": False,
        "reason": "additive (lane w1029a-h-proj, RT-PROJECT-CHAT-TURN-LOGS): paths.project_chat_export_path names "
                  "store/project_chat_exports/<project>/<session>.json, a shared chat's machine-local export "
                  "cursor; no existing path moves and an older edition never reads it",
        "pins_sha256": "28c1b9b459e5015cf347efd45bb80642350d80495969c476589ba43e26d4309b",
    },
    {
        "id": "project-shared-chat-store",
        "date": "2026-10-29",
        "store": "all",
        "breaking": False,
        "reason": "additive (lane w1029a-h-proj, RT-PROJECT-CHAT-SHARED-FOLD): the paths table names "
                  "store/project_chats/<project>.db (a SessionDB that is never a chat head) and "
                  "project_chat_fold_path its fold offsets; no existing path moves, an agent's own state.db is "
                  "never written, and an older edition never reads either",
        "pins_sha256": "07e2910843f70b153038fa7bcdccd31e84d902e7039f9d5e4532b64e69031e5d",
    },
    {
        "id": "launcher-supervision-games-dir",
        "date": "2026-10-29",
        "store": "all",
        "breaking": False,
        "reason": "additive (lane w1029b-h-rt, RT-GAME-PROCESS-WATCH; pinned at landing w1029b-h-land): "
                  "paths.launcher_supervision_games_dir names store/launcher_supervision/games/, one record per "
                  "watched game; no existing path moves and an older edition never reads it",
        "pins_sha256": "6b5efbfffde7c5d874ff60c5f5d2893db9d6fc80e3f381e328b44c78537d64a7",
    },
    {
        "id": "runtime-instances-residue",
        "date": "2026-10-29",
        "store": "all",
        "breaking": False,
        "reason": "subtractive (lane w1029c-h-a, DC-RUNTIME-INSTANCES-DIR-RESIDUE): GoalRuntimeInstance and "
                  "paths.runtime_instances_dir / runtime_instance_path leave; nothing has written "
                  "store/runtime_instances/ since S53, the directory is not deleted, and an older edition reads "
                  "it exactly as before",
        "pins_sha256": "471019867cdb4b16f515fbf53d6f2d2c250d78f7140b0d8ef31133475b8f7143",
    },
    {
        "id": "workspace-shared-chat-store",
        "date": "2026-11-04",
        "store": "all",
        "breaking": False,
        "reason": "additive (lane w1104a-wsabsorb, RT-WS-ABSORB-CONTENT-DOC): the paths table names "
                  "store/workspace_chats/<ws>.db, workspace_chat_fold/<ws>.json and "
                  "workspace_chat_exports/<ws>/<session>.json, a workspace's shared chat store, fold offsets "
                  "and export cursors; the workspace slot document gains categories and guidance keys an "
                  "older edition ignores; no existing path moves",
        "pins_sha256": "393cfbd4701746087ff3547b907959b3d02fc43cf02ed0e6c5a7692c5e98eed7",
    },
    {
        "id": "workspace-absorbs-projects",
        "date": "2026-11-04",
        "store": "all",
        "breaking": False,
        "reason": "subtractive (lane w1104a-wsabsorb2, RT-WS-ABSORB-RETIRE-PROJECT): paths.projects_dir / "
                  "project_path / project_chat_export_path / project_chat_store_path / project_chat_fold_path "
                  "leave the paths table and Workspace loses project_ids / project_assignment_revision; the "
                  "first-boot merge (RT-WS-ABSORB-MIGRATION) already folded every Project into its workspace "
                  "and removed those files and keys, machine_roots.json stays schema 3, and no existing "
                  "workspace path moves",
        "pins_sha256": "c1adb571eb97769c49fa7bacf4c16e33ee1afe7c77609e2410453cd578342022",
    },
    {
        "id": "upstream-v0.23.1-state-schema-33",
        "date": "2026-11-10",
        "store": "state.db",
        "breaking": False,
        "reason": "upstream v0.23.1 (f483ce2667, #150198) bumps hermes_state SCHEMA_VERSION 32 -> 33 for a "
                  "data-only migration that re-tags delegate subagent rows missing _delegate_from; no table or "
                  "column moves, and an older edition only upgrades a lower schema_version, never refuses a "
                  "higher one",
        "pins_sha256": "a905a503745d5a1d7657d8c0e2f21e556de132bdcc297869f55c9721636721be",
    },
    {
        "id": "default-realm-pointer-and-per-realm-sync-clones",
        "date": "2026-11-15",
        "store": "all",
        "breaking": False,
        "reason": "additive (RT-ACCOUNT-DEFAULT-REALM 044af6ebba, RT-REALM-SYNC-ONE-CLONE-PER-REALM 4d344a43bd; "
                  "pinned late by FH-MAIN-LANDING-GATE-RED-AT-1633EC8F55): the paths table names "
                  "store/default_realm.json, the account's default-realm pointer an older edition ignores, and "
                  "realm_sync/_clones/<realm>, each realm's own sync clone; the old shared clone is copied, "
                  "never moved or deleted, so an older edition still finds it; no existing path moves",
        "pins_sha256": "fb00f209aefc29c0e62c6a23cb88dccc1207d381026d4b2a22feb9100f3b2e26",
    },
    {
        "id": "lens-recipe-shelf",
        "date": "2026-11-15",
        "store": "all",
        "breaking": False,
        "reason": "additive (RT-LENS-RECIPE-SHELF-SHARE-AND-ADD 3faf6ffa4e): the paths table names the Lens "
                  "recipe shelf store/lens_recipes/<workspace>/<recipe>.json and its realm-sync baseline and "
                  "conflict places; an older edition has no reader for them and ignores the folder; no existing "
                  "path moves",
        "pins_sha256": "040598973cbacb60ba7ac8aab77900897f8432691ba322f2d5b4d950a69ea7f1",
    },
    {
        "id": "realm-held-records-chat-moves-and-publishing-clones",
        "date": "2026-11-21",
        "store": "all",
        "breaking": False,
        "reason": "additive (6383c64d89 RT-REALM-PUBLISHING-PUSHES-A-FOLDER, ce3b47fc6a, 68a504deb7, a72387f645, "
                  "66c9e5bc4d; pinned late by the 2026-11-21 red-fix pass): the paths table names "
                  "store/persona_chat_moves.json, each board's and office's realm_archived.json, "
                  "realm_sync/_publishing/<realm>, and realm_sync/<realm>/record_baseline.json and record_conflicts/; "
                  "an older edition has no reader for them and ignores them; no existing path moves",
        "pins_sha256": "37c66753af1b6b6db4838cff487743f4b9dd840e9b9ed5432e580595b1ca258d",
    },
    {
        "id": "session-schema-owner-workspace-chat-home-and-retired-assignment-paths",
        "date": "2026-12-04",
        "store": "all",
        "breaking": False,
        "reason": "pinned late (FH-FU-THE-STORE-SHAPE-GATE-READS-A-SESSION-STORE-CONSTANT-THAT-NO-LONGER-EXISTS): "
                  "the session schema pins read its new owner persistence.sqlite._schema_ddl (be3d6affc8 removed "
                  "hermes_state_common's copy; v33 -> v34 is data-only, 4f0214f1d4); the paths table drops the "
                  "reader-less persona_assignments_dir and persona_assignments_archive_dir (96652be2cc, f8a782dad8) and "
                  "moves a workspace's shared chat store from workspace_chats/<ws>.db to workspace_chats/<ws>/state.db "
                  "(24ac43b9df); an older edition reading this namespace finds no shared chats there, "
                  "and no compatibility is kept for it (owner 2026-11-22, no old-Hermes support)",
        "pins_sha256": "f7a1e4565fb59af94ed6dd74325e5b41bd1cf63f2f6084e64fe9fec18094b5f3",
    },
    {
        "id": "realm-skill-baseline-retired",
        "date": "2026-12-11",
        "store": "all",
        "breaking": False,
        "reason": "subtractive (lane w1127m-skillptr3, RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES "
                  "slice 3b): paths.skill_baseline_path leaves with the realm skill inbox and skill baselines "
                  "(a realm's skills folder in its clone is their home, git their baseline); the file is not "
                  "deleted and an older edition reads it exactly as before",
        "pins_sha256": "2afe1ab0c8fa2889b32b20af7859e200ecbd1ebbe2f6bdadd7917c50e563c0b3",
    },
)

#: ``1 + count(breaking entries)`` — ``tests/agent_runtime/test_store_epoch_gate.py`` holds it to that.
STORE_EPOCH = 1

#: The store-shape pins the gate compares with the tree (``SCHEMA_VERSION``, the ``SCHEMA_SQL`` digest,
#: the turn-record and runtime schema versions, every vocabulary record's (``*_records``, ``event_model``)
#: ``schema_version`` default and the ``paths.py`` path-table digest).
PINS_PATH = Path(__file__).resolve().with_name("store_shape_pins.json")


def load_pins(path: Path | None = None) -> dict[str, Any]:
    return json.loads((PINS_PATH if path is None else path).read_text(encoding="utf-8"))["pins"]


def pins_digest(pins: Mapping[str, Any]) -> str:
    """sha256 of the canonical JSON of *pins* — what a registry entry's ``pins_sha256`` names."""
    import hashlib

    return hashlib.sha256(json.dumps(dict(pins), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


VERDICT_OK = "ok"
VERDICT_RAISE = "raise"
VERDICT_NEWER = "newer"
VERDICT_CONSENT_REQUIRED = "consent_required"
VERDICT_UNSCOPED = "unscoped"

REFUSAL_NEWER = "namespace_epoch_newer"
REFUSAL_CONSENT_REQUIRED = "namespace_epoch_consent_required"
_REFUSALS = {VERDICT_NEWER: REFUSAL_NEWER, VERDICT_CONSENT_REQUIRED: REFUSAL_CONSENT_REQUIRED}

#: The tree this module runs from (its build stamp names the edition and commit).
_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def breaking_entries(registry: tuple[dict[str, Any], ...] | None = None) -> list[dict[str, Any]]:
    return [entry for entry in (MIGRATION_REGISTRY if registry is None else registry) if entry.get("breaking") is True]


def stored_epoch(manifest: Mapping[str, Any]) -> int | None:
    """The epoch a manifest records: 0 when it has no block, ``None`` when the block is unparseable."""
    if "epoch" not in manifest:
        return 0
    block = manifest.get("epoch")
    value = block.get("value") if isinstance(block, Mapping) else None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def would_raise(stored: int, registry: tuple[dict[str, Any], ...] | None = None) -> bool:
    """True when this build's registry holds a breaking entry above *stored*."""
    return any(int(entry.get("raises_to") or 0) > stored for entry in breaking_entries(registry))


def consented(env: Mapping[str, str], mine: int | None = None) -> bool:
    """Consent to raise is the launcher's: spawned by it, naming exactly this build's epoch."""
    mine = STORE_EPOCH if mine is None else mine
    return str(env.get(LAUNCHER_ENV) or "") == "1" and str(env.get(CONSENT_ENV) or "") == str(mine)


@dataclass(frozen=True, slots=True)
class Decision:
    verdict: str
    stored: int | None
    mine: int

    @property
    def refusal(self) -> str | None:
        return _REFUSALS.get(self.verdict)

    @property
    def opens(self) -> bool:
        return self.verdict in (VERDICT_OK, VERDICT_RAISE, VERDICT_UNSCOPED)

    def payload(self) -> dict[str, Any]:
        return {"stored": self.stored, "mine": self.mine, "verdict": self.verdict}


def decide(stored: int | None, env: Mapping[str, str], *, mine: int | None = None,
           registry: tuple[dict[str, Any], ...] | None = None) -> Decision:
    """The §4 verdict table. Pure; *mine* / *registry* default to this build's, read at call time."""
    mine = STORE_EPOCH if mine is None else mine
    if stored is None or stored > mine:
        return Decision(VERDICT_NEWER, stored, mine)
    if stored == mine or not would_raise(stored, registry):
        return Decision(VERDICT_OK, stored, mine)
    if consented(env, mine):
        return Decision(VERDICT_RAISE, stored, mine)
    return Decision(VERDICT_CONSENT_REQUIRED, stored, mine)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def provenance() -> dict[str, Any]:
    """``{commit, edition, hermes_version}`` of the executing tree, from its build stamp. Never raises."""
    stamp: dict[str, Any] = {}
    try:
        from hermes_cli.steward import read_install_stamp

        stamp = read_install_stamp(_PROJECT_ROOT)
    except Exception:
        stamp = {}
    return {
        "commit": stamp.get("commit") if isinstance(stamp.get("commit"), str) else None,
        "edition": "bundled" if stamp.get("payload") == "bundled" else "developer",
        "hermes_version": stamp.get("baseVersion") if isinstance(stamp.get("baseVersion"), str) else None,
    }


def epoch_block(value: int | None = None, origin: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The ``epoch`` block a store gets when it is created or raised."""
    return {"value": STORE_EPOCH if value is None else value, "raised_at": _now(), "raised_by": dict(origin or provenance())}


def last_written_block(origin: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {**(origin or provenance()), "at": _now()}


def _read_manifest(manifest_path: Path) -> dict[str, Any] | None:
    try:
        record = json.loads(Path(manifest_path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError):
        return {"epoch": "unreadable"}  # a manifest this build cannot read is a store it cannot vouch for
    return record if isinstance(record, dict) else {"epoch": "unreadable"}


def write_manifest(manifest_path: Path, record: Mapping[str, Any]) -> None:
    path = Path(manifest_path)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(dict(record), indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def stamped(record: Mapping[str, Any], *, raise_to: int | None = None,
            origin: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """*record* with ``last_written_by`` refreshed and, when *raise_to* is given, the epoch raised."""
    who = dict(origin or provenance())
    out = {**record, "last_written_by": last_written_block(who)}
    if raise_to is not None:
        out["epoch"] = epoch_block(raise_to, who)
    return out


def guard(manifest_path: Path | None, env: Mapping[str, str], *, write: bool = True) -> Decision:
    """Decide whether this build may open the namespace whose manifest is *manifest_path*.

    No manifest (the base root, or a namespace not created yet) is ``unscoped``: there is no shared
    store to guard. A refusal writes nothing. An open with *write* stamps ``last_written_by``, and a
    consented raise also stamps ``epoch.value = STORE_EPOCH``.
    """
    record = _read_manifest(manifest_path) if manifest_path is not None else None
    if record is None:
        return Decision(VERDICT_UNSCOPED, None, STORE_EPOCH)
    decision = decide(stored_epoch(record), env)
    if decision.opens and write:
        write_manifest(manifest_path, stamped(record, raise_to=STORE_EPOCH if decision.verdict == VERDICT_RAISE else None))
    return decision


EXIT_REFUSED = 2


def namespace_decision(env: Mapping[str, str], *, write: bool = True) -> Decision:
    """The decision for the namespace *env* names (``unscoped`` for the base root)."""
    from hermes_cli.fork_install import layout, namespace_stamp

    ns_id = namespace_stamp(env)
    manifest = layout(ns_id, env, long_paths=True).manifest_path if ns_id else None
    return guard(manifest, env, write=write)


def refuse_unreadable_store(emit: Callable[[dict[str, Any]], None], env: Mapping[str, str] | None = None,
                            *, write: bool = True) -> int | None:
    """The process-entry guard: ``None`` when the store opens, else :data:`EXIT_REFUSED` after one frame.

    The serve runs it as its first act after ``booting`` — before the root anchor, the skill install,
    the install identity and the serve token, every one of which writes into the store — so a refusal
    writes nothing. (Plan §4 says "after the socket lock"; in this tree the store is written before
    the socket lock is taken and a stdio serve takes none, so the guard runs earlier, not later.)
    The conversation worker runs it with ``write=False``: its serve, the same build, stamped this boot.
    """
    source = os.environ if env is None else env
    decision = namespace_decision(source, write=write)
    if decision.refusal is None:
        return None
    emit({"event": "namespace_refused", "pid": os.getpid(), "reason": decision.refusal,
          "namespace": str(source.get("HERMES_NAMESPACE") or ""), "epoch": decision.payload()})
    try:
        sys.stderr.write(json.dumps({"ok": False, "error": "namespace_refused", "reason": decision.refusal,
                                     "epoch": decision.payload()}) + "\n")
        sys.stderr.flush()
    except Exception:  # the frame is the receipt; stderr is a second audience
        pass
    return EXIT_REFUSED


def main() -> int:
    sys.stdout.write(json.dumps({"schema": PRINT_SCHEMA, "store_epoch": STORE_EPOCH}) + "\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
