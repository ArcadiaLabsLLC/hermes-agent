"""Keep persona ownership across native compression rotations."""

__layer__ = "policy"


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
        **{key: metadata[key] for key in ("mission_chat_root_id", "persona_instance_id", "source")
           if metadata.get(key) is not None},
    }
