"""Pay a chat actor's first-turn-only costs on the prewarm thread.

h-conn-pool (``Harness_Brain/20 — Active Initiatives/runtime-queue.md``, the A5
read row). The A5 split named ``lead_in`` (``preflight_done`` -> the start of
``build_api_request``) as the first turn's cost: 516 ms on Neko ``323d4f079037``
turn 1, 0-1 ms on every later turn; ``kwargs`` read 150 ms against 44-73. Run
offline, both are one-time process work, not the agent's:

* ``lead_in`` is ``announce_api_call`` picking a spinner verb --
  ``agent/display.py::KawaiiSpinner.get_thinking_verbs`` -> ``agent.i18n.t`` ->
  the first parse of the bundled locale YAML (pure-Python ruamel, cached per
  ``(home, language)`` in ``agent.i18n._catalog_cache``).
* ``kwargs`` is ``agent._build_api_kwargs``'s lazy forward importing
  ``agent.chat_completion_helpers``.
* ``client_built -> request_sent`` carries a third: the OpenAI SDK's first
  ``platform_headers()`` (``platform.platform()`` -> two WMI queries on Windows,
  ~300 ms, cached for the process) and its ``client.responses`` resource import.

h-send-window (2026-10-06) adds two more, from the Neko turn-1 records ``c1cfc36c``
/ ``3e412f30`` (each the first chat turn of its serve process) against their warm
turns:

* ``provider_request_started -> conversation_started`` 422 / 111 ms (warm 5-12):
  ``agent/turn_facade.py::run_conversation``'s lazy imports -- the Relay binding
  (``nemo_relay`` and its ~20 submodules, via ``relay_runtime._load_nemo_relay``),
  ``relay_shared_metrics`` and its ``shared_metrics*`` family, the turn lease and
  its neighbours; then ``build_turn_context``'s (title generator, native
  persistence, bot-mode DM, MCP tool names). Offline (the turn-cost guard
  scenario, a stack sampler between the marks) 129 ms against 16 warm, every
  sample inside an import.
* ``context_built -> observability_built`` 484 / 518 ms (warm 60-150):
  ``observability_catalog_walk_ms=312 / 330`` -- the serve's skill-catalog memo
  is COLD on its first chat turn, because the hub's snapshot builds (the only
  other readers) run in the snapshot worker process. The memo is process-wide,
  so the prewarm reads it once (the caller's ``skill_catalog`` step, ``operator_turn_policy``).

h-turn1-conn adds the response side: the SDK's first parse of a streamed
Responses event (``openai._models.construct_type`` building the
``ResponseStreamEvent`` discriminated union and each variant's model) landed
between turn 1's first byte and its first event -- ``send_window_receipt
first_event_lag_ms`` 21.5-23.0 ms on the turn-cost guard's turn 0 against
0.4 on every later turn, 277.6 / 334.2 ms in a cold test process.
:func:`_warm_sdk_event_parse` feeds one synthetic event of each kind a text
or reasoning turn sees through the SDK's own ``Stream`` over an in-memory
``httpx.Response``: nothing is sent. Two more first-turn lazy imports,
stack-sampled in the guard's turn 0: ``agent_runtime.devices.gateway_targets`` (via
the ambient HUD block, before ``context_built``) and
``agent_runtime.chats.live_log.chat_live_log`` (the write-ahead's first mirror).

:func:`warm_first_turn_paths` runs each once, under the prewarm's own scopes (the
catalog is keyed by the profile home the turn will run in), so the first turn
finds them cached. It sends nothing anywhere and never raises.
"""

from __future__ import annotations

import importlib
import logging
import time
from typing import Any

__layer__ = "policy"

logger = logging.getLogger(__name__)

#: ``profile_timing`` key the prewarm writes: what this warm-up cost it.
PREWARM_FIRST_TURN_WARMUP_MS = "prewarm_first_turn_warmup_ms"

