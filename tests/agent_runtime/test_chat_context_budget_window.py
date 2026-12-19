"""A chat's context budget uses the window the turn ran with, read through ``runtime.prompt_context.chat``.

A model absent from upstream's static map (Eternia's QA fake model ``qa-fixture``, any
custom-provider or local model) still gets a budget when its config names
``model.context_length``, because the turn records the window its live compressor held
(``final_model_input.context_compaction.context_length``). ``window_basis`` says which source
answered. Row ``RT-FU-A-CHATS-CONTEXT-BUDGET-USES-THE-WINDOW-THE-MODEL-RUNS-WITH``.
"""

from __future__ import annotations

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.prompt_observability.context_store import (
    _merge_latest_contexts, load_persisted_context_row, persist_context_row,
)
from agent_runtime.prompt_observability.safe_views import _safe_final_model_input
from agent_runtime.prompt_observability.turn_results import attach_prompt_observability_turn_results

_INSTANCE, _SESSION = "inst-budget", "chat-budget"
_FIXTURE_MODEL = {"effective_model": "qa-fixture", "effective_provider": "custom"}
_MAPPED_MODEL = {"effective_model": "claude-opus-5", "effective_provider": "anthropic"}


def _final_input(context_length: int | None) -> dict:
    final = {"messages": [{"role": "user", "bytes": 400}]}
    if context_length is not None:
        final["context_compaction"] = {
            "schema_version": 1, "effective_threshold_tokens": 64_000, "context_length": context_length,
        }
    return final


def _run_turn(model_selection: dict, context_length: int | None) -> None:
    context = {"context_id": "ctx-budget", "persona_instance_id": _INSTANCE, "persona_id": "neko_supervisor",
               "session_id": _SESSION}
    attach_prompt_observability_turn_results(
        context, final_model_input=_final_input(context_length), model_selection=model_selection,
    )
    persist_context_row(context, store_catalog=lambda ref, rows: None)


def _chat_budget() -> dict | None:
    response = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "b", "method": "runtime.prompt_context.chat",
                                         "params": {"persona_instance_id": _INSTANCE, "session_id": _SESSION}})
    return response["result"]["context_budget"]


@pytest.mark.parametrize(("model", "recorded", "window", "basis"), [
    (_FIXTURE_MODEL, 128_000, 128_000, "live_compressor"),  # the QA fake model, absent from the map
    (_MAPPED_MODEL, 200_000, 200_000, "live_compressor"),  # the recorded window wins over the map's 1M
    (_MAPPED_MODEL, None, 1_000_000, "static_map"),  # no recorded window: the map answers
])
def test_a_chats_budget_uses_the_window_the_turn_ran_with(model, recorded, window, basis):
    _run_turn(model, recorded)

    budget = _chat_budget()

    assert (budget["window_tokens"], budget["window_basis"]) == (window, basis)
    assert budget["compaction_tokens_model_ratio"] == int(window * budget["compaction_ratio"])


def test_a_model_with_no_recorded_window_and_no_map_entry_gets_no_budget():
    _run_turn(_FIXTURE_MODEL, None)

    assert _chat_budget() is None


def test_the_deferred_refresh_keeps_the_recorded_window():
    """A row persisted without a budget is re-derived from its redaction-safe input on the snapshot path."""

    persist_context_row(
        {"context_id": "ctx-old", "persona_instance_id": _INSTANCE, "persona_id": "neko_supervisor",
         "session_id": _SESSION, "model_selection": _FIXTURE_MODEL,
         "final_model_input": _safe_final_model_input(_final_input(128_000)), "context_budget": None},
        store_catalog=lambda ref, rows: None,
    )

    (refreshed,) = _merge_latest_contexts([], disk_rows=[load_persisted_context_row("ctx-old")])

    assert (refreshed["context_budget"]["window_tokens"], refreshed["context_budget"]["window_basis"]) == (
        128_000, "live_compressor",
    )
