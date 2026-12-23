"""When a chat compacts at the latest, and one run's MCP tool filter on a server that is already connected."""

from __future__ import annotations

import pytest

from agent_runtime.runtime_config.sections import _mission_chat_config
from agent_runtime.mcp import LANE_MISSION_CHAT, admit_mcp_servers
from agent_runtime.mcp.admission.outcomes import McpAdmission
from agent_runtime.mcp.admission.release import teardown_mcp_admission
from agent_runtime.chat_turn.engine.profile_runner.chat_compaction_cap import cap_chat_compaction
from agent_runtime.prompt_observability.context_budget import (
    COMPACTION_BASIS_LIVE_COMPRESSOR,
    COMPACTION_BASIS_MODEL_RATIO,
    _context_budget,
)
from agent_runtime.prompt_observability.safe_views import _safe_final_model_input
from agent_runtime.runtime_config.runtime_config import MissionChatConfig


class _FakeCompressor:
    """The four attributes ``cap_chat_compaction`` touches.

    Mirrors ``agent.context_compressor.ContextCompressor``'s *contract*, not its
    internals: ``threshold_tokens`` is read/written, ``threshold_tokens_cap`` is
    the first-class field ``update_model`` re-applies, and ``context_length`` is
    the window the cap is clamped against.
    """

    def __init__(self, *, threshold_tokens: int, context_length: int):
        self.threshold_tokens = threshold_tokens
        self.context_length = context_length
        self.threshold_percent = (
            threshold_tokens / context_length if context_length else 0.0
        )
        self.threshold_tokens_cap = None


# ── T5: the config knob ─────────────────────────────────────────────────────


@pytest.mark.parametrize(("own", "window", "cap", "held", "kept"), [
    (892_500, 1_050_000, 150_000, 150_000, 150_000),  # a big window compacts at the lane's cap, also after a model switch
    (27_200, 32_000, 150_000, 27_200, 150_000),  # a small one keeps its own, earlier number: never later
    (892_500, 1_050_000, 0, 892_500, None),  # 0 is "no cap"
])
def test_a_chat_compacts_at_the_lanes_cap_or_earlier(own, window, cap, held, kept):
    """MUTATION: assign the cap whatever the model's own number is -> the small window's case, red."""
    compressor = _FakeCompressor(threshold_tokens=own, context_length=window)
    for _turn in range(2):  # a kept agent is capped again on its next turn
        cap_chat_compaction(compressor, cap)
    assert (compressor.threshold_tokens, compressor.threshold_tokens_cap) == (held, kept)


def test_absent_stanza_ships_the_default_threshold():
    assert _mission_chat_config({}).compaction_threshold_tokens == 150_000
    assert MissionChatConfig().compaction_threshold_tokens == 150_000


def test_explicit_zero_disables_the_cap_rather_than_restoring_the_default():
    """The rollback spelling must survive the parser.

    Discriminating against the obvious implementation: the sibling knobs all use
    ``_clamped_positive_int``, which maps every non-positive value onto the
    default — so ``compaction_threshold_tokens: 0`` would come back as 150,000
    and an operator's disable would silently re-enable the feature.
    """

    assert _mission_chat_config({"compaction_threshold_tokens": 0}).compaction_threshold_tokens == 0
    assert _mission_chat_config({"compaction_threshold_tokens": -5}).compaction_threshold_tokens == 0


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (5_000, 16_000),          # below the floor: a cap under turn-1's own prefix
        (9_999_999, 2_000_000),   # above the ceiling
        ("not a number", 150_000),
        (None, 150_000),
        (True, 150_000),          # bool is not an int here
        (250_000, 250_000),
    ],
)
def test_the_configured_threshold_is_clamped_not_trusted(raw, expected):
    assert _mission_chat_config({"compaction_threshold_tokens": raw}).compaction_threshold_tokens == expected


# ── T5: the receipt an operator reads ───────────────────────────────────────


_MODEL_SELECTION = {"effective_model": "gpt-5.6-luna", "effective_provider": "openai-codex"}


def test_the_context_budget_reports_the_live_threshold_not_the_window_ratio():
    """A 150 k cap must not render as "compaction at 892,500".

    The fixture is chosen so the two answers CANNOT coincide: the derivation is
    window x ratio and the reading is 150,000, so a budget that ignored the
    recorded row would show a different, larger number.
    """

    budget = _context_budget(
        _MODEL_SELECTION,
        {"context_compaction": {"schema_version": 1, "effective_threshold_tokens": 150_000}},
        None,
    )

    assert budget["compaction_tokens"] == 150_000
    assert budget["compaction_basis"] == COMPACTION_BASIS_LIVE_COMPRESSOR
    # The derivation is still reported, so the two are comparable rather than
    # one silently replacing the other.
    assert budget["compaction_tokens_model_ratio"] != 150_000
    assert budget["compaction_tokens_model_ratio"] > 150_000


