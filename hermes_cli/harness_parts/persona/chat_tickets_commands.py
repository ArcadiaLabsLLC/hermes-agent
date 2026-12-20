"""Delivery repair verbs: turn resolve, audit.

Separate because these act on a turn after the fact, never start one.
"""

from __future__ import annotations

from agent_runtime.vocabulary import emit_json

__layer__ = "lanes"
__all__ = [
    "_cmd_mission_chat_audit",
    "_cmd_mission_chat_turn_resolve",
]


def _cmd_mission_chat_turn_resolve(args) -> int:
    """The argv door; the decision is ``agent_runtime.chats.live_log.chat_verbs.turn_resolve``."""
    from agent_runtime.chats import resolve_chat_turn

    data = resolve_chat_turn(
        session_id=getattr(args, "session_id", None),
        client_message_id=getattr(args, "client_message_id", None),
        **({"turn_id": args.turn_id} if getattr(args, "turn_id", None) is not None else {}),
        action=getattr(args, "action", None),
        persona_instance_id=getattr(args, "persona_instance_id", None),
        reason=getattr(args, "reason", None),
    )
    if "resolution" not in data:
        print(emit_json(data) if args.json else data["error"])
        return 2
    print(emit_json(data) if args.json else data["next_expected"])
    return 0 if data["ok"] else 2


def _cmd_mission_chat_audit(args) -> int:
    """The argv door; the read is ``agent_runtime.chats.live_log.chat_verbs.turn_audit``."""
    from agent_runtime.chats import turn_audit

    data = turn_audit(
        persona_instance_id=getattr(args, "persona_instance_id", None),
        session_id=getattr(args, "session_id", None),
        turn_id=getattr(args, "turn_id", None),
        limit=getattr(args, "limit", None),
    )
    if not data["ok"]:
        print(emit_json(data) if args.json else data["error"])
        return 2
    if args.json:
        print(emit_json(data))
        return 0
    ns = data["namespace"]
    print(f"namespace {ns['kind']} {ns['id']} on {ns['machine']['install_id'] or ns['machine']['state']}"
          f" ({ns['store_root']}) — {data['count']} of {data['total']} turn(s)")
    for turn in data["turns"]:
        usage = turn["usage"] or {}
        print(f"{turn['started_at'] or '?'} {turn['turn_id']} {turn['state']} "
              f"wall={turn['wall_seconds']}s tools={len(turn['tool_calls'])} "
              f"model={usage.get('model') or '?'} in={usage.get('input_tokens')} out={usage.get('output_tokens')}")
        for call in turn["tool_calls"]:
            flag = " TIMED OUT" if call["timed_out"] else ""
            print(f"  {call['name']} exit={call['exit_code']} {call['duration_ms']}ms{flag} {call['command'] or call['args'] or ''}"[:240])
        for key in ("files_written", "worktrees", "branches", "commits"):
            for row in turn[key]:
                print(f"  {key}: {row}"[:240])
    return 0
