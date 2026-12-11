"""Which paired install a ref names: ``gateway_targets.resolve_install_ref``, the one peer-edge matcher.

Ids outrank names, an ambiguous name refuses with both ids, and an unusable edge refuses with its own reason.
"""

from __future__ import annotations

import pytest

from agent_runtime.devices import gateway_targets as gt
from agent_runtime.devices.gateway_peers import record_peer, revoke_peer
from agent_runtime.devices.gateway_peers.models import REASON_PEER_REVOKED


# ── resolution against peers.json ────────────────────────────────────────────


def _pair(root, *, install_id: str, name: str) -> None:
    outcome = record_peer(
        root,
        peer_install_id=install_id,
        secret="a" * 64,
        display_name=name,
        endpoints=[{"host": "127.0.0.1", "port": 9000}], machine_id="mach_far0001"
    )
    assert getattr(outcome, "peer_install_id", None) == install_id


def test_an_unknown_install_refuses_and_names_what_is_paired(tmp_path):
    _pair(tmp_path, install_id="install-b", name="workstation")
    refusal = gt.resolve_install_ref(tmp_path, "laptop")
    assert isinstance(refusal, gt.TargetRefusal)
    assert refusal.reason == gt.REASON_UNKNOWN_INSTALL
    assert "workstation" in refusal.message


def test_no_peers_at_all_points_at_the_ceremony(tmp_path):
    refusal = gt.resolve_install_ref(tmp_path, "laptop")
    assert refusal.reason == gt.REASON_UNKNOWN_INSTALL
    assert "gateway peers pair" in refusal.message


def test_a_display_name_resolves_to_its_row(tmp_path):
    _pair(tmp_path, install_id="install-b", name="workstation")
    resolved = gt.resolve_install_ref(tmp_path, "WorkStation")
    assert not isinstance(resolved, gt.TargetRefusal)
    assert resolved.peer_install_id == "install-b"
    assert resolved.display_name == "workstation"


def test_an_install_id_resolves_too_and_outranks_a_colliding_name(tmp_path):
    """The id is the discriminator. A row whose DISPLAY NAME happens to equal
    another row's id must not be able to shadow it."""

    _pair(tmp_path, install_id="install-b", name="workstation")
    _pair(tmp_path, install_id="install-c", name="install-b")
    resolved = gt.resolve_install_ref(tmp_path, "install-b")
    assert not isinstance(resolved, gt.TargetRefusal)
    assert resolved.peer_install_id == "install-b"


def test_two_installs_with_one_name_refuse_with_both_ids(tmp_path):
    """Stage 6's field note #4 as a test: `display_name` defaults to the
    hostname, so two roots on one machine really do collide."""

    _pair(tmp_path, install_id="install-b", name="DESKTOP-QJ7DDV2")
    _pair(tmp_path, install_id="install-c", name="DESKTOP-QJ7DDV2")
    refusal = gt.resolve_install_ref(tmp_path, "DESKTOP-QJ7DDV2")
    assert isinstance(refusal, gt.TargetRefusal)
    assert refusal.reason == gt.REASON_AMBIGUOUS_INSTALL
    assert refusal.candidates == ("install-b", "install-c")


def test_a_revoked_edge_refuses_with_its_own_reason(tmp_path):
    _pair(tmp_path, install_id="install-b", name="workstation")
    assert revoke_peer(tmp_path, "install-b").revoked is True
    refusal = gt.resolve_install_ref(tmp_path, "workstation")
    assert isinstance(refusal, gt.TargetRefusal)
    # NOT `unknown_peer_install`: an operator acts differently on the two.
    assert refusal.reason == REASON_PEER_REVOKED
    assert "install-b" in refusal.message


def test_a_revoked_row_is_not_offered_as_a_hint(tmp_path):
    _pair(tmp_path, install_id="install-b", name="workstation")
    revoke_peer(tmp_path, "install-b")
    refusal = gt.resolve_install_ref(tmp_path, "laptop")
    assert refusal.reason == gt.REASON_UNKNOWN_INSTALL
    assert "workstation" not in refusal.message


# ── S2 / S2c: the three ways an edge is dead, and one predicate ──────────────


