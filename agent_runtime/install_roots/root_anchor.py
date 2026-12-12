"""Publish the machine root anchor: the fact "this machine's runtime root is X".

The defect class this retires (2026-08-12, the ambient chat-history incident)
------------------------------------------------------------------------------

``harness persona chat history --json`` returned ``ok: true, count: 0`` under
ambient environment but ``count: 4`` with ``HERMES_HOME`` pinned, for a session
whose rows were on disk. An ambient process resolves the Windows platform
default (``%LOCALAPPDATA%\\hermes``) — a real, populated SHADOW runtime — and
never reaches ``chat_head_home.json``, because that pointer lives at
``<store_root>/chat_head_home.json`` and ``store_root`` is derived from the
very ambient home the pointer exists to correct. The machine-level fact "this
operator's runtime root is elsewhere" was recorded nowhere the platform
default could see.

The fix mirrors :func:`agent_runtime.chats.sessions.chat_session_scope.publish_chat_head_home`
one level down: ``resolve_runtime``'s ladder already has a config rung —
``agent_runtime.store_root`` in ``<home>/config.yaml``, above the
platform-default rung — that nothing ever wrote. At ``harness serve`` boot
(the one process that provably knows the real root, because the Launcher told
it), this module writes that key into the PLATFORM DEFAULT home's
``config.yaml``, if and only if it is absent. After that, an ambient process
resolves the real store root via the config rung, finds the chat-head pointer,
and chat reads resolve the operator head.

The second declaration: ``agent_runtime.head_home`` (2026-08-13)
----------------------------------------------------------------

The same treatment, one level up, for the OTHER machine fact this runtime knew
and recorded nowhere durable: which home holds the operator-visible chat
``state.db``. Until now the only authority that named it was the Launcher's
spawn environment (``HERMES_HEAD_HOME``, hardcoded in
``mission_control_settings.dart``) — an operator/machine fact living as a
string in a Dart client, learned only by launcher-spawned processes. Everything
else degraded down the ladder.

So when ``harness serve`` boots with an EXPLICIT head (env or relay — the
``explicitly_named`` posture of :mod:`agent_runtime.chats.sessions.chat_session_scope`), it
declares that head in the same platform-default ``config.yaml`` under the same
write-only-while-absent contract. The chat-scope ladder grows a
``CONFIG_DECLARED`` rung that reads it, below the shared-root pointer and above
the ambient guess. The runtime then declares its own head, and the client's env
pin demotes to an override plus a consistency check.

Publish contract (mirrors the pointer's, and holds for BOTH keys):

* **Only the absent key is ever written.** An operator's existing
  ``agent_runtime.store_root`` / ``agent_runtime.head_home`` — same or
  different — is never overwritten.
* **Best effort, but ACCOUNTED.** Publishing must never fail the process that
  knows the answer, so every exit is a typed :class:`RootAnchorOutcome` rather
  than an exception — a silent skip here would be the same false-all-clear
  class the anchor exists to retire.
* **Never a probe/test root.** Probe isolation, probe-prefixed roots, and
  roots that carry none of the store marker dirs are refused: anchoring the
  machine to a temp dir would be strictly worse than the shadow default.
* **Preserve the operator's file.** The write is text-level (create, append,
  or insert one line) and is verified by re-parsing: the new document must
  equal the old one plus exactly the anchor key, or nothing is written.
* **ONE read-modify-write for both keys, and the result is re-read from
  DISK.** Two serves booting against one machine is a real concurrency (it is
  the discovery slice's whole premise). The atomic rename makes each write
  all-or-nothing but does nothing about a LOST UPDATE: two sequential merges,
  each re-reading the file, could land runtime A's ``store_root`` beside
  runtime B's ``head_home`` with both processes reporting ``published``. So
  the two keys merge in a SINGLE pass, and after the rename the file is
  re-read: a value that is not ours on disk is reported as
  :attr:`RootAnchorOutcome.LOST_RACE`, never as a publish. The re-parse
  verification above checks the text we COMPOSED; only the post-write read
  checks what an ambient process will actually resolve.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from agent_runtime.install_roots.runtime_resolution import (
    PROBE_ROOT_PREFIX,
    STORE_MARKER_DIRS,
    RuntimeResolution,
    probe_isolation_required,
    resolve_runtime,
)
from .anchor_config import merge_keys, same_path
from .namespace import namespace_named
from agent_runtime.vocabulary import (  # the root is read through the module, so the test seal can point it at the sandbox
    host_tools,
)

__layer__ = "stores"

__all__ = [
    "HeadAnchorReport",
    "RootAnchorOutcome",
    "RootAnchorReport",
    "publish_store_root_anchor",
]


class RootAnchorOutcome(str, Enum):
    """Every way a publish attempt can end. Nothing here raises.

    Shared by both declarations (``store_root`` and ``head_home``); the members
    that can only arise for one of them say so.
    """

    #: The key was absent and is now recorded in the platform default config.
    PUBLISHED = "published"
    #: The key already names this root — nothing to do.
    ALREADY_RECORDED = "already_recorded"
    #: The key already names a DIFFERENT root. The operator's value wins,
    #: always; the divergence is reported, never repaired.
    OPERATOR_VALUE_KEPT = "operator_value_kept"
    #: The resolved root IS what an ambient process would resolve anyway —
    #: there is no machine fact to record.
    AMBIENT_ROOT = "ambient_root"
    #: The resolved root carries none of the store marker dirs. A root the
    #: harness never wrote to must not be anchored machine-wide.
    ROOT_NOT_STORELIKE = "root_not_storelike"
    #: Probe isolation is demanded, or the root is a probe temp dir.
    PROBE_ISOLATED = "probe_isolated"
    #: The process runs in a namespace (``HERMES_NAMESPACE``): its root is that
    #: namespace's fact, never the machine's — refused like a probe root.
    NAMESPACED = "namespaced"
    #: The existing config could not be extended without risking the rest of
    #: its content (re-parse verification failed, ambiguous structure, ...).
    DECLINED_UNSAFE_MERGE = "declined_unsafe_merge"
    #: IO/parse failure reading or writing the config. Accounted, not raised.
    UNWRITABLE = "unwritable"
    #: The write went through, but the post-write re-read does NOT find our
    #: value: a concurrent publisher's whole-file rename landed after ours, or
    #: the file could not be read back to confirm at all (``detail`` says
    #: which — the winning value, or ``post_write_unverifiable``). Reported
    #: rather than retried: another runtime's declaration is not ours to
    #: overwrite, and a publish nobody verified must not read as ``published``.
    LOST_RACE = "lost_race"
    #: HEAD ONLY. This process named no head of its own (no ``HERMES_HEAD_HOME``,
    #: no relay context), so it has nothing to declare — a process that resolved
    #: its head from the pointer or the ambient guess must never launder that
    #: guess into a machine-wide declaration. ``detail`` carries the rung it
    #: actually resolved, so the skip is legible rather than silent.
    NO_EXPLICIT_HEAD = "no_explicit_head"
    #: HEAD ONLY. The explicitly named head home is not a directory. Declaring
    #: it machine-wide would point every ambient process at nothing.
    HEAD_HOME_MISSING = "head_home_missing"
    #: HEAD ONLY. The head IS the platform default home — what an ambient
    #: process resolves anyway. Recording it would add a rung that says nothing.
    AMBIENT_HEAD = "ambient_head"


@dataclass(frozen=True, slots=True)
class HeadAnchorReport:
    """What the ``agent_runtime.head_home`` declaration did.

    Its own report rather than extra fields on :class:`RootAnchorReport`,
    because the two declarations succeed and fail independently: a machine can
    legitimately anchor its store root while having no head to declare (a
    serve started with no explicit head), and an operator reading the boot
    frame must be able to tell which of the two happened.
    """

    outcome: RootAnchorOutcome
    #: The head home THIS PROCESS is running with — for a launcher-spawned
    #: serve that is exactly the client's ``HERMES_HEAD_HOME`` pin, echoed
    #: back. It is therefore useless as a consistency check against that pin
    #: (the comparison is true by construction); see
    #: :attr:`recorded_head_home`, which is the machine's actual answer.
    head_home: str
    config_path: str
    detail: str = ""
    #: The head home the machine-wide config CARRIES after this attempt: our
    #: value when the declaration landed (``published`` / ``already_recorded``),
    #: the operator's divergent value when it did not (``operator_value_kept``),
    #: the winner's value on ``lost_race``. ``None`` whenever nothing landed and
    #: nothing was read — a refusal (probe isolation, missing head), an unsafe
    #: merge, or an IO failure.
    #:
    #: This field exists because the consistency check the Launcher runs against
    #: this block was VACUOUS without it: the client pins ``HERMES_HEAD_HOME``,
    #: the serve child resolves its head from that same pin, and so
    #: ``head_home`` above always equalled the pin no matter what the machine
    #: config actually said. A config declaring a SHADOW head therefore read as
    #: CONFIRMED (reproduced 2026-08-13). The recorded value is the only one
    #: that answers "what will a process the Launcher did not spawn resolve".
    recorded_head_home: str | None = None

    @property
    def declared(self) -> bool:
        return self.outcome is RootAnchorOutcome.PUBLISHED

    def payload(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome.value,
            "head_home": self.head_home,
            "config_path": self.config_path,
            "detail": self.detail,
            "recorded_head_home": self.recorded_head_home,
        }


@dataclass(frozen=True, slots=True)
class RootAnchorReport:
    """What a publish attempt did, machine-readable for the serve boot frame.

    ``head`` is the head-home declaration's own outcome, attached by
    :func:`publish_store_root_anchor` and absent (``None``) on a report built
    by hand. The serve frame therefore stays byte-compatible for any consumer
    that predates the head declaration: the block simply appears.
    """

    outcome: RootAnchorOutcome
    store_root: str
    config_path: str
    detail: str = ""
    head: HeadAnchorReport | None = None

    @property
    def published(self) -> bool:
        return self.outcome is RootAnchorOutcome.PUBLISHED

    def payload(self) -> dict[str, Any]:
        block: dict[str, Any] = {
            "outcome": self.outcome.value,
            "store_root": self.store_root,
            "config_path": self.config_path,
            "detail": self.detail,
        }
        if self.head is not None:
            block["head"] = self.head.payload()
        return block


def publish_store_root_anchor(
    env: Mapping[str, str] | None = None,
    *,
    resolution: RuntimeResolution | None = None,
    chat_scope: Any = None,
) -> RootAnchorReport:
    """Record this machine's runtime root AND head home for ambient processes.

    Called once from the ``harness serve`` boot (injected — see
    ``serve_loop``'s ``root_anchor`` parameter), with the same "off unless the
    real entry point turns it on" contract as ``snapshot_prewarm``, so no unit
    test of the loop can touch the machine-global platform-default config.

    Two independent declarations, each fully accounted in the returned report:
    ``agent_runtime.store_root`` (the outer report) and
    ``agent_runtime.head_home`` (``report.head``). ``chat_scope`` is the
    injection seam for the head lane — the same role ``resolution`` plays for
    the root lane — defaulting to the ONE chat-scope authority.

    The two lanes DECIDE independently (:func:`_store_plan`, :func:`_head_plan`
    — each refuses for its own reasons) and then WRITE together: whatever both
    still want recorded goes into one :func:`.anchor_config.merge_keys` read-modify-write, so
    a concurrent publisher cannot interleave between them.
    """

    source = os.environ if env is None else env
    item = resolution if resolution is not None else resolve_runtime(env)
    root = item.store_root
    config_path = host_tools.platform_default_root(source) / "config.yaml"

    store_plan = _guarded_plan(_store_plan, source, root, config_path)
    # The head declaration is deliberately NOT conditional on the root one:
    # they answer different questions and fail for different reasons, and a
    # skipped-because-of-the-other-lane declaration would be exactly the
    # unaccounted silence this module exists to retire.
    head_plan = _guarded_plan(_head_plan, source, root, config_path, chat_scope)

    pending: dict[str, str] = {}
    if store_plan.value is not None:
        pending[STORE_ROOT_KEY] = store_plan.value
    if head_plan.value is not None:
        pending[HEAD_HOME_KEY] = head_plan.value
    merges: dict[str, tuple[RootAnchorOutcome, str, str | None]] = {}
    if pending:
        try:
            merges = {
                key: (RootAnchorOutcome(merge.outcome.value), merge.detail, merge.recorded)
                for key, merge in merge_keys(config_path, pending).items()
            }
        except Exception as exc:  # accounted, never raised — best effort
            merges = {key: (RootAnchorOutcome.UNWRITABLE, type(exc).__name__, None) for key in pending}

    store_outcome, store_detail, _ = merges.get(STORE_ROOT_KEY, (store_plan.outcome, store_plan.detail, None))
    head_outcome, head_detail, head_recorded = merges.get(HEAD_HOME_KEY, (head_plan.outcome, head_plan.detail, None))
    return RootAnchorReport(
        outcome=store_outcome,
        store_root=str(root),
        config_path=str(config_path),
        detail=store_detail,
        head=HeadAnchorReport(
            outcome=head_outcome,
            head_home=head_plan.head,
            config_path=str(config_path),
            detail=head_detail,
            recorded_head_home=head_recorded,
        ),
    )


#: The two keys of the ``agent_runtime:`` block this module owns.
#: ``chat_session_scope.DECLARED_HEAD_HOME_KEY`` is the READER's name for the
#: second one; they are deliberately spelled in both places' own vocabulary
#: rather than imported across the seam, and pinned equal by a test.
STORE_ROOT_KEY = "store_root"
HEAD_HOME_KEY = "head_home"


@dataclass(frozen=True, slots=True)
class _LanePlan:
    """One lane's pre-merge decision: a refusal, or a value to record.

    Split out of the publish functions so both lanes can decide BEFORE either
    one writes — that is what lets the two keys share a single read-modify-write
    pass (see :func:`.anchor_config.merge_keys`).
    """

    #: The typed refusal, when this lane will not write. Meaningless (and
    #: overwritten by the merge result) when ``value`` is set.
    outcome: RootAnchorOutcome = RootAnchorOutcome.UNWRITABLE
    detail: str = ""
    #: The value this lane wants recorded, or ``None`` when it refused.
    value: str | None = None
    #: The head this lane is reporting on, verbatim (head lane only).
    head: str = ""


def _guarded_plan(builder, *args) -> _LanePlan:
    """Run a lane's planner; a raising planner becomes a typed refusal.

    Both lanes' "never raises" contract funnels through here rather than being
    hand-written twice.
    """

    try:
        return builder(*args)
    except Exception as exc:  # accounted, never raised — best effort by contract
        return _LanePlan(RootAnchorOutcome.UNWRITABLE, type(exc).__name__)


def _store_plan(
    source: Mapping[str, str],
    root: Path,
    config_path: Path,
) -> _LanePlan:
    if probe_isolation_required(source) or root.name.startswith(PROBE_ROOT_PREFIX):
        return _LanePlan(RootAnchorOutcome.PROBE_ISOLATED)
    if namespace_named(source):
        return _LanePlan(RootAnchorOutcome.NAMESPACED)

    ambient_default = config_path.parent / "agent-runtime"
    if same_path(root, ambient_default):
        # An ambient process already resolves this root by default; recording
        # the default as config would add a rung that says nothing.
        return _LanePlan(RootAnchorOutcome.AMBIENT_ROOT)

    if not any((root / marker).is_dir() for marker in STORE_MARKER_DIRS):
        return _LanePlan(RootAnchorOutcome.ROOT_NOT_STORELIKE)

    return _LanePlan(value=str(root))


def _head_plan(
    source: Mapping[str, str],
    root: Path,
    config_path: Path,
    chat_scope: Any,
) -> _LanePlan:
    """Decide whether this process's EXPLICIT head home may be declared.

    Mirrors :func:`agent_runtime.chats.sessions.chat_session_scope.publish_chat_head_home` one
    level down, exactly as ``_store_plan`` mirrors the pointer for the store
    root: the pointer lives at ``<store_root>/chat_head_home.json`` and can only
    be found by a process that already resolved the right store root, so the
    declaration has to live where a process with NO hermes environment at all
    still looks — the platform-default ``config.yaml``.

    Never raises (see :func:`_guarded_plan`); every exit is typed.
    """

    # The probe guard is the STORE ROOT's, mirrored exactly — this lane used to
    # check only ``probe_isolation_required``, so a serve on an isolated
    # ``agent-runtime-probe-*`` root that carried an explicit HERMES_HEAD_HOME
    # but no HERMES_REQUIRE_ISOLATED_ROOT wrote a QA/worktree head into the
    # OPERATOR's machine config, permanently (write-once). A probe root's head
    # is a probe's fact.
    #
    # Deliberately NOT mirrored: the reader's ``layer == "env"`` skip.
    # ``chat_session_scope.declared_chat_head_home`` steps aside when the READER
    # pinned its own ``HERMES_AGENT_RUNTIME_ROOT``, because a process that chose
    # an alternate root must not inherit a machine-default fact. The WRITER's
    # question is the opposite one — "does this process KNOW the machine's real
    # head?" — and the Launcher pins ``HERMES_AGENT_RUNTIME_ROOT`` on every
    # serve child it spawns (``mission_control_hermes_installer.dart``), so
    # refusing on layer ``env`` here would disable the declaration for the exact
    # process the slice exists to hear from, i.e. ship it dead. The probe guard
    # above is what actually excludes QA and worktree roots.
    if probe_isolation_required(source) or root.name.startswith(PROBE_ROOT_PREFIX):
        return _LanePlan(RootAnchorOutcome.PROBE_ISOLATED)
    if namespace_named(source):
        return _LanePlan(RootAnchorOutcome.NAMESPACED)

    scope = chat_scope if chat_scope is not None else _resolved_chat_scope()
    if scope is None:
        return _LanePlan(RootAnchorOutcome.UNWRITABLE, "chat_scope_unavailable")
    # Only an EXPLICITLY named head may be declared. A head resolved from
    # the pointer, from the config declaration itself, or from the ambient
    # guess is not this process's own fact — declaring it would let a guess
    # (or a stale declaration) re-affirm itself machine-wide forever, the
    # same laundering the INSTANCE_RECORDED rung refuses at bind time.
    if not scope.explicitly_named:
        return _LanePlan(
            RootAnchorOutcome.NO_EXPLICIT_HEAD,
            str(getattr(scope.source, "value", scope.source)),
            head=str(scope.head_home),
        )

    head = Path(scope.head_home)
    if same_path(head, config_path.parent):
        return _LanePlan(RootAnchorOutcome.AMBIENT_HEAD, head=str(head))
    try:
        head_exists = head.is_dir()
    except OSError:  # pragma: no cover - defensive
        head_exists = False
    if not head_exists:
        return _LanePlan(RootAnchorOutcome.HEAD_HOME_MISSING, head=str(head))

    return _LanePlan(value=str(head), head=str(head))


def _resolved_chat_scope() -> Any:
    """The ONE chat-scope authority's PROCESS answer, or ``None``.

    Imported lazily and deliberately not re-derived here: this module must not
    become a second opinion on where the head home is (the whole point of the
    2026-08 root-authority work), and it must not read ``HERMES_HEAD_HOME``
    itself — the env gate allowlists exactly one module for that, and it is the
    authority, not this one.
    """

    try:
        from agent_runtime.chats import resolve_process_chat_scope

        return resolve_process_chat_scope()
    except Exception:  # pragma: no cover - defensive
        return None