#: Modules a turn imports lazily on its way to the provider request:
#: the loop and its phases, the ``_build_api_kwargs`` target, the dispatch's
#: stream wrapper; then (h-send-window) the turn facade's entry imports, the
#: Relay binding and the turn-context builder's. Each is imported on its own and
#: a missing one (``nemo_relay`` is an optional install) is skipped.
FIRST_TURN_MODULES = (
    "agent.conversation_loop", "agent.chat_completion_helpers", "agent.relay_llm",
    "agent.turn_facade", "agent.turn_facade_lease", "agent.turn_liveness", "agent.periodic_scheduler",
    "agent.aux_accounting", "agent.relay_cwd", "agent.review_idle_queue", "agent.subagent_lifecycle",
    "nemo_relay", "hermes_cli.observability.relay_shared_metrics",
    "hermes_cli.observability.shared_metrics_send_config", "hermes_cli.moa_config",
    "agent_runtime.chat_turn.engine.persona_turn_binding", "agent_runtime.chat_turn.record.usage_ledger", "agent_runtime.chat_turn.record.turn_outcome",
    "agent.title_generator", "agent_runtime.chats.sessions.native_persistence", "bots.dm_delivery", "agent.tool_snapshot",
    "hermes_cli.build_info", "hermes_cli.lifecycle",
    "agent.opencode_affinity", "agent.plugin_stream_hooks", "agent.replay_cleanup",
    "hermes_cli.observability.shared_metrics_process", "agent_runtime.skills.publishability",
    "agent_runtime.skills.inventory", "agent_runtime.observability.transport_phase_trace",
    "agent.chat_completion_nonstream", "agent.reasoning_timeouts",
    "agent_runtime.observability.stream_gap_receipt", "agent_runtime.observability.send_window_receipt",
    "agent_runtime.devices.gateway_targets", "agent_runtime.chats.live_log.chat_live_log",
    # Upstream v0.21.6 adds these to the turn path (voice route, Anthropic thinking replay,
    # the dead-connection sweep helpers).
    "agent.voice_turn_route", "agent.anthropic_thinking_replay", "agent.agent_runtime_helpers_dead_connections",
    # ... and the local-runtime capability probe, and the stdlib netrc the HTTP client's
    # credential lookup imports (the turn-cost guard saw both on turn 0, 2026-10-10).
    "hermes_cli.local_runtime.capabilities", "netrc",
    # ... and the effort receipt every provider dispatch logs (M2.05; the idle-box guard saw it, 2026-10-11).
    "agent_runtime.providers.effort",
    # ... and upstream's credential service-tier negotiation every request's fast-mode overrides
    # import (`agent/fast_mode.py`; the idle-box guard saw it 10/10, 2026-10-18).
    "agent.codex_service_tiers",
    # Upstream v0.22.4's turn path: image replay, the session contract / cron reads, tool-output
    # limits and hook-output spill, and the fork's steer buffer now reached through upstream's
    # ticketed steer parts (the counts guard saw all six on turn 0 at the release merge, 2026-10-22).
    "agent.image_replay", "agent_runtime.upstream_doors.steering", "gateway.session_contract", "gateway.session_cron",
    "agent.hook_output_spill", "tools.results",
    # ... and the harness review prompts the eternia-harness plugin arms on the turn's agent
    # (``plugins/eternia-harness`` lazy-imports them; the counts guard saw it on turn 0, 2026-10-31).
    "agent_runtime.skills.review_prompts",
    # ... and the write-ahead's own: the turn address and the checkpoint / slot-worktree reads its
    # first journal write imports (the idle-box guard saw all five between ``write_ahead`` and
    # ``agent_ready`` on turn 0 only, RT-TURN0-REQUEST-SENT-IDLE-RED, 2026-11-01).
    "agent_runtime.vocabulary.address", "agent_runtime.install_roots.machine_identity", "agent_runtime.workspaces.slots.slot_worktrees",
    "agent_runtime.chats.history.turn_checkpoints", "agent_runtime.workspaces.slots.workspace_slot_overlay",
    # Upstream v0.23.1's turn path: the bot-chain / bot-loop guard, the side-question lease and
    # request, the reasoning carriers and the gateway's response filters (the counts guard saw all
    # six between write_ahead and request_sent on turn 0 at the v0.23.1 sync gate, 2026-11-10).
    "agent.bot_chain", "agent.reasoning_carriers", "agent.side_question_lease", "agent.side_question_request",
    "gateway.bot_loop_guard", "gateway.response_filters",
    # ... and the iteration-summary usage hook the phase trace installs, and the queued-turn
    # origin the chat send reads (the counts guard saw both between write_ahead and request_sent
    # on turn 0, run alone at hermes main 247e4c83cc, 2026-11-15).
    "agent_runtime.chat_turn.record.summary_call_usage", "hermes_cli.harness_parts.serve.queued_turn_origin",
    # Upstream v1.0.7's turn path (plugin-deps notice, suspend-safe credentials, auxiliary hooks,
    # fallback notice, onboarding, output-budget timeout, session fork, video read, observer
    # lifecycle, tool tally, the gateway's API/session config and the Windows accept it imports,
    # active sessions, input sanitising, model catalog, streaming speech, Bot Mode's relay and
    # message tool) and the chat-turn engine's own split modules and billed lane (the counts guard
    # saw all 24 between write_ahead and request_sent on turn 0 once its prewarm ran again, 2026-12-19).
    "agent.agent_init_plugin_deps", "agent.agent_runtime_credentials", "agent.auxiliary_hooks",
    "agent.fallback_notice", "agent.onboarding_session", "agent.output_budget_timeout",
    "agent.plugin_session_fork", "agent.transports.video_read", "agent.turn_observer_lifecycle",
    "agent.turn_tool_tally", "asyncio.proactor_events", "bots.relay", "gateway.run_api", "gateway.session_config",
    "gateway.windows_proactor_accept", "hermes_cli.active_sessions", "hermes_cli.input_sanitize",
    "hermes_cli.model_catalog", "speech.synthesis.streaming", "tools.message_agent_tool",
    "agent_runtime.chat_turn.engine.operator_gateway_turn", "agent_runtime.chat_turn.engine.title_upgrade_defer",
    "agent_runtime.chat_turn.engine.turn_stop", "agent_runtime.providers.billed_lane",
)


