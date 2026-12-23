"""Token authority: the provider meter, not a heuristic, says what a turn cost.

Regression cover for the 2026-07-16 defect class — the Mission Control context
inspector reported a bytes//4 estimate over system+user messages only (blind to
tool schemas, which ship in full on every API call) while the turn was billed
per call across a 2-19 call tool loop. Two parallel authorities, no
reconciliation, a 6K inspector next to a 13K bill.

Design: docs/archive/mission_control/2026-08-22-pre-consolidation/TOKEN_AUTHORITY_DESIGN_2026-07-16.md (launcher repo).
"""

from __future__ import annotations

import re
from pathlib import Path

from agent.usage_pricing import CanonicalUsage
from agent_runtime.chat_turn import USAGE_LEDGER_MAX_ROWS, bind_usage_ledger, on_post_api_request, record_usage

REPO_ROOT = Path(__file__).resolve().parents[2]


# --------------------------------------------------------------------------
# H1 — per-call usage ledger (agent_runtime.chat_turn.record.usage_ledger, fed by post_api_request)
# --------------------------------------------------------------------------


def test_ledger_records_one_row_per_call_with_canonical_prompt_tokens():
    with bind_usage_ledger() as ledger:
        record_usage(CanonicalUsage(input_tokens=100, cache_read_tokens=900, output_tokens=5))
        record_usage(CanonicalUsage(input_tokens=50, cache_read_tokens=2_000, output_tokens=7))

    assert [row["call_index"] for row in ledger] == [1, 2]
    # prompt = input + cache_read + cache_write (CanonicalUsage's definition).
    assert ledger[0]["prompt_tokens"] == 1_000
    assert ledger[1]["prompt_tokens"] == 2_050
    assert ledger[0]["cache_read_tokens"] == 900


def test_post_api_request_usage_summary_becomes_a_row():
    """The hook payload's ``usage`` is upstream's normalized bucket summary."""
    with bind_usage_ledger() as ledger:
        on_post_api_request(usage={"prompt_tokens": 42_733, "input_tokens": 733, "output_tokens": 9,
                                   "cache_read_tokens": 42_000}, turn_id="t", session_id="s")
        on_post_api_request(usage=None, turn_id="t")  # a response without usage adds no row

    assert ledger == [{"call_index": 1, "prompt_tokens": 42_733, "input_tokens": 733, "output_tokens": 9,
                       "cache_read_tokens": 42_000, "cache_write_tokens": 0, "reasoning_tokens": 0,
                       "billed_lane": {"state": "unattributed", "reason": "not_recorded"}}]


def test_no_bound_ledger_records_nothing():
    record_usage(CanonicalUsage(input_tokens=1))
    with bind_usage_ledger() as ledger:
        pass
    assert ledger == []


def test_ledger_is_bounded():
    with bind_usage_ledger() as ledger:
        for _ in range(USAGE_LEDGER_MAX_ROWS + 20):
            record_usage(CanonicalUsage(input_tokens=1))

    assert len(ledger) == USAGE_LEDGER_MAX_ROWS


def test_every_usage_accrual_site_is_covered_by_the_ledger():
    """Guard: a new accrual site must not silently skip the ledger.

    Exactly two sites advance the session_* token counters. ``turn_usage.py`` is
    upstream's, and the call it accrues for fires ``post_api_request`` (the
    plugin's ledger hook); the Codex app-server path never fires that hook, so
    ``codex_runtime.py`` records the row itself. A third site reds here.
    """
    # The direct form, and the Codex path's ``setattr(agent, f"session_{key}", ... + value)`` loop.
    accrual = re.compile(r"session_(?:prompt|input)_tokens\s*\+=|setattr\(agent, f\"session_\{key\}\"")
    sites = sorted(
        path.relative_to(REPO_ROOT).as_posix()
        for path in (REPO_ROOT / "agent").rglob("*.py")
        if accrual.search(path.read_text(encoding="utf-8", errors="replace"))
    )
    assert sites == ["agent/codex_runtime.py", "agent/turn_usage.py"]
    codex = (REPO_ROOT / "agent" / "codex_runtime.py").read_text(encoding="utf-8")
    assert "record_usage(canonical_usage)" in codex


def test_the_plugin_feeds_the_ledger_from_post_api_request():
    import importlib.util

    path = REPO_ROOT / "plugins" / "eternia-harness" / "__init__.py"
    spec = importlib.util.spec_from_file_location("_eternia_harness_ledger_under_test", path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    hooks = {}

    class _Ctx:
        def __getattr__(self, name):
            return lambda *a, **k: None

        def register_hook(self, name, callback):
            hooks[name] = callback

    plugin.register(_Ctx())
    with bind_usage_ledger() as ledger:
        hooks["post_api_request"](usage={"prompt_tokens": 7}, turn_id="t", api_call_count=1)
    assert [row["prompt_tokens"] for row in ledger] == [7]


def test_the_persona_runner_binds_the_ledger_around_the_turn():
    from agent_runtime.chat_turn.engine.operator_turn_runtime import _run_conversation_with_usage_ledger

    class _Agent:
        def run_conversation(self):
            on_post_api_request(usage={"prompt_tokens": 11})
            on_post_api_request(usage={"prompt_tokens": 13})
            return {"final_response": "ok"}

    result = _run_conversation_with_usage_ledger(_Agent())
    assert [row["prompt_tokens"] for row in result["usage_ledger"]] == [11, 13]
