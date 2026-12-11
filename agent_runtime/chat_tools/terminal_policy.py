"""The terminal tool's gate: the envelope decision, the interactive-CLI refusal and the chat's container scope.

Upstream ``tools/terminal_tool.py`` calls :func:`gated_terminal_call` and :func:`chat_container_scope` through the
chat-tools door. Which commands are refused lives in ``terminal_envelope``, in one pattern table.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

from agent_runtime._upstream_doors import (
    looks_like_help_or_version_command as _looks_like_help_or_version_command,
    strip_quotes as _strip_quotes,
)
from agent_runtime.chat_tools.terminal_envelope.classes import ungoverned_block_reason

__layer__ = "wiring"

logger = logging.getLogger(__name__)


_HERMES_INTERACTIVE_SUBCOMMAND_RE = re.compile(
    r"(?:^|[;&|]\s*|&&\s*|\|\|\s*)"
    r"(?:\S*[\\/])?hermes(?:\.exe)?"
    r"(?:\s+(?:-p|--profile)\s+\S+)?"
    r"\s+(?:tools|setup)\b",
    re.IGNORECASE,
)


def _harness_safety_block(command: str) -> str | None:
    """The ungoverned lanes' refusal reason for ``command``, or ``None``; inert outside a harness run."""

    from agent_runtime.run_context import runtime_root_signal

    if not runtime_root_signal():  # the run's bound root, else the process env (run-serialization S3)
        return None
    return ungoverned_block_reason(command)


