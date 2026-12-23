"""What the serve's greeting tells a client about the calls it answers: the manifest's keys and its limits."""

from __future__ import annotations

import pytest

from agent_runtime.serve_methods import serve_rpc
from tests.agent_runtime._serve_rpc_manifest import expected_manifest


def test_the_params_block_is_additive_and_the_contract_integer_does_not_move():
    """The manifest's own rule, applied to itself: a key beside ``methods`` and
    ``tiers`` changes no existing method's request or result shape, so a client
    that ignores it keeps working — and a manifest WITHOUT the block reads as
    "the eleven keys" on the launcher side rather than as an error."""

    assert serve_rpc.manifest()["contract"] == 1
    assert serve_rpc.RPC_CONTRACT_VERSION == 1
    # The top-level key set is the expectation file's, written by its producer
    # (`python -m tests.agent_runtime._serve_rpc_manifest --write`): a new additive
    # key edits that one file, never this line.
    assert set(serve_rpc.manifest()) == set(expected_manifest())


def test_the_manifest_advertises_the_operator_text_admission_its_doors_enforce():
    """A composer reads the send limit off the runtime instead of copying 64,000. The
    advertised number and unit are the ones ``normalize_operator_message`` refuses on:
    a body of exactly ``max_length`` code points is admitted, one more is refused."""

    from agent_runtime.chat_media import OperatorMessageInvalid, normalize_operator_message

    admission = serve_rpc.manifest()["limits"]["operator_text"]
    assert admission["unit"] == "unicode_code_point"
    limit = admission["max_length"]
    # Astral code points: one each in the advertised unit, two UTF-16 units each.
    assert normalize_operator_message("\U0001F600" * limit)
    with pytest.raises(OperatorMessageInvalid):
        normalize_operator_message("\U0001F600" * (limit + 1))


# ── RT-MISSION-CHAT-MESSAGE-TAKES: reviewed files (plan p10-turn §3.5, tests 4 and 5) ──


def test_the_manifest_publishes_the_native_file_limits_as_limits_files():
    """Plan test 5. Killing mutation: hard-code a number in the manifest -> drift red."""

    from agent_runtime.chats import files_capability

    assert serve_rpc.manifest()["limits"]["files"] == files_capability()