def _warm_spinner_catalog() -> None:
    from agent.display import KawaiiSpinner

    KawaiiSpinner.get_thinking_faces()
    KawaiiSpinner.get_thinking_verbs()


def _warm_request_modules() -> None:
    for name in FIRST_TURN_MODULES:
        try:
            importlib.import_module(name)
        except Exception:
            logger.debug("first-turn module %s not importable", name, exc_info=True)


def _warm_sdk_request_build(agent: Any) -> None:
    """The SDK's process-wide first-request costs: platform headers and the resource import."""

    client = getattr(agent, "client", None)
    platform_headers = getattr(type(client), "platform_headers", None)
    if callable(platform_headers):
        platform_headers(client)
    getattr(client, "responses", None)


def _synthetic_stream_events() -> list[dict[str, Any]]:
    """One event of each kind a reasoning-then-text Responses turn streams, in order."""

    response = {"id": "resp_warmup", "object": "response", "created_at": 0, "model": "warmup",
                "status": "in_progress", "output": [], "parallel_tool_calls": True, "tool_choice": "auto",
                "tools": []}
    reasoning = {"type": "reasoning", "id": "rs_warmup", "summary": [], "encrypted_content": "x"}
    part = {"type": "output_text", "text": "", "annotations": []}
    message = {"type": "message", "id": "msg_warmup", "role": "assistant", "status": "in_progress",
               "content": []}
    done_message = {**message, "status": "completed", "content": [{**part, "text": "ok"}]}
    usage = {"input_tokens": 1, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 1,
             "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 2}
    text = {"item_id": "msg_warmup", "output_index": 1, "content_index": 0}
    events = [
        {"type": "response.created", "response": response},
        {"type": "response.in_progress", "response": response},
        {"type": "response.output_item.added", "output_index": 0, "item": reasoning},
        {"type": "response.reasoning_summary_part.added", "item_id": "rs_warmup", "output_index": 0,
         "summary_index": 0, "part": {"type": "summary_text", "text": ""}},
        {"type": "response.reasoning_summary_text.delta", "item_id": "rs_warmup", "output_index": 0,
         "summary_index": 0, "delta": "x"},
        {"type": "response.output_item.done", "output_index": 0, "item": reasoning},
        {"type": "response.output_item.added", "output_index": 1, "item": message},
        {"type": "response.content_part.added", **text, "part": part},
        {"type": "response.output_text.delta", **text, "delta": "ok", "logprobs": []},
        {"type": "response.output_text.done", **text, "text": "ok", "logprobs": []},
        {"type": "response.content_part.done", **text, "part": {**part, "text": "ok"}},
        {"type": "response.output_item.done", "output_index": 1, "item": done_message},
        {"type": "response.completed",
         "response": {**response, "status": "completed", "output": [reasoning, done_message], "usage": usage}},
    ]
    return [{**event, "sequence_number": index} for index, event in enumerate(events)]


def _warm_sdk_event_parse(agent: Any) -> None:
    """The SDK's process-wide first-event parse, through its own ``Stream`` and nothing on the wire."""

    import json

    import httpx

    try:
        import openai
        from openai.types.responses import ResponseStreamEvent
    except ImportError:  # no SDK (the phone profile omits it; the shim has no Stream): nothing to warm
        return

    client = getattr(agent, "client", None)
    if not isinstance(client, openai.OpenAI):
        return
    body = b"".join(
        f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode() for event in _synthetic_stream_events()
    )
    response = httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body,
                              request=httpx.Request("POST", "https://warmup.invalid/responses"))
    for _ in openai.Stream(cast_to=ResponseStreamEvent, response=response, client=client):
        pass


