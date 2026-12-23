"""A provider's refusal is read off the typed error it left, its reset in every shape providers send."""

from __future__ import annotations

import time

import pytest

from agent_runtime.providers import AMBIGUOUS_400_FAILURE_REASONS, PROVIDER_REFUSAL_STATUS_CODES, ProviderRefusal, provider_refusal_from_block


def test_only_a_providers_own_refusal_reads_as_one():
    """A 5xx, an unclassified 400 and one Hermes can repair stay ambiguous: the request may have run, or runs again."""
    def refused(**block):
        verdict = provider_refusal_from_block(block)
        return verdict is not None and verdict.status_code == block["status_code"]

    assert all(refused(status_code=status) for status in PROVIDER_REFUSAL_STATUS_CODES)
    assert refused(status_code=400, failure_reason="billing")
    assert not any(refused(status_code=status) for status in (500, 502, 503, 504, 529, 400, "not a number"))
    assert not any(refused(status_code=400, failure_reason=reason) for reason in AMBIGUOUS_400_FAILURE_REASONS)
    assert provider_refusal_from_block(None) is None


# ---------------------------------------------------------------------------
# the reset, in the three shapes providers actually send
# ---------------------------------------------------------------------------
def test_resets_in_seconds_reads_an_epoch():
    now = 1_789_000_000.0
    refusal = ProviderRefusal(429, reset_at=now + 10_800)
    assert refusal.resets_in_seconds(now=now) == 10_800


def test_resets_in_seconds_reads_a_bare_duration():
    """``x-ratelimit-reset`` is forwarded verbatim and providers send it both
    ways. 10^9 seconds is 31 years as a duration and 2001 as an epoch, so the
    two are separable without guessing."""

    assert ProviderRefusal(429, reset_at=3600).resets_in_seconds(now=1_789_000_000.0) == 3600


def test_resets_in_seconds_reads_an_iso_timestamp():
    now = 1_789_000_000.0
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now + 600))
    assert ProviderRefusal(429, reset_at=stamp).resets_in_seconds(now=now) == 600


@pytest.mark.parametrize(
    "reset_at",
    [None, "", "soon", True, 1_789_000_000.0 - 60],
)
def test_an_unreadable_or_past_reset_is_absence(reset_at):
    """A zero here would render as "it resets in about 0 h" — a sentence
    nobody said."""

    refusal = ProviderRefusal(429, reset_at=reset_at)
    assert refusal.resets_in_seconds(now=1_789_000_000.0) is None
    assert "resets_in_seconds" not in refusal.as_dict(now=1_789_000_000.0)


def test_the_reset_positive_control_projects_differently():
    """POSITIVE CONTROL for the block: the same refusal, one field changed, and
    the wire block MUST differ."""

    now = 1_789_000_000.0
    without = ProviderRefusal(429, reason="usage_limit_reached")
    with_reset = ProviderRefusal(429, reason="usage_limit_reached", reset_at=now + 10_800)

    assert "resets_in_seconds" not in without.as_dict(now=now)
    assert with_reset.as_dict(now=now)["resets_in_seconds"] == 10_800


def test_absent_stays_absent_in_the_wire_block():
    assert ProviderRefusal(401).as_dict() == {"status_code": 401}

