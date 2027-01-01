"""The names and parameter keys of the chat lists' calls, for the serve's greeting: reading them loads no history.

A client tells by them an honoured ``persona_instance_id`` / ``persona_id`` filter from a runtime that would ignore it.
Pinned by ``tests/agent_runtime/serve_rpc_manifest.expected.json``.
"""

__layer__ = "lanes"

CONVERSATION_LIST_METHOD = "runtime.operator.conversation.list"
CONVERSATION_LIST_METHOD_PARAMS = (
    "all_accounts", "archived_only", "before", "client_scope", "include_archived", "install_id", "limit", "persona_id",
    "persona_instance_id", "query",
)
MISSION_PARAMS = ("client_scope", "cursor", "expected_item_revision", "install_id", "limit",
                  "mission_id", "mode", "workspace_id")
