---
type: queue-archive
queue: runtime-queue.md
program: mission-control
month: 2027-01
---

Closed rows of `runtime-queue.md` for 2027-01; appended by the close commits, never edited.

- **`RT-A-LIMITED-CHAT-STAYS-LIMITED` — A chat you limited stays limited, also when its settings file is damaged and in a branch of it** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` · feature: chat-tools · touches: chat-tools, chat-undo, chat-verbs, mcp · kind: defect · mandate: owner 2027-01-02, "Put prep first" and "an audit that makes sure we are building on a clean and scalable foundation" · run 2027-01-02 at 778052374ae in a throwaway home, twice independently: with `tool_permissions.json` damaged, two Look only chats read as `unbounded`, and the next save kept one chat of three · read by two readers, not run: `_apply_native` in `agent_runtime/chat_undo/operator_history.py` copies neither level nor approvals to a branch · read: `_save_level` in `agent_runtime/chat_verbs/chat_level.py` saves a level it does not know as `unbounded`, and about a dozen places ask which mode a chat has · do: only a missing file is an empty one; one function says which tools a mode allows; an unknown mode or level is refused; a branch takes level and approvals along · done when: a damaged file leaves each chat limited and is not written over, a branch of a limited chat is limited at its first turn, and every mode is asked for at every place · audit: `EterniaLauncher/docs/mission_control/planned/AI_IDENTITY_FOUNDATION_AUDIT_2027-01-02.md`, F1, F2 and F7 · lane: `EterniaLauncher/docs/mission_control/planned/AI_IDENTITY_MODULE_STAGES_2027-01-02.md`, Part I, P1 · size: S, about +150, estimated · DONE 2027-01-02 bf601f19437 · result: a damaged settings file is read as Look only and never written over; a branch takes the limits along before its first turn; seen live 2027-01-02: the branch refused the same command before and after a restart
