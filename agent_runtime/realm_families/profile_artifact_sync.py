"""Merge-on-pull for the per-profile FILE artifacts a persona carries.

``c905569c1`` retired the wholesale-overwrite defect for ONE artifact kind
(``persona_config``). Four more mapped to real destinations in
``realm_sync._destination_for_sync_path`` and were still overwritten blind by the
generic write-loop in ``pull_realm_sync`` — no merge, no baseline, no hold, no
accounting:

===================  =========================================================
``profile_memory``   ``<profile_home>/memories/MEMORY.md``
``core_context``     ``<profile_home>/{AGENTS.md,CLAUDE.md,GEMINI.md}``
``persona_prompt``   ``<profile_home>/SOUL.md`` (once ``personas/<basename>``)
===================  =========================================================

**A member's accumulated ``MEMORY.md`` was destroyed by a realm pull.** That is
the most destructive payload in the system and the reason this module exists.

Two adjacent defects are fixed in the same pass:

(a) **Prompt destinations were keyed by the filename only.**
    ``profiles/<p>/personas/<persona>/system_prompt/<file>`` mapped to
    ``<profile_home>/personas/<basename>`` — the persona was read out of the
    published path and then dropped. Two personas on one profile with
    same-named prompt files clobbered each other (Office realm-sync plan §5.1,
    ``docs/archive/mission_control/2026-08-22-pre-consolidation/OFFICE_LAYOUT_REALM_SYNC_PLAN_2026-07-17.md`` in the
    launcher repo, named this; W-H4 fixed profile scoping but not the filename
    keying). Worse, the basename-keyed destination did not even round-trip: a
    prompt published from ``personas/neko/SOUL.md`` was written to
    ``personas/SOUL.md``, so the pulled file was **orphaned and dead on arrival**.

(b) **Pull-side secret scanning had a hole.** ``_assert_no_secret_artifacts``
    only covers the artifacts the generic loop maps; every specialized applier
    bypassed it. Closed by :mod:`agent_runtime.realm_kit.sync_admission`, which this lane
    and the board / office / skill lanes all now run.

Design
------

**One shape, not a second one.** Decisions come from the SHARED
``sync_merge.classify_three_way_pull`` against a never-synced baseline sidecar,
with the same adopt / converge / kept_local / held / retained / refused
vocabulary and per-entity refusal isolation the persona-config lane uses.

**Member-accumulated state is never overwritten.** ``MEMORY.md`` and the
core-context files are not definitions — they are what a member's agent
accumulated. The semantics are adopt-if-absent, converge-if-identical, and
**hold on divergence**: a member's copy that differs from the recorded baseline
is left untouched and surfaced, forever if need be, until the operator resolves
it (``hermes harness realm sync resolve``). There is deliberately no prose
merge: markdown is not structured config and a 3-way text merge here would be
worse than a hold. :func:`_may_write` is the single invariant every write passes
through, and ``test_profile_artifact_sync.py`` sabotage-tests it.

**Published path.** The four kinds now publish under
``store/profile_files/<profile>/<profile-relative destination>`` (see
:data:`PROFILE_FILES_ROOT`), NOT under ``profiles/<p>/personas/<persona>/…``.
Two reasons, both load-bearing:

1. The published tail IS the destination, so a prompt round-trips to exactly the
   path the persona definition names — retiring the orphan class in (a).
2. An older hermes maps ``profiles/<p>/personas/<persona>/memories/MEMORY.md``
   onto ``<profile_home>/memories/MEMORY.md`` and overwrites it wholesale.
   ``store/profile_files/…`` is an unknown path to every older client
   (``_destination_for_sync_path`` → ``None`` → the artifact is skipped), so an
   old member degrades to "no profile files" instead of losing their memory.
   This is exactly the trade ``c905569c1`` made for ``store/personas.yaml``, and
   moving the path is the ONLY lever a publisher has to stop destroying an old
   member's ``MEMORY.md``. The legacy paths are deliberately NOT published in
   parallel: a dual publish would keep destroying old members AND give new
   members two sources for one destination.

Only ``store/profile_files/`` is read on pull. A realm still carrying the old
``profiles/<p>/personas/<persona>/…`` layout has those files ignored (no legacy
reader, owner ruling); its publisher republishes in the current layout.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any

from agent_runtime.realm_families.kept_here import is_the_realms_profile, profile_here, shared_agent_uses
from agent_runtime.realm_kit import profile_artifact_baseline_path
from agent_runtime.agents import shipped_profile_tokens
from agent_runtime.realm_git import team_marks
from agent_runtime.realm_kit import PROFILE_FILES_ROOT, classify_destination, content_hash, entity_key, split_entity_key
from agent_runtime.store import read_sync_baseline, write_sync_baseline
from agent_runtime.vocabulary import REASON_CONVERGED, PullAction, classify_three_way_pull
from agent_runtime.vocabulary import Refusal, SyncTake

__layer__ = "stores"


# --- baseline sidecar (never synced, never published) ------------------------


def _baseline_path(realm_id: str) -> Path:

    return profile_artifact_baseline_path(realm_id)


def update_profile_artifact_baseline_after_publish(realm_id: str, published: dict[str, str]) -> None:
    """Record the published content hashes as the new baseline so the next pull
    sees local == baseline (no spurious conflict on my own publish)."""

    baseline = read_sync_baseline(_baseline_path(realm_id))
    baseline.update(published)
    write_sync_baseline(_baseline_path(realm_id), baseline)


# --- remote read -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RemoteProfileFile:
    key: str
    profile: str
    destination: str
    kind: str
    data: bytes

    @property
    def content_hash(self) -> str:
        return content_hash(self.data)


def _profile_file_content_refusal(
    kind: str, dest: str, data: bytes, vouched: Collection[str],
) -> tuple[str, str] | None:
    """Admit shared profile content, including immutable agent portrait bytes."""
    import base64

    from agent_runtime.chat_media import handle_for_bytes
    from agent_runtime.agents import ProfileAvatarRefused, portrait_png
    from agent_runtime.realm_kit import content_refusal

    found = None if content_hash(data) in vouched else content_refusal(data)
    if found is not None or kind != "profile_portrait":
        return found
    try:
        portrait_png(base64.b64encode(data).decode("ascii"))
        if handle_for_bytes(data) == f"sha256:{Path(dest).stem}":
            return None
    except (ProfileAvatarRefused, ValueError):
        pass
    return "invalid_portrait", "Portrait bytes must match their bounded PNG content identity."


def _admit_remote_file(profile: str, dest: str, source_path: Path, vouched: Collection[str]):
    """One published file through the guarded door: a :class:`RemoteProfileFile`, or the ``Refusal`` that stops it."""

    from agent_runtime.realm_kit import Refusal, path_refusal

    key = entity_key(profile, dest)
    kind = classify_destination(dest)
    if kind is None:
        return Refusal(key, "destination_not_allowed", f"destination is not on the profile-file allowlist: {dest}")
    found = path_refusal(f"{profile}/{dest}")
    if found is not None:
        return Refusal(key, *found)
    try:
        data = source_path.read_bytes()
    except OSError as exc:
        return Refusal(key, "unreadable_artifact", f"could not read published file: {exc}")
    found = _profile_file_content_refusal(kind, dest, data, vouched)
    if found is not None:
        return Refusal(key, *found)
    return RemoteProfileFile(key=key, profile=profile, destination=dest, kind=kind, data=data)


def read_remote_profile_files(
    subtree: Path,
) -> tuple[dict[str, RemoteProfileFile], list[dict[str, str]], str | None, list[str]]:
    """Profile files carried by a pulled realm subtree, from
    ``store/profile_files/<profile>/<destination>``.

    The published tail IS the destination and is re-validated against
    :func:`classify_destination` on ingest — a publisher is never trusted to have
    filtered correctly. Two files whose tails name one destination key (a
    backslash in a file name) with different content are both refused
    (``destination_collision``), never a last-writer-wins.

    Returns ``(entries, refusals, source, profile_tokens)``. ``source`` is
    ``None`` when the subtree carries no profile files at all — absence is "not
    published", never "removed".
    """

    from agent_runtime.realm_kit import Refusal

    root = Path(subtree).joinpath(*PROFILE_FILES_ROOT.split("/"))
    profile_dirs = sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    entries: dict[str, RemoteProfileFile] = {}
    refusals: list[Refusal] = []
    collisions: set[str] = set()
    vouched = team_marks(Path(subtree))
    for profile_dir in profile_dirs:
        for source in sorted(p for p in profile_dir.rglob("*") if p.is_file()):
            admitted = _admit_remote_file(profile_dir.name, source.relative_to(profile_dir).as_posix(), source, vouched)
            if isinstance(admitted, Refusal):
                refusals.append(admitted)
            elif admitted.key not in entries:
                entries[admitted.key] = admitted
            elif entries[admitted.key].content_hash != admitted.content_hash:
                collisions.add(admitted.key)
    for key in sorted(collisions):
        entries.pop(key)
        refusals.append(
            Refusal(key, "destination_collision", "two published files claim one destination with different content")
        )
    source = "profile_files" if profile_dirs else None
    return entries, [row.as_dict() for row in refusals], source, sorted({p.name for p in profile_dirs})


# --- pull --------------------------------------------------------------------


@dataclass(slots=True)
class ProfileArtifactPullSummary:
    """Typed accounting for the profile-file pull merge.

    Nothing is silently dropped, overwritten, or held:

    - ``adopted`` — the member had no copy, or a copy byte-identical to the
      recorded baseline (nothing of theirs is lost); written.
    - ``converged`` — local already equals remote (no write).
    - ``kept_local`` — the member edited it and the realm did not; stays local.
    - ``held`` — BOTH sides changed (or edit-vs-remove): the member's file is
      left UNTOUCHED and surfaced for an explicit resolve
      (``hermes harness realm sync resolve``). This is the row that keeps a
      member's ``MEMORY.md`` alive.
    - ``retained`` — the realm stopped publishing it. A member's memory / context
      / prompt file is NEVER deleted by a sync; it is kept and reported.
    - ``refused`` — the guarded door would not admit it (destination off the
      allowlist, unsafe path, secret-shaped content, destination collision).
      Per-entity isolation: one bad file can never abort a pull.
    """

    adopted: list[str] = field(default_factory=list)
    converged: list[str] = field(default_factory=list)
    kept_local: list[str] = field(default_factory=list)
    held: list[str] = field(default_factory=list)
    retained: list[str] = field(default_factory=list)
    refused: list[dict[str, str]] = field(default_factory=list)
    profiles: list[str] = field(default_factory=list)
    #: The held and the refused ones nobody changed here: a publish sends them as the team has them.
    waiting: list[str] = field(default_factory=list)
    kinds: dict[str, int] = field(default_factory=dict)
    source: str | None = None
    #: Files the realm carried into a shipped agent's profile home, not written
    #: (``bundled_agents.realm``): the build and this install own those homes.
    shipped: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.adopted)

    def as_dict(self) -> dict[str, Any]:
        return {
            "adopted": sorted(set(self.adopted)),
            "converged": sorted(set(self.converged)),
            "kept_local": sorted(set(self.kept_local)),
            "held": sorted(set(self.held)),
            "retained": sorted(set(self.retained)),
            "refused": list(self.refused),
            "profiles": sorted(set(self.profiles)),
            "kinds": dict(sorted(self.kinds.items())),
            "source": self.source,
            "shipped": sorted(set(self.shipped)),
        }


def _may_write(local_hash: str | None, baseline_hash: str | None) -> bool:
    """THE invariant every profile-file write passes through.

    A destination may be written only when the member has nothing there
    (``local_hash is None``) or their copy is byte-identical to what the last
    sync recorded (``local_hash == baseline_hash``) — i.e. the member has not
    accumulated anything since. Any other state is member-authored content and
    is HELD.

    ``classify_three_way_pull`` already implies this, but the invariant is
    asserted here, at the single write site, so it is local, unit-testable, and
    provably the guard: restore the wholesale write and
    ``test_profile_artifact_sync.py::test_diverged_member_memory_is_never_overwritten``
    goes red.
    """

    return local_hash is None or local_hash == baseline_hash


def _profile_home(realm_id: str, token: str) -> Path | None:
    """Where the profile the realm calls ``token`` lies here."""

    from agent_runtime.agent_readiness import profile_home_for_token

    return profile_home_for_token(profile_here(realm_id, token))


def _only_into_the_realms_own(step: _FileStep, realm_id: str, profile: str) -> _FileStep:
    """A write into a profile the realm did not make here waits for the person, or is refused when no agent shared with
    the realm runs in it."""

    # MUTATION: answer ``step`` and test_the_persons_own_profile_is_never_written reddens.
    if step.data is None or is_the_realms_profile(realm_id, profile):
        return step
    if shared_agent_uses(realm_id, profile):
        return _FileStep(step.key, _Outcome.HOLD, waits=True)
    return replace(_refuse(step.key, "profile_not_shared", "the profile is this computer's own and no shared agent uses it"),
                   waits=True)


def _local_hash(path: Path) -> str | None:
    try:
        return content_hash(path.read_bytes())
    except OSError:
        return None


class _Outcome(Enum):
    """What one pulled (or baselined) destination comes to; each names the summary row it lands in."""

    ADOPT = "adopted"
    CONVERGE = "converged"
    KEEP_LOCAL = "kept_local"
    HOLD = "held"
    RETAIN = "retained"
    REFUSE = "refused"
    SHIPPED = "shipped"
    FORGET = "forget"  # a stale baseline entry retired; no summary row


@dataclass(frozen=True, slots=True)
class _FileStep:
    """One destination's settled outcome: the summary row, the baseline change and the write, applied by one loop."""

    key: str
    outcome: _Outcome
    #: The new baseline hash; ``None`` leaves the entry as it is. ``forget`` drops it.
    record: str | None = None
    forget: bool = False
    refusal: dict[str, str] | None = None
    destination: Path | None = None
    data: bytes | None = None
    #: Held though nobody changed the file here: the profile is the person's own.
    waits: bool = False


