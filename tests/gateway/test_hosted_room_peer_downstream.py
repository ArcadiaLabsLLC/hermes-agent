"""A room grant nobody signed, or that ran out, opens nothing.

Upstream's test of this swaps the token's last letter for ``A``. A signature that ends in ``A`` already, as it does
with this fork's tool policy, is then unchanged; and a last letter carries two bits that count for nothing.
"""

import pytest

from gateway.hosted_room_peer import HostedRoomGrantError, issue_room_grant, verify_room_grant
from tests.gateway.test_hosted_room_peer import SECRET, _dispatch


def test_a_grant_changed_expired_or_for_another_thing_is_refused():
    """KILLING MUTATION (seen red): drop the ``compare_digest`` check in ``decode_room_grant``."""
    dispatch = _dispatch()
    scope = {name: getattr(dispatch, name) for name in (
        "room_id", "home_install_id", "authority_gateway_id", "authority_epoch", "member_id", "target_install_id",
        "target_profile", "execution_policy_digest")}
    token = issue_room_grant(SECRET, grant_id="grant-1", permissions=("status",), issued_at=100, ttl_seconds=10,
                             status_expires_at=120, **scope)
    payload, signature = token.split(".")
    other = "B" if signature[0] == "A" else "A"

    assert verify_room_grant(SECRET, token, dispatch, permission="status", now=105)["grant_id"] == "grant-1"
    for changed, secret in ((f"{payload}.{other}{signature[1:]}", SECRET), (token, b"t" * 32)):
        with pytest.raises(HostedRoomGrantError, match="signature"):
            verify_room_grant(secret, changed, dispatch, permission="status", now=105)
    with pytest.raises(HostedRoomGrantError, match="allow"):
        verify_room_grant(SECRET, token, dispatch, now=105)
    with pytest.raises(HostedRoomGrantError, match="expired"):
        verify_room_grant(SECRET, token, dispatch, permission="status", now=100 + 30 * 24 * 60 * 60)
