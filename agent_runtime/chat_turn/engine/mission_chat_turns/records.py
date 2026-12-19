"""The durable record shape: what a turn record, and each of its elements, may say.

``_safe_record`` (the read projection), the journal metadata whitelist, the
runner's profile-timing block, the provider-refusal block, and the elements
(segment / tool) with their bounded sub-shapes (todo state, exit code, file
labels). One-directional sanitizers: each drops what it cannot read and
supplies nothing.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

from agent_runtime.chat_turn.engine.mission_chat_phase_vocabulary import TURN_PHASES_KEY, safe_turn_phases
from agent_runtime.providers import ACTIVE_MODEL_ROUTE, MODEL_ROUTE, read_model_route
from agent_runtime.chat_turn.engine.mission_chat_workdir_words import MISSION_CHAT_WORKDIR_UNRESOLVED, TURN_WORKDIR_KEY, WORKDIR_REASONS, WORKDIR_SOURCES
from agent_runtime.chat_turn.engine.run_budget import ACCOUNTING_KEY as RUN_BUDGET_ACCOUNTING_KEY, safe_accounting_block as safe_run_budget_accounting
from agent_runtime.vocabulary import (
    non_negative_int,
    number_or_bounded_text,
    safe_assignment_text,
    safe_assignment_token,
)

from agent_runtime.chat_turn.engine.tool_call_outcome import carried_tool_outcome
from agent_runtime.chat_turn.engine.mission_chat_turns.states import (
    TERMINAL_TURN_STATES, TURN_STATE_COMPLETED, TURN_STATE_NATIVE_COMMITTED, TURN_STATE_PROJECTED, _record_state,
)
from agent_runtime.vocabulary import (
    OPERATOR_COMMAND_MAX,
    OPERATOR_PATCH_ARTIFACT_MAX,
    OPERATOR_TOOL_INPUT_READ_MAX,
    OPERATOR_TOOL_RESULT_READ_MAX,
    has_secret_value,
    mask_local_paths,
    operator_block_head,
    operator_line,
    operator_text,
)
from agent_runtime.running_work import bounded_operator_text
from agent_runtime.chat_turn.record.turn_outcome import FILE_OPS as _TURN_OUTCOME_FILE_OPS, SHA_RE as _TURN_OUTCOME_SHA_RE, TEST_VERDICTS as _TURN_OUTCOME_VERDICTS, TURN_OUTCOME_KEY, TURN_OUTCOME_MAX_COMMITS, TURN_OUTCOME_MAX_FILES, TURN_OUTCOME_MAX_TESTS, TURN_OUTCOME_SCHEMA, TURN_OUTCOME_TEXT_LIMIT
from agent_runtime.chat_turn.record.turn_usage import TURN_USAGE_KEY, safe_turn_usage

__layer__ = "policy"


_MAX_ELEMENTS = 80
_MAX_TEXT = 20000


# ---------------------------------------------------------------------------
# Record / element normalization (unchanged from the monolith design)
# ---------------------------------------------------------------------------


def operator_origin(installation, account, session_id, turn_id, request_id):
    """The stream token is lossy. Only the complete execution address identifies a send."""
    if (not all(isinstance(part, str) and part and part == part.strip()
                for part in (installation, account, session_id, turn_id, request_id))
            or len(account) != 64 or not set(account) <= _HEX
            or request_id != safe_assignment_text(request_id, limit=200)
            or turn_id != safe_assignment_token(request_id)):
        return None
    return {"install_id": installation, "client_scope": account, "channel": "operator",
            "session_id": session_id, "turn_id": turn_id, "turn_request_id": request_id}


def _safe_record(
    record: dict[str, Any],
    *,
    client_message_id: str,
    origin_for=None,
) -> dict[str, Any] | None:
    turn_id = safe_assignment_token(record.get("turn_id")) or safe_assignment_token(client_message_id)
    if not turn_id:
        return None
    started_at = safe_assignment_text(record.get("started_at"), limit=80)
    state = _record_state(record) or TURN_STATE_COMPLETED
    elements = _safe_elements(record.get("elements"))
    safe = {
        "client_message_id": client_message_id,
        "turn_id": turn_id,
        "state": state,
        "updated_at": safe_assignment_text(record.get("updated_at"), limit=80),
        # C8 turn-start anchor (write-ahead stamp). Absent on pre-C8 records —
        # consumers fall back to `updated_at`, never fabricate a start.
        **({"started_at": started_at} if started_at else {}),
        # The settle stamp the journal wrote when the record turned terminal (``journal._stamp_endings``); null
        # while the turn runs. MUTATION: drop the state check and test_turn_record_counts_and_span's reopened
        # record answers a stamp.
        TURN_ENDED_AT_KEY: (safe_assignment_text(record.get(TURN_ENDED_AT_KEY), limit=80) or None)
        if state in TERMINAL_TURN_STATES else None,
        "elements": elements,
        TURN_COUNTS_KEY: _counted(elements),
    }
    safe.update(_safe_journal_metadata(record))
    # The execution audience is private journal evidence. General projections never get it.
    if (origin_for and record.get("native_committed") is True
            and record.get("state") in (TURN_STATE_NATIVE_COMMITTED, TURN_STATE_PROJECTED)
            and safe.get("native_assistant_message_id")
            and safe["native_assistant_message_id"] == record.get("native_assistant_message_id")):
        installation, account, root = origin_for
        if (record.get("execution_install") == installation and record.get("execution_account") == account
                and record.get("root_chat_session_id") == root):
            origin = operator_origin(installation, account, root, record.get("turn_id"), client_message_id)
            if origin:
                safe["origin"] = origin
    return safe


_JOURNAL_TEXT_FIELDS = {
    "root_chat_session_id": 240,
    "active_session_id": 240,
    "persona_instance_id": 200,
    "provider_request_id": 240,
    "provider_request_fingerprint": 128,
    "native_revision": 160,
    "native_assistant_message_id": 240,
    "projection_revision": 160,
    "resolution": 80,
    "resolution_actor": 160,
    "resolution_reason": 320,
    "resolved_at": 80,
    # Wall-budget provenance. ``budget_trigger`` is the typed reason the
    # graceful checkpoint (or the last-resort hard wall) ended the turn;
    # ``budget_summary`` is the one-line window description an operator reads
    # without re-deriving the arithmetic.
    "budget_trigger": 80,
    "budget_summary": 400,
    # D2.04: the client_message_id of the reply-less terminal turn this turn
    # re-runs. Stored once, on the retry; the original record is never written.
    "retry_of": 240,
    # RT-CHAT-TURN-MODEL-AND-REDO: the provider and model THIS turn alone ran on (a redo's), echoed on its reply row.
    "turn_provider": 200,
    "turn_model": 200,
    # RT-CHAT-TURN-INPUT-MODE: ``typed`` / ``voice``, as the operator's send said (absent: typed).
    "input_mode": 16,
    # RT-NAMING-ADDRESS-VALUE: the turn's typed address (``agent_runtime.vocabulary.address``), stamped once at
    # the write-ahead — ``machine:…/namespace:…/persona-instance:…/chat:…/turn:…``.
    "address": 1200,
}

#: RT-TURN-EDITION-STAMP: ``{edition, commit, code_tree}`` of the process that ran the turn
#: (``agent_runtime.install_roots.run_provenance``), stamped once at the write-ahead. Editions are not an address
#: segment (naming map ruling 9), so they ride here, beside it.
TURN_RAN_BY_KEY = "ran_by"
_RAN_BY_EDITIONS = frozenset({"developer", "bundled"})
_HEX = frozenset("0123456789abcdef")


def safe_ran_by(value: Any) -> dict[str, Any] | None:
    """The ``ran_by`` block with only its three shapes kept; ``None`` when it carries none of them."""

    if not isinstance(value, dict):
        return None
    edition = value.get("edition") if value.get("edition") in _RAN_BY_EDITIONS else None
    hexes = {key: text for key, cap in (("commit", 40), ("code_tree", 64))
             if isinstance(text := value.get(key), str) and 0 < len(text) <= cap and set(text) <= _HEX}
    if edition is None and not hexes:
        return None
    return {"edition": edition, "commit": hexes.get("commit"), "code_tree": hexes.get("code_tree")}


#: The write-ahead's attachment paths (``chat_turn_commit/run.py::_write_ahead``): the
#: stored files a turn's user row names, each list bounded at 16 (above every send limit;
#: the send's own limit is enforced at the door, not re-derived here).
#: ``pending_user_images`` was written since RT-OPERATOR-CHAT-SEND-PERSONA and dropped
#: here, at the write, until RT-MISSION-CHAT-MESSAGE-TAKES added this table.
_JOURNAL_PATH_LISTS = {"pending_user_images": 16, "pending_user_files": 16}

#: The client message ids of the operator steers a late steer's own turn (``steer-next-…``) delivers,
#: oldest first, written ahead from its queued send (``chat_turn_commit/leftover_steer.py``). Absent on
#: every other turn (RT-STEER-NEXT-TURN-NAMES-THE-STEER-IT-DELIVERS).
STEER_OF_FIELD = "steer_of"
_JOURNAL_STEER_OF_CAP = 16


def safe_steer_of(value: Any) -> list[str]:
    """``steer_of`` as stored and as served: bounded ids, empties dropped; ``[]`` when there is none."""

    if not isinstance(value, list):
        return []
    return [text for text in (safe_assignment_text(item, limit=240) for item in value[:_JOURNAL_STEER_OF_CAP]) if text]


#: The ONE structured entry on a turn record, carried verbatim from
#: ``run_budget.RunBudgetLedger.accounting()`` — the whole "what bounded this
#: turn?" block (``bounded_by`` / ``trip_reason`` / ``enforcement`` /
#: ``tripped`` / ``budgets``), documented in
#: ``docs/agent-runtime-harness/archive/2026-08-22-pre-consolidation/run-budget-accounting.md`` §3.
#:
#: A pure chat turn produces NO run record (``runs/`` is the goal/task lane), so
#: before this the ledger reached the live envelope and then evaporated: the
#: cockpit had nowhere to read "this reply is short because the wall closed"
#: after the turn settled. The turn journal IS the chat lane's run record, so
#: the block lives here, under the same key and in the same shape every other
#: carrier uses.
#:
#: ABSENT STAYS ABSENT. Older records and turns that declared no budget get no
#: key — never an empty dict, because "nothing bounded this turn" and "nobody
#: accounted this turn" are different facts and a reader must be able to tell
#: them apart.
_JOURNAL_RUN_BUDGET_FIELD = RUN_BUDGET_ACCOUNTING_KEY

#: The runner's own per-run timing dict (``AgentRunResult.profile_timing``),
#: carried onto the turn record beside ``phases``.
#:
#: WHY, given ``phases`` already exists: the phase block is the HANDLER's
#: timeline (anchor → context → agent_ready → first byte), and its
#: ``write_ahead → agent_ready`` span is one number covering everything
#: ``profile_runner`` does inside it — runtime resolution, MCP admission, agent
#: construction. The runner measures those separately and then threw the
#: numbers away once the stream ended, so "which part of the 3 s bootstrap?"
#: was a log-grep. Persisting them makes each prep-cost remedy checkable
#: against a before/after receipt on the record itself.
#:
#: STRICTLY BOUNDED, and enforced here rather than trusted from the caller: the
#: runner's dict is an open namespace that also carries the run-budget block,
#: MCP transport labels and compaction receipts. Only these shapes are admitted
#: — ``*_ms`` durations, the 0/1 flags in ``_PROFILE_TIMING_FLAG_KEYS``
#: (``resident_actor_reused``; ``mcp_admission_reused``, D1.01: every admitted
#: MCP server's resident registry scope was reused), ``resident_rebuild_*`` and
#: the two Stage 6 families below — every value coerced to a non-negative int. No free text can reach the
#: record through this key, by construction rather than by scrubbing.
#:
#: THE HANDLER CONTRIBUTES TOO, so this block is a SUPERSET of the runner's dict
#: rather than a copy of it (chat-turn-prep Stage 4). ``session_db_open_ms`` is
#: measured by ``_cmd_mission_chat_message`` around its own
#: ``_default_persona_session_db()`` call — a cost paid BEFORE the runner exists,
#: inside the ``request_received → context_built`` span, which the runner
#: therefore cannot see — and folded in at the persist site. The LIVE result
#: frame still carries the runner's dict unchanged; this block is the TURN's,
#: which is the one the durable record keeps.
TURN_PROFILE_TIMING_KEY = "profile_timing"

#: Ceilings. A turn is bounded by its wall budget; a "duration" of a day is a
#: corrupt row, not a slow one. Same reasoning as ``mission_chat_phases``.
_PROFILE_TIMING_MAX_MS = 24 * 60 * 60 * 1000
_PROFILE_TIMING_MAX_KEYS = 64
_PROFILE_TIMING_FLAG_KEYS = frozenset({"resident_actor_reused", "resident_registry_absent", "mcp_admission_reused"})
_PROFILE_TIMING_REBUILD_PREFIX = "resident_rebuild_"

#: chat-turn-prep Stage 6's two additional 0/1 shapes.
#:
#: ``*_cached`` — today only ``observability_catalog_cached``: whether the 15 s
#: installed-skill-catalog TTL held for this turn. §0.3 measured two uncontended
#: floors (≈430 ms with the memo warm, ≈840 ms once it had expired) and without
#: this bit a record cannot say which of them a turn paid.
#:
#: ``visibility_bundle_rebuild_*`` — CP-7: which chat-lane bundle key component
#: moved. Exactly the ``resident_rebuild_*`` family's shape and admitted the
#: same way, because it answers the same question one layer up. NAMES only: the
#: value is a ``1`` and the component rides in the KEY, so nothing out of the
#: key material can reach a durable record through it.
_PROFILE_TIMING_CACHED_SUFFIX = "_cached"
_PROFILE_TIMING_BUNDLE_REBUILD_PREFIX = "visibility_bundle_rebuild_"


def safe_turn_profile_timing(value: Any) -> dict[str, Any] | None:
    """Sanitize a runner timing dict for the durable record. ``None`` = no block.

    Same one-directional defense as :func:`safe_turn_phases`: it drops what it
    cannot read and supplies nothing. A key the runner never wrote stays absent
    — notably ``agent_construct_ms``, which is ABSENT on a turn that reused a
    resident actor because no construction happened, and must never be
    backfilled with ``0``.
    """

    if not isinstance(value, dict):
        return None
    block: dict[str, Any] = {}
    for key in sorted(value):
        if len(block) >= _PROFILE_TIMING_MAX_KEYS:
            break
        if not isinstance(key, str):
            continue
        if key.endswith("_ms"):
            ceiling = _PROFILE_TIMING_MAX_MS
        elif (
            key in _PROFILE_TIMING_FLAG_KEYS
            or key.startswith(_PROFILE_TIMING_REBUILD_PREFIX)
            or key.startswith(_PROFILE_TIMING_BUNDLE_REBUILD_PREFIX)
            or key.endswith(_PROFILE_TIMING_CACHED_SUFFIX)
        ):
            ceiling = 1
        else:
            continue
        raw = value[key]
        # bool is an int subclass; the runner writes 1/0 for the flags, and a
        # True that arrived from some other producer is still that fact.
        if isinstance(raw, bool):
            block[key] = int(raw)
            continue
        if not isinstance(raw, (int, float)):
            continue
        coerced = int(raw)
        if coerced < 0 or coerced > ceiling:
            continue
        block[key] = coerced
    return block or None


#: Where the turn ran (``MissionChatWorkdir.receipt()``, RT-FU-A-CHAT-TURNS-RECORD-KEEPS-WHERE-THE-TURN-RAN):
#: ``workdir`` (an absolute local path, or ``None`` when no rung resolved), ``source`` (the rung that
#: chose it), ``grounded`` and the typed ``issues`` it degraded past. The DURABLE record keeps it; no
#: projection a remote device reads carries it (history rows and the terminal frame pick their keys,
#: and neither picks this one): the path names a directory on the agent's computer.
#:
#: Bounded here, not trusted from the caller: ``source`` and each issue's ``source`` / ``reason`` must
#: be a word the resolver speaks (``mission_chat_workdir_words``), the path text is capped, and an
#: issue keeps only its typed fields — its ``summary`` / ``fix_hint`` prose is dropped.
_WORKDIR_PATH_LIMIT = 1024
_WORKDIR_MAX_ISSUES = 8
_WORKDIR_ISSUE_TEXT_FIELDS = {"workdir": _WORKDIR_PATH_LIMIT, "configured_via": 240, "entry_point_lane": 80}


def safe_turn_workdir(value: Any) -> dict[str, Any] | None:
    """The workdir receipt with only its typed shape kept; ``None`` when ``source`` is not a known rung."""

    if not isinstance(value, dict) or value.get("source") not in WORKDIR_SOURCES:
        return None
    path = value.get("workdir")
    block: dict[str, Any] = {
        "workdir": (safe_assignment_text(path, limit=_WORKDIR_PATH_LIMIT) or None) if isinstance(path, str) else None,
        "source": value["source"],
        "issues": [row for row in map(_safe_workdir_issue, _list_head(value.get("issues"), _WORKDIR_MAX_ISSUES))
                   if row is not None],
    }
    if isinstance(value.get("grounded"), bool):
        block["grounded"] = value["grounded"]
    return block


def _list_head(value: Any, cap: int) -> list[Any]:
    return list(value[:cap]) if isinstance(value, list) else []


def _safe_workdir_issue(row: Any) -> dict[str, Any] | None:
    """One ``mission_chat_workdir_unresolved`` row, typed fields only; ``None`` for any other row."""

    if (not isinstance(row, dict) or row.get("code") != MISSION_CHAT_WORKDIR_UNRESOLVED
            or row.get("source") not in WORKDIR_SOURCES or row.get("reason") not in WORKDIR_REASONS):
        return None
    texts = {key: text for key, limit in _WORKDIR_ISSUE_TEXT_FIELDS.items()
             if (text := safe_assignment_text(row.get(key), limit=limit))}
    return {"code": row["code"], "source": row["source"], "reason": row["reason"], **texts}


#: The provider's own verdict on a turn it refused to run
#: (``provider_refusal_verdict.ProviderRefusal.as_dict``), carried onto the record
#: as ONE structured entry — the same treatment the run-budget accounting gets,
#: and for the same reason: flattening it into six text fields would put six
#: more keys in a whitelist that is read as "what a turn record may say".
#:
#: SANITIZED HERE rather than trusted from the caller, because the values
#: originate in a provider's error body — attacker-influenced text on the far
#: side of an HTTP boundary. Only these seven keys are admitted, ``status_code``
#: and ``resets_in_seconds`` are coerced to ints, ``reset_at`` is admitted as a
#: number or a bounded string, and everything else is dropped. Absent stays
#: absent: a field the provider did not speak has no key.
_JOURNAL_PROVIDER_REFUSAL_FIELD = "provider_refusal"
_PROVIDER_REFUSAL_TEXT_FIELDS = {
    "reason": 120,
    "message": 400,
    "provider": 80,
    "model": 120,
    "failure_reason": 80,
}


def safe_provider_refusal(value: Any) -> dict[str, Any] | None:
    """The typed refusal block, or ``None`` when there is nothing readable."""

    if not isinstance(value, dict):
        return None
    try:
        status_code = int(value.get("status_code"))
    except (TypeError, ValueError):
        return None
    # A refusal with no status code is not a refusal — the status IS the
    # provider's verdict, and every consumer branches on it.
    block: dict[str, Any] = {"status_code": status_code}
    for key, limit in _PROVIDER_REFUSAL_TEXT_FIELDS.items():
        text = safe_assignment_text(value.get(key), limit=limit)
        if text:
            block[key] = text
    packages = value.get("missing_packages")
    if isinstance(packages, list):
        safe_packages = [safe_assignment_token(package) for package in packages if isinstance(package, str)]
        safe_packages = list(dict.fromkeys(package for package in safe_packages if package))
        if safe_packages:
            block["missing_packages"] = safe_packages
    hint = safe_assignment_text(value.get("repair_hint"), limit=4000)
    if hint:
        block["repair_hint"] = hint
    reset_at = number_or_bounded_text(value.get("reset_at"), limit=80)
    if reset_at is not None:
        block["reset_at"] = reset_at
    try:
        resets_in = int(value["resets_in_seconds"])
    except (KeyError, TypeError, ValueError):
        resets_in = None
    if resets_in is not None and resets_in > 0:
        block["resets_in_seconds"] = resets_in
    return block


#: ``TURN_OUTCOME_KEY`` (``turn_outcome``): what the turn left behind, folded by
#: ``agent_runtime.chat_turn.record.turn_outcome`` and persisted on the terminal record. No
#: ``TURN_RECORD_SCHEMA_VERSION`` bump: the phases block bumped to v3 because it
#: changed what a v2 reader could assume; an optional block whose absence means
#: "not recorded" changes nothing a reader assumes.
def _turn_outcome_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return bounded_operator_text(value, limit=TURN_OUTCOME_TEXT_LIMIT) or None


def _turn_outcome_test(row: dict[str, Any]) -> dict[str, Any] | None:
    command, exit_code, verdict = _turn_outcome_text(row.get("command")), row.get("exit_code"), row.get("verdict")
    if command is None or verdict not in _TURN_OUTCOME_VERDICTS:
        return None
    if exit_code is not None and not (type(exit_code) is int and -256 <= exit_code <= 256):
        return None
    return {"command": command, "exit_code": exit_code, "verdict": verdict}


def _turn_outcome_commit(row: dict[str, Any]) -> dict[str, Any] | None:
    command, sha, pushed = _turn_outcome_text(row.get("command")), row.get("sha"), row.get("pushed")
    if command is None or not (pushed is True or pushed is None):
        return None
    if sha is not None and not (isinstance(sha, str) and _TURN_OUTCOME_SHA_RE.fullmatch(sha)):
        return None
    return {"command": command, "sha": sha, "pushed": pushed}


def _turn_outcome_file(row: dict[str, Any]) -> dict[str, Any] | None:
    path, op = _turn_outcome_text(row.get("path")), row.get("op")
    if path is None or op not in _TURN_OUTCOME_FILE_OPS:
        return None
    return {"path": path, "op": op}


#: Each list of the block: its row reader and its cap.
_TURN_OUTCOME_LISTS: dict[str, tuple[Callable[[dict[str, Any]], dict[str, Any] | None], int]] = {
    "tests": (_turn_outcome_test, TURN_OUTCOME_MAX_TESTS),
    "commits": (_turn_outcome_commit, TURN_OUTCOME_MAX_COMMITS),
    "files": (_turn_outcome_file, TURN_OUTCOME_MAX_FILES),
}


def safe_turn_outcome(value: Any) -> dict[str, Any] | None:
    """The bounded ``turn_outcome`` block, or ``None`` when nothing is readable.

    Drops what it cannot read (a row with a non-int exit code, an unknown verdict
    or op, a ``pushed`` that is not true/null), re-applies the caps, never defaults.
    """

    if not isinstance(value, dict) or value.get("schema") != TURN_OUTCOME_SCHEMA:
        return None
    block: dict[str, Any] = {"schema": TURN_OUTCOME_SCHEMA}
    truncated = value.get("truncated") is True
    for key, (reader, cap) in _TURN_OUTCOME_LISTS.items():
        raw_rows = value.get(key)
        read = (reader(raw) for raw in (raw_rows if isinstance(raw_rows, list) else ()) if isinstance(raw, dict))
        rows = [row for row in read if row is not None]
        truncated = truncated or len(rows) > cap
        block[key] = rows[:cap]
    if not (block["tests"] or block["commits"] or block["files"] or truncated):
        return None
    block["truncated"] = truncated
    return block


def _safe_journal_metadata(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    result: dict[str, Any] = {}
    from agent_runtime.chats import redacted_chat_text
    # Recorded empty replies stay distinct from replies that were never written.
    for key in ("stored_reply", "pending_user_message"):
        if isinstance(value.get(key), str):
            result[key] = redacted_chat_text(value[key])
    from agent_runtime.chats import safe_auxiliary_result

    auxiliary = safe_auxiliary_result(value.get("auxiliary_result"))
    if auxiliary is not None:
        result["auxiliary_result"] = auxiliary
    for key, limit in _JOURNAL_TEXT_FIELDS.items():
        text = safe_assignment_text(value.get(key), limit=limit)
        if text:
            result[key] = text
    for key, cap in _JOURNAL_PATH_LISTS.items():
        raw = value.get(key)
        kept = [text for text in (safe_assignment_text(item, limit=1024) for item in raw[:cap]) if text] \
            if isinstance(raw, list) else []
        if kept:
            result[key] = kept
    if steer_of := safe_steer_of(value.get(STEER_OF_FIELD)):
        result[STEER_OF_FIELD] = steer_of
    for key in (ACTIVE_MODEL_ROUTE, MODEL_ROUTE):
        if route := read_model_route(value.get(key)):
            result[key] = route
    run_budget = safe_run_budget_accounting(value.get(_JOURNAL_RUN_BUDGET_FIELD))
    if run_budget is not None:
        result[_JOURNAL_RUN_BUDGET_FIELD] = run_budget
    refusal = safe_provider_refusal(value.get(_JOURNAL_PROVIDER_REFUSAL_FIELD))
    if refusal is not None:
        result[_JOURNAL_PROVIDER_REFUSAL_FIELD] = refusal
    # Turn-latency phase spans (schema v3). Same absent-stays-absent rule the
    # run-budget block states above, applied one level deeper: the block itself
    # is absent on a v2 record, and INSIDE the block a phase the turn never
    # reached has no key. ``safe_turn_phases`` drops what it cannot read and
    # supplies nothing, so a reader can never mistake "did not happen" for
    # "happened at millisecond zero".
    phases = safe_turn_phases(value.get(TURN_PHASES_KEY))
    if phases is not None:
        result[TURN_PHASES_KEY] = phases
    # The runner's own breakdown of the bootstrap the phase block spans in one
    # number (see TURN_PROFILE_TIMING_KEY). Absent stays absent: a turn whose
    # runner reported nothing gets no key rather than an empty dict.
    profile_timing = safe_turn_profile_timing(value.get(TURN_PROFILE_TIMING_KEY))
    if profile_timing is not None:
        result[TURN_PROFILE_TIMING_KEY] = profile_timing
    # Where the turn ran (see TURN_WORKDIR_KEY); absent when the runner reported no receipt.
    workdir = safe_turn_workdir(value.get(TURN_WORKDIR_KEY))
    if workdir is not None:
        result[TURN_WORKDIR_KEY] = workdir
    ran_by = safe_ran_by(value.get(TURN_RAN_BY_KEY))
    if ran_by is not None:
        result[TURN_RAN_BY_KEY] = ran_by
    turn_outcome = safe_turn_outcome(value.get(TURN_OUTCOME_KEY))
    if turn_outcome is not None:
        result[TURN_OUTCOME_KEY] = turn_outcome
    # Provider tokens per turn and per call (RT-TURN-RECORD-USAGE, agent_runtime.chat_turn.record.turn_usage).
    usage = safe_turn_usage(value.get(TURN_USAGE_KEY))
    if usage is not None:
        result[TURN_USAGE_KEY] = usage
    # Why the reply stopped short, when it did (agent_runtime.chat_turn.engine.reply_cut_off); absent on every other turn.
    from agent_runtime.chat_turn.engine.reply_cut_off import CUT_OFF_KEY, safe_cut_off

    if cut_off := safe_cut_off(value.get(CUT_OFF_KEY)):
        result[CUT_OFF_KEY] = cut_off
    for key in (
        "provider_submitted",
        "native_committed",
        "projection_committed",
        "projection_event_emitted",
        # True on any turn the wall budget ended — including the graceful case
        # that still projected a real reply, so "why is this reply short?" is
        # answerable from the record instead of from the operator's memory.
        "budget_exhausted",
        # True on a turn that was stopped on purpose (``journal.stop_mission_chat_turn``):
        # what tells its ``interrupted`` record apart from a crashed turn's.
        "stopped",
    ):
        if key in value:
            result[key] = bool(value.get(key))
    # The turn's reasoning counts (h-think-tokens; ``stream_gap_receipt.TurnReasoning``).
    # Absent stays absent (the provider reported none); a reported 0 stays 0.
    for key in ("reasoning_tokens", "reasoning_ms"):
        count = value.get(key)
        if type(count) is int and count >= 0:
            result[key] = count
    return result


#: The two element kinds a turn record carries. A plain tuple, NOT a ``Final`` /
#: ``StrEnum`` vocabulary: ``segment`` / ``tool`` are spelled across
#: ``persona_chat_history``, ``stream``, ``progress`` and the launcher, and W0-G5
#: arm (c) would read every member of a declared vocabulary as a routed word
#: fork-wide (fork-hygiene row, lane R4 2026-09-25). ``_ELEMENT_FIELDS`` is its
#: one reader.
ELEMENT_KINDS = ("segment", "tool")


#: When the turn settled: stamped by the journal write that moves the record into a terminal state.
TURN_ENDED_AT_KEY = "ended_at"
#: ``{tools, commands, failures, timeouts}``, counted off the record's own elements, so a live turn's
#: ``turn.end`` and its reloaded record say the same numbers (:func:`turn_counts`).
TURN_COUNTS_KEY = "counts"


def turn_counts(elements: Any) -> dict[str, int]:
    """The turn's tool calls (``tools``), those that ran a command (``commands``), and how many ended
    ``failed`` (``failures``) and ``timed_out`` (``timeouts``), off its raw or stored elements."""

    return _counted(_safe_elements(elements))


def _counted(elements: list[dict[str, Any]]) -> dict[str, int]:
    tools = [element for element in elements if element["kind"] == "tool"]
    return {
        "tools": len(tools),
        "commands": sum(1 for tool in tools if tool.get("command")),
        "failures": sum(1 for tool in tools if tool.get("outcome") == "failed"),
        "timeouts": sum(1 for tool in tools if tool.get("outcome") == "timed_out"),
    }


def _safe_elements(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    elements = [element for element in map(_safe_element, value[:_MAX_ELEMENTS]) if element is not None]
    return sorted(elements, key=lambda item: (int(item.get("seq") or 0), str(item.get("id") or "")))


def _safe_element(raw: Any) -> dict[str, Any] | None:
    """One element: the fields every kind carries, then its own kind's fields."""

    if not isinstance(raw, dict):
        return None
    kind = safe_assignment_token(raw.get("kind"))
    element_id = safe_assignment_text(raw.get("id"), limit=240)
    turn_id = safe_assignment_token(raw.get("turn_id"))
    try:
        seq = int(raw.get("seq"))
    except Exception:
        return None
    if kind not in ELEMENT_KINDS or not element_id or not turn_id:
        return None
    return {
        "kind": kind,
        "id": element_id,
        "turn_id": turn_id,
        "seq": seq,
        "state": safe_assignment_token(raw.get("state")) or "settled",
        **_settled_at(raw),
        **_ELEMENT_FIELDS[kind](raw),
    }