def _refuse(key: str, code: str, message: str) -> _FileStep:
    return _FileStep(key, _Outcome.REFUSE, refusal={"key": key, "code": code, "message": message})


def _on_noop(key: str, entry: RemoteProfileFile | None, may_write: bool, destination: Path, reason: str) -> _FileStep:
    if entry is not None:
        return _FileStep(key, _Outcome.CONVERGE)
    return _FileStep(key, _Outcome.FORGET, forget=True)  # absent_both — retire the stale entry


def _on_keep_local(key: str, entry: RemoteProfileFile | None, may_write: bool, destination: Path, reason: str) -> _FileStep:
    return _FileStep(key, _Outcome.KEEP_LOCAL)


def _on_archive_local(key: str, entry: RemoteProfileFile | None, may_write: bool, destination: Path, reason: str) -> _FileStep:
    # The realm stopped publishing it. A member's memory / context / prompt file is never removed by a sync.
    return _FileStep(key, _Outcome.RETAIN, forget=True)


def _on_conflict(key: str, entry: RemoteProfileFile | None, may_write: bool, destination: Path, reason: str) -> _FileStep:
    return _FileStep(key, _Outcome.HOLD)


def _on_write_remote(key: str, entry: RemoteProfileFile | None, may_write: bool, destination: Path, reason: str) -> _FileStep | None:
    if entry is None:
        return None
    if reason == REASON_CONVERGED:
        return _FileStep(key, _Outcome.CONVERGE, record=entry.content_hash)
    if not may_write:
        # Unreachable through the classifier; asserted anyway. A member's divergent content is HELD, never
        # overwritten — including if a future refactor loosens the decision table.
        return _FileStep(key, _Outcome.HOLD)
    return _FileStep(key, _Outcome.ADOPT, record=entry.content_hash, destination=destination, data=entry.data)


