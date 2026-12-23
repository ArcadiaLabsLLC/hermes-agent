"""Fork-owned tests moved out of ``tests/gateway/relay/test_contract_doc_conformance.py`` (seam Stage 5).

Same names, same bodies. Upstream purged that file (aedc6ccc3a, "purge
low-value tests"), so the helpers these tests read now live here.
"""

from __future__ import annotations


from gateway.session import SessionSource

def _session_source_wire_keys() -> set[str]:
    """Keys ``SessionSource.to_dict()`` can emit, from a maximally-populated source."""
    from gateway.config import Platform

    src = SessionSource(
        platform=Platform.DISCORD,
        chat_id="c",
        chat_name="n",
        chat_type="channel",
        user_id="u",
        user_name="un",
        thread_id="t",
        chat_topic="topic",
        user_id_alt="ua",
        chat_id_alt="ca",
        guild_id="g",
        parent_chat_id="p",
        message_id="m",
    )
    return set(src.to_dict().keys())


def test_internal_only_session_fields_stay_off_the_wire():
    """Guard the inverse: fields deliberately NOT serialized must not leak.

    ``is_bot`` is an internal author-classification flag. ``role_authorized``
    and ``delivered_via_upstream_relay`` are trust signals stamped LOCALLY —
    ``delivered_via_upstream_relay`` in particular is what authz keys the
    upstream-trust decision off, so if it ever became a wire key a peer could
    forge it. If serializing any of these is intentional, it must be a
    deliberate, documented, cross-repo change — not a silent one.
    """
    leaked = sorted(
        {"is_bot", "role_authorized", "delivered_via_upstream_relay"}
        & _session_source_wire_keys()
    )
    assert not leaked, (
        f"Fields now serialized by SessionSource.to_dict() that must not be: "
        f"{leaked}. These are internal/trust-local. If a wire key is genuinely "
        f"intended, add it to docs/relay-connector-contract.md §3 and the "
        f"connector's SessionSource interface, then update this guard."
    )