def _warm_models_dev_catalog() -> None:
    """Fill upstream's process-wide models.dev cache before turn 0. Since v0.21.6 the first
    tool-definition build reaches it (``browser_use_cli`` schema -> vision fast path ->
    ``agent.models_dev.get_model_capabilities``), so an empty cache put the catalogue fetch
    inside the turn (turn-cost guard, 2026-10-10: ``settle_turn_tools`` 340-450 ms on turn 0,
    ``fetch_models_dev`` -> ``requests.get``)."""
    from agent.models_dev import fetch_models_dev

    fetch_models_dev()


_STEPS = (
    ("models_dev_catalog", lambda agent: _warm_models_dev_catalog()),
    ("spinner_catalog", lambda agent: _warm_spinner_catalog()),
    ("request_modules", lambda agent: _warm_request_modules()),
    ("sdk_request_build", _warm_sdk_request_build),
    ("sdk_event_parse", _warm_sdk_event_parse),
)


def warm_first_turn_paths(
    agent: Any, timing: dict[str, Any], extra_steps: tuple = (), *, should_stop: Any = None
) -> None:
    """Run every warm-up step for *agent* (plus a higher layer's *extra_steps*); record the total in *timing*. Never raises.

    *should_stop* (h-turn-wait) is asked before each step; a truthy answer skips the
    rest -- the prewarm runs these inside ``WORKDIR_LOCK`` and a turn is waiting.
    """

    started = time.perf_counter()
    for name, step in _STEPS + tuple(extra_steps):
        if should_stop is not None and should_stop():
            break
        try:
            step(agent)
        except Exception:
            logger.debug("first-turn warm-up step %s failed", name, exc_info=True)
    try:
        timing[PREWARM_FIRST_TURN_WARMUP_MS] = max(0, int((time.perf_counter() - started) * 1000))
    except Exception:
        pass


# ── the process-once half, paid at serve boot (h-prewarm-order) ───────────────
#
# The 2026-10-06 01:24:59.35 -> 01:25:04.62 silent span of the boot actor
# prewarm (5.3 s, ``system_prompt_build_ms=2159``), re-measured offline in a
# cold process (scratch home, loopback provider): the first system-prompt build
# is 3,232 ms of which 3,050 ms is upstream's once-per-process scratch prune
# (``build_environment_hints`` -> ``get_scratch_dir`` -> ``prune_scratch_dir``
# -> ``reap_processes_rooted_in``: ``psutil`` reads the cwd of every process on
# the host, ~6 ms each); the second build is 39 ms. ``sdk_request_build`` is
# 1,579 ms, of which ~1,420 ms is importing ``openai.resources.responses`` and
# ~130 ms ``platform.platform()``. On Linux the prune runs at import
# (``hermes_bootstrap.export_scratch_tmp_env``); on Windows the OS's ``%TEMP%``
# makes that hook return before it, so the first prompt build paid it -- on the
# one worker the operator's opened chat queues behind.
#
# Every step below is process-wide (a global flag, a module import, the
# ``platform`` cache), so paying it once on the serve's boot thread removes it
# from every construction after.

PROCESS_ONCE_WARM_RECEIPT = (
    "serve_process_once_warm scratch_prune_ms=%d sdk_responses_ms=%d platform_ms=%d request_modules_ms=%d"
)

#: The SDK resource the codex turn sends through (``client.responses``).
SDK_RESPONSES_MODULE = "openai.resources.responses"


def _warm_scratch_prune() -> None:
    from hermes_constants import get_scratch_dir

    get_scratch_dir()


def _warm_sdk_responses() -> None:
    importlib.import_module(SDK_RESPONSES_MODULE)


def _warm_platform() -> None:
    import platform

    platform.platform()


_PROCESS_ONCE_STEPS = (
    ("scratch_prune", _warm_scratch_prune),
    ("sdk_responses", _warm_sdk_responses),
    ("platform", _warm_platform),
    ("request_modules", _warm_request_modules),
)


def warm_process_once_costs() -> dict[str, int]:
    """Pay the process-once costs a chat actor's construction would pay; log one receipt. Never raises."""

    spent: dict[str, int] = {}
    for name, step in _PROCESS_ONCE_STEPS:
        started = time.perf_counter()
        try:
            step()
        except Exception:
            logger.debug("process-once warm step %s failed", name, exc_info=True)
        spent[name] = max(0, int((time.perf_counter() - started) * 1000))
    logger.info(PROCESS_ONCE_WARM_RECEIPT, *(spent[name] for name, _ in _PROCESS_ONCE_STEPS))
    return spent


__all__ = [
    "FIRST_TURN_MODULES",
    "PREWARM_FIRST_TURN_WARMUP_MS",
    "PROCESS_ONCE_WARM_RECEIPT",
    "warm_first_turn_paths",
    "warm_process_once_costs",
]
