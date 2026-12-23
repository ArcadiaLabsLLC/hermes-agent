"""Volatility is declared ONCE per HUD field, and both consumers derive from it.

The HUD has a hashed BODY and an always-emitted volatile TAIL, and which lane a
fact rides is a contract (``turn_budget`` would re-snapshot the whole stable
block every turn; ``capability`` would go stale behind a cached ``unchanged``
delivery). The predecessor of :data:`HUD_FIELDS` was a ``_VOLATILE_HUD_KEYS``
frozenset read by the revision hash, plus a hand-written promise in the body
renderer's docstring that it would never touch those keys — declaration in one
place, enforcement in none.

These tests pin the replacement: one :class:`HudField` row per key carries
``volatile``, and BOTH the hash and the body renderer read
:func:`stable_hud_fields`. A volatile fact is therefore not merely "not rendered
into the body by convention" — it is absent from the dict the body renderer
reads.
"""

from __future__ import annotations


import pytest

from agent_runtime.console import (
    HUD_FIELDS,
    render_situational_hud_block,
    situational_hud_revision,
    stable_hud_fields,
)

_VOLATILE = frozenset(field.key for field in HUD_FIELDS if field.volatile)


# ── the declaration ─────────────────────────────────────────────────────────


# ── both consumers derive from the one declaration ──────────────────────────


@pytest.mark.parametrize("key", sorted(_VOLATILE))
def test_a_volatile_field_never_moves_the_revision(key):
    base = {"preview": True, "lane": {"role": "dev"}}
    assert situational_hud_revision(base) == situational_hud_revision(
        {**base, key: {"changes": "every turn"}}
    )


@pytest.mark.parametrize("key", sorted(_VOLATILE))
def test_a_volatile_field_is_absent_from_the_dict_the_body_renderer_reads(key):
    """Structural, not conventional. The body renderer receives
    ``stable_hud_fields(hud)``, so it CANNOT render a volatile field even if a
    later edit reaches for one by name."""

    hud = {"preview": True, "lane": {"role": "dev"}, key: {"secret": "volatile"}}
    assert key not in stable_hud_fields(hud)
    assert "volatile" not in render_situational_hud_block(hud)


def test_a_stable_field_does_move_the_revision_and_does_reach_the_body():
    """The other half of the contract: stable facts are hashed AND rendered, so
    a changed picture really does re-snapshot."""

    base = {"preview": True, "scope": {"realm": "default", "workspace": "alpha"}}
    moved = {"preview": True, "scope": {"realm": "default", "workspace": "beta"}}
    assert situational_hud_revision(base) != situational_hud_revision(moved)
    assert "beta" in render_situational_hud_block(moved)


def test_a_hud_carrying_only_volatile_fields_is_unavailable_on_both_lanes():
    """The revision and the body agree on the degenerate case.

    A HUD with nothing stable to say hashes to ``hud_unavailable`` (delivery
    drops the body entirely), so rendering a body for it would produce content
    no delivery would ever carry.
    """

    volatile_only = {key: {"x": 1} for key in _VOLATILE}
    assert situational_hud_revision(volatile_only) == "hud_unavailable"
    assert render_situational_hud_block(volatile_only) == ""