def _settled_at(raw: dict[str, Any]) -> dict[str, str]:
    """When this element settled (RT-TURN-ELEMENT-TIMESTAMPS): the producer's
    ``now_iso_micro`` stamp at segment end / tool finish, so a reloaded turn's
    rows each carry their own time. Absent-when-absent — a pre-stamp record or
    an element that never settled gains no key."""

    stamp = safe_assignment_text(raw.get("settled_at"), limit=40)
    return {"settled_at": stamp} if stamp else {}


def _segment_fields(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "seg_type": safe_assignment_token(raw.get("seg_type")) or "answer",
        "text": safe_assignment_text(raw.get("text"), limit=_MAX_TEXT) or "",
        "ttft_ms": non_negative_int(raw.get("ttft_ms")),
        "duration_ms": non_negative_int(raw.get("duration_ms")),
        "redacted": bool(raw.get("redacted")),
    }


def _tool_fields(raw: dict[str, Any]) -> dict[str, Any]:
    files = raw.get("files")
    safe_files = [_safe_file_label(item) for item in files[:20]] if isinstance(files, list) else []
    fields: dict[str, Any] = {
        "name": safe_assignment_token(raw.get("name")) or "tool",
        "tool_call_id": safe_assignment_text(raw.get("tool_call_id"), limit=240) or None,
        "args": safe_assignment_text(raw.get("args"), limit=800),
        "command": operator_line(raw.get("command"), limit=OPERATOR_COMMAND_MAX) or "",
        "status": safe_assignment_token(raw.get("status")) or None,
        "summary": safe_assignment_text(raw.get("summary"), limit=1200),
        "detail": safe_assignment_text(raw.get("detail"), limit=1200),
        # Each line through the operator-view rule before the record folds them to one.
        "output": safe_assignment_text(operator_text(raw.get("output")), limit=_MAX_TEXT),
        "exit_code": _safe_exit_code(raw.get("exit_code")),
        "duration_ms": non_negative_int(raw.get("duration_ms")),
        "files": [item for item in safe_files if item],
        "redacted": bool(raw.get("redacted")),
        # Generic tool input/result record — block-preserving, through the one
        # operator-view rule the producer and the progress sink ran
        # (``vocabulary.operator_view``; idempotent) under its read-side caps.
        "tool_input": operator_block_head(raw.get("tool_input"), limit=OPERATOR_TOOL_INPUT_READ_MAX),
        "tool_result": operator_block_head(raw.get("tool_result"), limit=OPERATOR_TOOL_RESULT_READ_MAX),
    }
    # T7: preserve the todo tool's structured checklist (id/content/status)
    # so the operator console can render it after the turn persists. Bounded
    # again here (defence in depth over the producer cap).
    # T9d: keep an explicit EMPTY list too (`is not None`, not truthiness) —
    # a cleared checklist persists as `todo_state: []` so a reloaded turn
    # clears the panel exactly like the live lane. `safe_todo_state`
    # returns None only for a truly absent/non-list value, so non-todo
    # elements still gain no key.
    todo_state = safe_todo_state(raw.get("todo_state"))
    if todo_state is not None:
        fields["todo_state"] = todo_state
    # RT-FU-A-SAVED-AGENT-PLAN-CARRIES-HERMES-OWN-COUNT: the count the producer made
    # (``tool_payloads.todo_plan_progress``) is saved beside the list, so a reopened
    # chat's plan arrives with Hermes' own count and Eternia never sums the steps.
    plan_progress = safe_plan_progress(raw.get("plan_progress"))
    if plan_progress is not None:
        fields["plan_progress"] = plan_progress
    # Patch observability: the diff artifact's path and its +/− counts,
    # re-bounded here (defence in depth over the producer cap) so a
    # reloaded turn offers the same viewer affordance the live one did.
    # Keyed absent-when-absent — a non-patch element gains nothing.
    patch_artifact = operator_line(raw.get("patch_artifact"), limit=OPERATOR_PATCH_ARTIFACT_MAX)
    if patch_artifact:
        fields["patch_artifact"] = patch_artifact
    patch_mode = safe_assignment_token(raw.get("patch_mode"))
    if patch_mode:
        fields["patch_mode"] = patch_mode
    # RW3: how the call ENDED (`passed` / `failed` / `timed_out`) and the
    # foreground deadline it ran under, so a reloaded turn says "timed out at
    # 180 s" exactly as the live stream did. Absent-when-absent.
    fields.update(carried_tool_outcome(raw))
    timeout_seconds = non_negative_int(raw.get("timeout_seconds"))
    if timeout_seconds is not None:
        fields["timeout_seconds"] = timeout_seconds
    for count_key in ("patch_adds", "patch_dels"):
        count = non_negative_int(raw.get(count_key))
        if count is not None:
            fields[count_key] = count
    return fields


