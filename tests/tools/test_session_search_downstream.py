"""What recall never shows of a chat."""


def test_persona_chat_scratch_rides_an_upstream_hidden_source():
    """The persona chat's raw scratch lineage must never be recall-reachable; it uses
    upstream's hidden ``tool`` source rather than a fork entry in the hidden list."""
    from agent_runtime.vocabulary import PERSONA_CHAT_SCRATCH_SOURCE
    from tools.session_search_tool import _HIDDEN_SESSION_SOURCES

    assert PERSONA_CHAT_SCRATCH_SOURCE in _HIDDEN_SESSION_SOURCES
