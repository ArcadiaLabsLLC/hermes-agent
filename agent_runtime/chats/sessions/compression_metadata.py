"""Keep persona ownership across native compression rotations."""

__layer__ = "policy"


#: The root's keys a compression child carries. ``client_scope`` is the chat's account, stamped at
#: mint: a child without it would read as untagged, open to every account
#: (``conversation_owner.require_session_owner``; row
#: ``RT-PKG-A-COMPRESSED-CHATS-CONTINUATION-CARRIES-ITS-ACCOUNT``).
CHILD_INHERITED_KEYS = ("client_scope", "lens_monitor_id", "peer_install_id", "mission_chat_root_id", "persona_instance_id", "source",
                        "story")


def child_model_config(agent):
    config = agent._session_init_model_config
    root_id = getattr(agent, "_persona_chat_root_session_id", None)
    if not root_id:
        return config
    from agent_runtime.upstream_doors import agent_session_store

    try:
        record = agent_session_store(agent).sessions.get(root_id)
        metadata = dict(record.model_config) if record is not None else {}
    except Exception:
        metadata = {}
    return {
        **(config or {}),
        # MUTATION: drop "client_scope" from CHILD_INHERITED_KEYS and test_chat_owner_reach's compressed
        # child reads as untagged, red.
        **{key: metadata[key] for key in CHILD_INHERITED_KEYS if metadata.get(key) is not None},
    }