_ON_DECISION: dict[PullAction, Callable[[str, RemoteProfileFile | None, bool, Path, str], _FileStep | None]] = {
    PullAction.NOOP: _on_noop,
    PullAction.KEEP_LOCAL: _on_keep_local,
    PullAction.ARCHIVE_LOCAL: _on_archive_local,
    PullAction.CONFLICT: _on_conflict,
    PullAction.WRITE_REMOTE: _on_write_remote,
}


def _settle_file(
    realm_id: str, key: str, remote: dict[str, RemoteProfileFile], baseline: dict[str, str], shipped_profiles: frozenset[str] | set[str]
) -> _FileStep | None:
    """The outcome for one destination key (remote, baseline or both); ``None`` changes nothing."""

    split = split_entity_key(key)
    if split is None:
        return _refuse(key, "invalid_entity_key", "baseline entry is not a profile:destination key")
    profile_token, dest_rel = split
    entry = remote.get(key)
    if profile_token in shipped_profiles:
        # A shipped agent's SOUL and memory are this install's own; an older publisher's copy is never written over them.
        return _FileStep(key, _Outcome.SHIPPED if entry is not None else _Outcome.FORGET, forget=True)
    home = _profile_home(realm_id, profile_token)
    if home is None:
        return _refuse(key, "unsafe_profile_token", f"profile token is not a safe home: {profile_token}")
    if entry is None and classify_destination(dest_rel) is None:
        return _FileStep(key, _Outcome.FORGET, forget=True)  # a stale entry for a destination off the allowlist
    destination = home.joinpath(*dest_rel.split("/"))
    local_hash = _local_hash(destination)
    decision = classify_three_way_pull(local_hash, entry.content_hash if entry else None, baseline.get(key))
    handler = _ON_DECISION.get(decision.action)
    if handler is None:
        raise ValueError(f"profile-file pull has no handler for {decision.action!r}")
    step = handler(key, entry, _may_write(local_hash, baseline.get(key)), destination, decision.reason)
    return None if step is None else _only_into_the_realms_own(step, realm_id, profile_here(realm_id, profile_token))