#: Routing is data (program rule 12): one builder per element kind.
_ELEMENT_FIELDS: Mapping[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "segment": _segment_fields,
    "tool": _tool_fields,
}


# Turn-store caps for the T7 todo checklist. Compact by design — a checklist row
# is a short line and the elements ride the turn's stored record; the producer already
# bounds this, and this is the defence-in-depth boundary for foreign/legacy rows.
_TODO_STATE_MAX_ITEMS = 64
_TODO_STATE_MAX_CONTENT = 240
#: A todo item's statuses (upstream ``tools/todo_tool.py``'s); ``profile_runner.tool_payloads`` captures through it.
TODO_STATUSES = frozenset({"pending", "in_progress", "completed", "cancelled"})


def safe_todo_state(value: Any) -> list[dict[str, str]] | None:
    """Bounded, validated todo checklist for persistence.

    Keeps only ``{id, content, status, parent?}`` per item (``parent`` only when it
    names another kept item), caps item count and content
    length, and normalises unknown statuses to ``pending``. Returns ``None`` only
    when ``value`` is not a list (absent / non-todo element), so a non-todo
    element never gains the key.

    T9d: a list ``value`` — including an explicit empty one — returns a list
    (possibly ``[]``). The empty list is the cleared-checklist signal and must
    survive persistence so a reloaded turn clears the panel exactly like the live
    lane; ``items or None`` would have collapsed it back to absence."""

    if not isinstance(value, list):
        return None
    items: list[dict[str, str]] = []
    parents: list[str] = []
    for raw in value[:_TODO_STATE_MAX_ITEMS]:
        if not isinstance(raw, dict):
            continue
        item_id = safe_assignment_text(raw.get("id"), limit=120) or "?"
        content = safe_assignment_text(raw.get("content"), limit=_TODO_STATE_MAX_CONTENT) or "(no description)"
        status = str(raw.get("status") or "").strip().lower()
        if status not in TODO_STATUSES:
            status = "pending"
        items.append({"id": item_id, "content": content, "status": status})
        parents.append(safe_assignment_text(raw.get("parent"), limit=120))
    # RT-TODO-STATE-KEEPS-STEP-PARENT: the producer's rule (``tool_payloads.todo_state_items``)
    # re-applied — a parent survives only when it names ANOTHER item inside this capped list.
    ids = {item["id"] for item in items}
    for item, parent in zip(items, parents):
        if parent and parent != item["id"] and parent in ids:
            item["parent"] = parent
    return items


