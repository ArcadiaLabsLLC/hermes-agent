"""Honored parameter discovery for the operator conversation family.

Manifest pins: tests/agent_runtime/test_serve_rpc_office.py and
test_serve_rpc_office_upsert.py.
Regenerate tests/agent_runtime/serve_rpc_manifest.expected.json with its producer.
"""
from types import MappingProxyType

from agent_runtime.subagents.model import REQUIRED_PARAMS

__layer__ = "models"

#: The identity params of a ``runtime.operator.conversation.*`` method.
OPERATOR_IDENTITY_PARAMS = ("install_id", "workspace_id", "persona_id", "persona_instance_id", "session_id", "client_scope")
SKILLS_OPERATIONS = ("list", "detail", "history")

#: ``runtime.operator.conversation.skills``: one verb, ``operation`` one of :data:`SKILLS_OPERATIONS`.
METHOD_PARAMS = MappingProxyType({
    **{"runtime.operator.conversation.subagents." + operation:
           (*OPERATOR_IDENTITY_PARAMS, *(required or ("expected_generation",)))
       for operation, required in REQUIRED_PARAMS.items()},
    "runtime.operator.conversation.skills": (
        *OPERATOR_IDENTITY_PARAMS, "operation", "skill_id"),
})