def _apply_file_step(step: _FileStep, summary: ProfileArtifactPullSummary, baseline: dict[str, str], *, dry_run: bool) -> None:
    if step.outcome is _Outcome.REFUSE:
        summary.refused.append(step.refusal or {})
    elif step.outcome is not _Outcome.FORGET:
        getattr(summary, step.outcome.value).append(step.key)
    if step.waits:
        summary.waiting.append(step.key)
    if step.forget:
        baseline.pop(step.key, None)
    if step.record is not None:
        baseline[step.key] = step.record
    if step.destination is not None and step.data is not None and not dry_run:
        step.destination.parent.mkdir(parents=True, exist_ok=True)
        step.destination.write_bytes(step.data)


def apply_profile_artifact_pull(
    realm_id: str,
    subtree: Path,
    *,
    dry_run: bool = False,
) -> ProfileArtifactPullSummary:
    """Merge pulled profile files into their profile homes, per destination.

    Owns the whole lane: ``_destination_for_sync_path`` returns ``None`` for
    ``store/profile_files/*``, so the generic overwrite loop never touches these
    files — the same exclusion precedent as ``store/boards/*``,
    ``store/office/*``, ``skills/*`` and ``store/personas.yaml``.

    ``dry_run`` classifies without writing anything — not the destinations and
    not the baseline. ``realm_sync_status`` uses it to surface held rows.
    """

    summary = ProfileArtifactPullSummary()
    remote, refusals, source, profiles = read_remote_profile_files(Path(subtree))
    summary.refused.extend(refusals)
    summary.source = source
    summary.profiles = profiles
    if source is None:
        # No profile files at all. Do NOT touch the baseline: absence here is
        # "this realm publishes none", never "the realm removed mine".
        return summary
    shipped_profiles = shipped_profile_tokens()
    for entry in remote.values():
        summary.kinds[entry.kind] = summary.kinds.get(entry.kind, 0) + 1

    baseline = read_sync_baseline(_baseline_path(realm_id))
    for key in sorted(set(remote) | set(baseline)):
        step = _settle_file(realm_id, key, remote, baseline, shipped_profiles)
        if step is not None:
            _apply_file_step(step, summary, baseline, dry_run=dry_run)
    if not dry_run:
        write_sync_baseline(_baseline_path(realm_id), baseline)
    return summary