def _plan_count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def safe_plan_progress(value: Any) -> dict[str, Any] | None:
    """The plan count ``tool_payloads.todo_plan_progress`` makes, re-bounded for persistence:
    ``{done, total, current, current_index}`` with ``0 <= done <= total``, ``current`` capped like a step's
    text and ``current_index`` within the plan; ``None`` for any other shape (nothing saved)."""

    if not isinstance(value, dict):
        return None
    done, total = _plan_count(value.get("done")), _plan_count(value.get("total"))
    if done is None or not total or done > total:
        return None
    current = safe_assignment_text(value.get("current"), limit=_TODO_STATE_MAX_CONTENT) or None
    index = _plan_count(value.get("current_index"))
    if current is None or not index or index > total:
        current, index = None, None
    return {"done": done, "total": total, "current": current, "current_index": index}


def _safe_exit_code(value: Any) -> int | None:
    # Exit codes can be negative (signal terminations), so unlike non_negative_int we
    # keep the sign; just bound it to a sane range.
    try:
        parsed = int(value)
    except Exception:
        return None
    return parsed if -256 <= parsed <= 256 else None


def _safe_file_label(value: Any) -> str | None:
    text = safe_assignment_text(value, limit=240)
    if not text:
        return None
    return None if has_secret_value(text) else mask_local_paths(text)