def test_a_lane_that_records_no_compressor_keeps_the_derivation_and_says_so():
    budget = _context_budget(_MODEL_SELECTION, {"messages": []}, None)

    assert budget["compaction_basis"] == COMPACTION_BASIS_MODEL_RATIO
    assert budget["compaction_tokens"] == budget["compaction_tokens_model_ratio"]


def test_a_malformed_compaction_row_falls_back_rather_than_rendering_a_guess():
    for bogus in ({"effective_threshold_tokens": 0}, {"effective_threshold_tokens": "150000"}, "nope"):
        budget = _context_budget(_MODEL_SELECTION, {"context_compaction": bogus}, None)
        assert budget["compaction_basis"] == COMPACTION_BASIS_MODEL_RATIO


def test_the_redaction_safe_copy_keeps_the_compaction_row():
    """The whitelist is the reason this needs a pin.

    ``_safe_final_model_input`` rebuilds the row key by key, and the deferred
    refresh path (``_context_budget_needs_refresh``) re-derives the budget from
    the SAFE copy — so a dropped key would restore the wrong compaction number on
    exactly the rows an operator inspects after the fact. The value is 150,000,
    which differs from the derivation, so a drop is visible.
    """

    safe = _safe_final_model_input(
        {
            "messages": [],
            "context_compaction": {
                "schema_version": 1,
                "effective_threshold_tokens": 150_000,
                "threshold_tokens_cap": 150_000,
                "context_length": 1_050_000,
                "compression_in_place": False,
            },
        }
    )

    assert safe["context_compaction"]["effective_threshold_tokens"] == 150_000
    assert safe["context_compaction"]["threshold_tokens_cap"] == 150_000
    assert safe["context_compaction"]["compression_in_place"] is False
    assert _context_budget(_MODEL_SELECTION, safe, None)["compaction_tokens"] == 150_000


# ── T2: transport attribution + the reuse isolation pin ─────────────────────


@pytest.fixture
def clean_registry():
    """Leave the process-global tool registry exactly as we found it."""

    from tools.registry import registry

    yield registry
    for toolset in list(registry.get_registered_toolset_names() or []):
        if not str(toolset).startswith("mcp-"):
            continue
        for name in list(registry.get_tool_names_for_toolset(toolset) or []):
            registry.deregister(name)


class _FakeMcpTool:
    def __init__(self, name: str):
        self.name = name
        self.description = f"fake {name}"
        self.inputSchema = {"type": "object", "properties": {}}


class _FakeConnectedServer:
    """A CONNECTED server task: live session, tools already listed, no transport."""

    def __init__(self, name: str, tool_names):
        self.name = name
        self.session = object()
        self.tool_timeout = 5.0
        self._tools = [_FakeMcpTool(tool) for tool in tool_names]


_SURFACE = ("bench_read", "bench_write", "bench_delete")


def _admission(server: str = "bench", *, include=None) -> McpAdmission:
    config: dict[str, object] = {"command": "noop"}
    if include is not None:
        config["tools"] = {"include": list(include)}
    return McpAdmission(
        lane=LANE_MISSION_CHAT,
        role="qa",
        permission_mode="profile_default",
        enabled=True,
        requested=(server,),
        server_names=(server,),
        server_configs={server: config},
    )


def _registered(registry, server: str = "bench") -> set[str]:
    return {
        name.rsplit("__", 1)[-1]
        for name in (registry.get_tool_names_for_toolset(f"mcp-{server}") or [])
    }


def test_a_warm_transport_re_registers_under_THIS_runs_tool_filter(
    monkeypatch, clean_registry
):
    """The isolation pin T2's cache would have needed, on the reuse path we have.

    Sequence is the one a warm multi-persona serve process actually produces:
    persona A admits ``bench`` with no filter (full surface), its registry scope
    is torn down, and persona B then admits the SAME warm transport with a
    one-tool include list. B must see one tool.

    This is the fixture a leaky reuse would fail. Any implementation that
    remembered A's registered tool definitions and reinstalled them for B —
    which is precisely what an admission cache keyed on the server set or the
    manifest hash does, since both are identical across the two runs — hands B
    ``bench_write`` and ``bench_delete``, tools its own configuration excludes.
    The transport is deliberately left WARM between the two admissions so the
    reuse path is the one under test; on a cold transport the second admission
    would re-list from scratch and the leak could not appear.
    """

    from tools.mcp.models import get_runtime_store

    monkeypatch.setattr(get_runtime_store(), "servers", {"bench": _FakeConnectedServer("bench", _SURFACE)}, raising=False
    )

    wide = admit_mcp_servers(_admission())
    assert _registered(clean_registry) == set(_SURFACE)
    teardown_mcp_admission(wide.admitted)
    assert _registered(clean_registry) == set()
    # The transport itself survived the teardown — that is the state the reuse
    # path exists for, and the state a cache would have been tempted by.
    assert get_runtime_store().servers["bench"].session is not None

    narrow = admit_mcp_servers(_admission(include=["bench_read"]))
    try:
        assert _registered(clean_registry) == {"bench_read"}
    finally:
        teardown_mcp_admission(narrow.admitted)
