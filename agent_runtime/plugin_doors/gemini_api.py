"""``plugins/model-providers/gemini-api``'s door: the client, the history and the refusals of Google's OpenAI-style
address (``agent_runtime.provider_connections.gemini_wire``). Published in ``hermes_cli/data/plugin_api_fork.json``.
"""

from __future__ import annotations

from agent_runtime.provider_connections import classify_gemini_refusal, gemini_api_client, sign_unsigned_tool_calls

__layer__ = "wiring"
__all__ = ["classify_gemini_refusal", "gemini_api_client", "sign_unsigned_tool_calls"]