def test_an_expired_row_refuses_with_peer_expired_and_a_revoked_you_row_with_its_own_reason(
    tmp_path,
):
    """Three reasons where there used to be one, because an operator acts
    differently on each: a revoked edge is a ceremony to re-run at both
    machines, an expired one is a credential to renew, and ``peer_revoked_you``
    is the FAR operator's decision — which no amount of work at this machine
    will fix. Before the announce edge existed, the third was indistinguishable
    from the far install being down."""

    from agent_runtime.devices.gateway_peers import apply_peer_announce, record_peer, revoke_peer
    from agent_runtime.devices.gateway_peers.models import (
        REASON_PEER_EXPIRED,
        REASON_PEER_REVOKED,
        REASON_PEER_REVOKED_YOU,
    )
    from agent_runtime.devices.gateway_targets import TargetRefusal, resolve_install_ref

    record_peer(tmp_path, peer_install_id="inst_gone", secret="a" * 64, display_name="gone", machine_id="mach_far0001")
    record_peer(
        tmp_path,
        peer_install_id="inst_old",
        secret="b" * 64,
        display_name="old",
        expires_at="2000-01-01T00:00:00+00:00", machine_id="mach_far0001"
    )
    record_peer(tmp_path, peer_install_id="inst_cut", secret="c" * 64, display_name="cut", machine_id="mach_far0001")
    revoke_peer(tmp_path, "inst_gone")
    apply_peer_announce(tmp_path, "inst_cut", {"revoked_you": True})

    for name, reason in (
        ("gone", REASON_PEER_REVOKED),
        ("old", REASON_PEER_EXPIRED),
        ("cut", REASON_PEER_REVOKED_YOU),
    ):
        refusal = resolve_install_ref(tmp_path, name)
        assert isinstance(refusal, TargetRefusal), name
        assert refusal.reason == reason, name


def test_the_hint_lists_usable_refs_only(tmp_path):
    """A suggestion the runtime prints must be one it would then accept. Listing
    a revoked name — or an ambiguous one — would hand an operator a spelling
    that fails for a second reason after they retype it."""

    from agent_runtime.devices.gateway_peers import record_peer, revoke_peer
    from agent_runtime.devices.gateway_targets import resolve_install_ref

    record_peer(tmp_path, peer_install_id="inst_live", secret="a" * 64, display_name="mac", machine_id="mach_far0001")
    record_peer(tmp_path, peer_install_id="inst_dead", secret="b" * 64, display_name="old", machine_id="mach_far0001")
    record_peer(tmp_path, peer_install_id="inst_dup1", secret="c" * 64, display_name="twin", machine_id="mach_far0001")
    record_peer(tmp_path, peer_install_id="inst_dup2", secret="d" * 64, display_name="twin", machine_id="mach_far0001")
    revoke_peer(tmp_path, "inst_dead")

    refusal = resolve_install_ref(tmp_path, "nobody")

    assert "mac" in refusal.message
    assert "old" not in refusal.message
    # The duplicated NAME is not offered; the two ids that would actually
    # resolve are.
    assert "twin" not in refusal.message
    assert "inst_dup1" in refusal.message and "inst_dup2" in refusal.message


def test_the_predicate_is_byte_identical_between_the_resolver_and_the_directory(
    tmp_path,
):
    """ONE predicate, three readers (R-S2-16). Before it, the resolver checked
    ``revoked``, the HUD listed everything and a tool would have invented a
    third rule — so an operator could see a peer in one place and be refused it
    in another with no way to tell which was right.

    Asserted both ways round: every usable id resolves, and every paired id that
    is NOT usable refuses.
    """

    from agent_runtime.devices.gateway_peers import (
        apply_peer_announce,
        list_peers,
        record_peer,
        revoke_peer,
        usable_peers,
    )
    from agent_runtime.devices.gateway_targets import TargetRefusal, resolve_install_ref

    record_peer(tmp_path, peer_install_id="inst_live", secret="a" * 64, display_name="mac", machine_id="mach_far0001")
    record_peer(tmp_path, peer_install_id="inst_dead", secret="b" * 64, display_name="old", machine_id="mach_far0001")
    record_peer(
        tmp_path,
        peer_install_id="inst_old",
        secret="c" * 64,
        display_name="lapsed",
        expires_at="2000-01-01T00:00:00+00:00", machine_id="mach_far0001"
    )
    record_peer(tmp_path, peer_install_id="inst_cut", secret="d" * 64, display_name="cut", machine_id="mach_far0001")
    revoke_peer(tmp_path, "inst_dead")
    apply_peer_announce(tmp_path, "inst_cut", {"revoked_you": True})

    usable_ids = [peer.record.peer_install_id for peer in usable_peers(tmp_path)]
    assert usable_ids == ["inst_live"]

    for record in list_peers(tmp_path):
        outcome = resolve_install_ref(tmp_path, record.peer_install_id)
        if record.peer_install_id in usable_ids:
            assert outcome.peer_install_id == record.peer_install_id
        else:
            assert isinstance(outcome, TargetRefusal), record.peer_install_id


def test_a_machine_id_names_its_edge_too(tmp_path):
    """The address's ``machine:`` segment is the pairing's bound machine id, so the route reads the same row."""

    record_peer(tmp_path, peer_install_id="inst_live", secret="a" * 64, display_name="mac", machine_id="mach_far0001")

    for ref in ("mac", "inst_live", "mach_far0001"):
        assert gt.resolve_install_ref(tmp_path, ref).peer_install_id == "inst_live"
