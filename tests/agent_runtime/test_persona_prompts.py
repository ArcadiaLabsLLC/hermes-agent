def test_mission_chat_recall_tools_name_the_tool_call_route():
    """RT-MISSION-CHAT-PROMPT-NAMES-SESSION-SEARCH-AS-DIRECT: the recall tools the operative rules
    name (`session_search`, `agent_chat_open`, `agent_chat_threads`) are deferred behind tool_search
    by default, so the rules say to reach them through `tool_call`, not by the bare name."""
    from agent_runtime.turn_context import mission_chat_operative_rules
    from tools.deferral import ToolSearchConfig, is_deferrable_tool_name
    import tools.session_search_tool

    cfg = ToolSearchConfig.from_raw(None)
    assert is_deferrable_tool_name("session_search", cfg.effective_defer_tools, config=cfg), (
        "session_search is no longer deferred by default; the sentence may be stale")
    rules = mission_chat_operative_rules()
    recall = rules[rules.index("search past sessions (`session_search`)"):]
    recall = recall[:recall.index("\n")]
    assert "call it through `tool_call`, never by its bare name" in recall, recall