# --- operator resolution -----------------------------------------------------


class ProfileArtifactResolveError(Refusal, RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def resolve_profile_artifact(
    realm_id: str,
    subtree: Path,
    key: str,
    *,
    take: str,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Resolve ONE held profile-file entity.

    Both takes record the realm's current hash as the new baseline — that is what
    "I have seen the realm's version" means, and it is what stops the hold from
    re-reporting forever:

    - ``--take remote`` writes the realm's file, so the next pull is a NOOP.
    - ``--take local`` writes nothing, so the next pull classifies the member's
      copy as ``kept_local`` (local changed vs an unchanged remote) instead of a
      conflict. The member's content is never touched.

    ``dry_run`` writes NOTHING — not the destination, not the baseline. The verb
    is registered with ``_add_stage42_global_args(mutation=True)`` and reads
    ``args.dry_run`` at this chokepoint; ``test_profile_artifact_sync.py`` pins
    that the store is byte-identical after a dry run.
    """

    try:
        take = SyncTake(take)
    except ValueError:
        raise ProfileArtifactResolveError("invalid_request", "take must be 'local' or 'remote'") from None
    split = split_entity_key(key)
    if split is None:
        raise ProfileArtifactResolveError("invalid_request", f"not a profile-file entity key: {key}")
    profile_token, dest_rel = split
    home = _profile_home(realm_id, profile_token)
    if home is None:
        raise ProfileArtifactResolveError("invalid_request", f"profile token is not a safe home: {profile_token}")
    remote, _refusals, source, _profiles = read_remote_profile_files(Path(subtree))
    entry = remote.get(key)
    if entry is None:
        raise ProfileArtifactResolveError(
            "not_found",
            f"the realm does not publish {key} (source={source}); nothing to resolve against",
        )
    destination = home.joinpath(*dest_rel.split("/"))
    remote_hash = entry.content_hash
    baseline = read_sync_baseline(_baseline_path(realm_id))
    step = _settle_file(realm_id, key, remote, baseline, shipped_profile_tokens())
    if step is None or step.outcome is not _Outcome.HOLD:
        raise ProfileArtifactResolveError("row_changed", "The file is no longer held.")
    if not dry_run:
        if take is SyncTake.REMOTE:
            destination.parent.mkdir(parents=True, exist_ok=True)
            from utils import atomic_write_bytes
            atomic_write_bytes(destination, entry.data)
        baseline = read_sync_baseline(_baseline_path(realm_id))
        baseline[key] = remote_hash
        write_sync_baseline(_baseline_path(realm_id), baseline)
    return {
        "key": key,
        "kind": entry.kind,
        "profile": profile_token,
        "destination": dest_rel,
        "take": take.value,
        "changed": take is SyncTake.REMOTE,
        "remote_hash": remote_hash,
    }