def _harness_envelope_gate(
    command: str,
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """The single envelope decision for this command, as ``(block, provenance)``.

    ``block`` is the refusal payload, or ``None`` to proceed.

    ``provenance`` is the second half, added 2026-08-09. It is non-``None`` only
    when the command was GRANTED (a formerly-refused gated class that ran
    because a config grant or the run's permission mode allowed it), and it
    carries the account of WHY into the tool result the agent actually reads.
    Without it the granted path was silent: the runtime recorded the receipt and
    the agent — the receipt's own subject — had no way to know it existed, so an
    agent asked to confirm the mechanism could only report it missing. Every
    other command (ungoverned lane, ungated class) gets ``None`` and pays
    nothing; see ``agent_runtime.chat_tools.terminal_envelope.envelope_provenance``.

    Two layers, in order:

    1. **The governed-lane policy** (``agent_runtime.chat_tools.terminal_envelope``). When
       a run has bound a :class:`TerminalEnvelopeScope` for a governed lane
       (today: mission-chat only), that module is the ONE decision point: an
       ungranted gated command is a typed refusal that names the ROOT-config
       key which would grant it, and a granted one runs with its provenance
       recorded. This layer does NOT consult ``HERMES_AGENT_RUNTIME_ROOT``,
       which is what closes the historical fail-open branch — a mission-chat
       persona that binds no Hermes profile never exported that variable, so
       the envelope was inert and ``tools/approval.py``'s non-interactive
       fail-open default let ``git push`` through, unrecorded (both branches
       observed live 2026-07-26; see the module docstring of
       ``agent_runtime/chat_tools/terminal_envelope.py``).
    2. **The legacy envelope** — unchanged, and reached on every ungoverned
       lane (worker ticks, free-chat, ``hermes chat``, cron, gateway, acp) plus
       whenever the policy module cannot be imported. Import failure falls back
       to the hard block: fail CLOSED, never open.
    """

    if not isinstance(command, str):
        # A non-string command has no class to classify and no envelope opinion.
        # It falls through to ``_terminal_tool_run``'s typed invalid-command
        # error, which is where it was answered before this gate moved ahead of
        # that check — the ordering is preserved deliberately, not incidentally.
        return None, None

    try:
        from agent_runtime.chat_tools.terminal_envelope import (
            blocked_result,
            envelope_decision,
            envelope_provenance,
            record_envelope_decision,
        )

        decision = envelope_decision(command)
    except Exception:
        # Fail closed: an unavailable policy module means the legacy envelope
        # below decides, exactly as it did before this seam existed.
        logger.debug("Terminal envelope policy unavailable; using legacy envelope", exc_info=True)
        decision = None
    else:
        if decision is not None:
            receipted = bool(record_envelope_decision(decision, command))
            if decision.refused:
                return blocked_result(decision), None
            # Granted, or not an envelope-gated command at all. Either way the
            # governed lane has spoken and the legacy pattern table must not
            # re-block what an operator grant just allowed. A GRANT also reports
            # its provenance upward; an ungated command resolves to ``None`` and
            # the result is byte-identical to before.
            return None, envelope_provenance(decision, receipted=receipted)

    reason = _harness_safety_block(command)
    if reason is None:
        return None, None
    _log_harness_blocked_attempt(command, reason)
    return {
        "output": "",
        "exit_code": -1,
        "error": f"BLOCKED by Harness execution safety envelope: {reason}",
        "status": "blocked",
        "blocked_by": "harness_execution_safety",
        "block_reason": reason,
    }, None


def _with_envelope_provenance(
    result: str,
    provenance: Optional[dict[str, Any]],
) -> str:
    """Merge a grant's provenance into the tool's JSON result string.

    Best-effort by construction and in that order of priority: observability
    must never damage the answer. Anything unexpected — a non-dict payload, a
    result that is not JSON at all — returns the ORIGINAL string untouched
    rather than raising or substituting a synthesized one. The agent losing a
    provenance block is a degraded turn; the agent losing its command output is
    a broken one.
    """

    if not provenance:
        return result
    try:
        payload = json.loads(result)
        if not isinstance(payload, dict):
            return result
        payload.update(provenance)
        return json.dumps(payload, ensure_ascii=False)
    except Exception:
        logger.debug("Could not attach envelope provenance to terminal result", exc_info=True)
        return result


def _log_harness_blocked_attempt(command: str, reason: str) -> None:
    try:
        from agent_runtime.chat_tools.terminal_envelope import record_legacy_block

        record_legacy_block(command, reason)
    except Exception:
        logger.warning("Failed to write Harness blocked-command audit", exc_info=True)


def _interactive_cli_guidance(command: str) -> str | None:
    """Block known interactive Hermes CLIs in non-PTY foreground tool calls.

    ``hermes tools`` and ``hermes setup`` launch menu UIs and wait for stdin.
    In gateway/Telegram turns that looks like Alice is stuck, especially if the
    command is piped through ``head`` and the subprocess tree keeps waiting.
    Prefer non-interactive config inspection or explicit PTY usage.
    """
    if _looks_like_help_or_version_command(command):
        return None
    if _HERMES_INTERACTIVE_SUBCOMMAND_RE.search(_strip_quotes(command)):
        return (
            "This command starts an interactive Hermes menu (for example "
            "`hermes tools` or `hermes setup`) and can hang in non-PTY gateway "
            "turns. Use non-interactive config/file inspection, add an explicit "
            "non-interactive subcommand/flag if available, or rerun with pty=true "
            "only when interactive input is actually required."
        )
    return None


def chat_container_scope() -> str | None:
    """The persona chat's tool-execution scope, or ``None`` outside one (or on any failure).

    ``tools.terminal_tool._resolve_container_task_id`` returns it first, so a chat's
    commands share one container. Lane FOOTPRINT-DROP (2026-09-27) moved it here."""
    try:
        from agent_runtime.persona_chat_continuity import current_tool_execution_scope

        return current_tool_execution_scope()
    except Exception:
        return None


def gated_terminal_call(run, command, **kwargs) -> str:
    """Execute a command, gated by the envelope and accounted for in the result.

    Thin by design. The envelope decision happens ONCE, here, and the grant's
    provenance is merged ONCE, here — which is the whole reason this wrapper
    exists rather than the gate living inside :func:`_terminal_tool_run`. That
    body has well over a dozen ``return json.dumps(...)`` exits (timeouts,
    backend failures, background handoffs, PTY paths); attaching provenance at
    each of them would be a hand-maintained list that a new exit silently falls
    out of, and a granted command whose result quietly lost its audit account is
    exactly the invisible-fact class this change was made to retire. One
    chokepoint means a new exit inherits the behaviour for free.

    Argument and return contract: see ``tools.terminal_tool._terminal_tool_run`` (*run*). The model-facing
    schema is ``TERMINAL_SCHEMA``/``TERMINAL_TOOL_DESCRIPTION``, not this
    docstring, so the tool the model sees is unchanged.
    """

    try:
        block, provenance = _harness_envelope_gate(command)
    except Exception as exc:  # pragma: no cover - the gate is defensive throughout
        # Fail CLOSED, in the same shape the body's own handler returns. Moving
        # the gate out of ``_terminal_tool_run`` moved it out of that
        # ``except Exception`` too; without this, a gate fault would stop being
        # a typed tool error and start propagating into the tool executor — and
        # a command whose safety decision crashed must not run on the way there.
        logger.error("Terminal envelope gate failed; refusing command", exc_info=True)
        return json.dumps({
            "output": "",
            "exit_code": -1,
            "error": f"Failed to execute command: {exc}",
            "status": "error",
        }, ensure_ascii=False)
    if block is not None:
        return json.dumps(block, ensure_ascii=False)
    if not kwargs.get("background") and not kwargs.get("pty") and isinstance(command, str):
        guidance = _interactive_cli_guidance(command)
        if guidance:
            return json.dumps({"output": "", "exit_code": -1, "error": guidance,
                               "status": "error"}, ensure_ascii=False)
    return _with_envelope_provenance(run(command, **kwargs), provenance)
