# Workspace recall on an operator turn

On December 9, 2026, three isolated Hermes workers ran `GPTPersonaRuntime.mission_chat_reply` on Windows. A scripted HTTP provider issued `session_search` calls and recorded the replies sent back to the model. Each worker used a fresh synthetic profile and two workspaces with matching chats. The query `pineapple` also matched an older local chat and the active local chat.

| Instance recall | Workspace chat sharing | Discover results | Link to the instance’s workspace | Link to the other workspace |
| --- | --- | --- | --- | --- |
| On | On | `own_old`, then `chat_s` attributed to Alice | Opened `the pineapple deploy runbook` | Refused |
| Off | On | `own_old` | Refused | Refused |
| On | Off | `own_old` | Refused | Refused |

The baseline enabled turn returned only `own_old`. Replacing only the shared persistence handle with the inherited local handle made discovery return `own_old`, `own_old`, `cur`. Restoring the shared read-only handle produced the matrix above. The foreign chat body stayed absent from every recorded tool reply.

The [executable check](../../../tests/agent_runtime/test_workspace_chat_recall.py) runs through the operator gateway and the worker’s inline tool executor. The provider endpoint is a loopback fixture.
