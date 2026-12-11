"""The full descriptions ``tool_describe`` serves for the fork tools whose wire text is a brief.

The wire collapses every tool to one line (``agent_runtime.chat_tools.downstream_schema``) while the registry
keeps its live text, so a tool with no row here returns None and ``tool_describe`` serves the registry schema.
A row here wins over the registry: each is a fork tool whose registration ships a brief, and the row is the
full documentation behind it (``skill_view`` has both a row and a hand-written wire line). Parameters are
never duplicated here: ``tool_describe`` reads the live ``parameters`` off the registry schema.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Optional

__layer__ = "models"

FULL_TOOL_DESCRIPTIONS: Mapping[str, str] = MappingProxyType({
    'agent_chat_send': (
        "Send a chat message to ANOTHER Harness persona (agent-to-agent chat). Use this when the operator asks you to brief, prompt, deploy, hand off to, or check in with another agent conversationally. The message lands in that persona's own Mission Control chat session. This is conversational only and does not create tracked work. Prefer the persona id (e.g. neko_supervisor, dev, backend_dev, qa), which reaches that persona's canonical primary instance. When a persona runs MORE THAN ONE live instance, pass the specific @personainst_* handle from your Runtime Situation HUD to reach THAT instance exactly. Display names are not accepted.\n\nThread control — threads are TASK-SCOPED (V3, 2026-07-27):\n- OMIT session_id → under the default `new_per_dispatch` policy this MINTS a fresh thread scoped to this task.\n- session_id=<id> → continue THAT exact thread.\n- new_session=false → continue the target's CURRENT default thread.\n- new_session=true → force a fresh thread where the policy would not have opened one. Passing new_session=true together with session_id is contradictory and refused.\n\n\nEvery request is sent at once (2026-12-04):\n- The call returns immediately with a `dispatch_id`; their turn runs on their own serve on its own budget (default 30 min, `agent_runtime.mission_chat.dispatch_max_seconds`), and their answer is delivered to you later as a NEW message in this conversation, once you are idle. The reply is NOT in this result, so carry on and do not re-send because you did not see one.\n- `notify_operator=true` - the delivered turn will instruct you to tell the operator what came back.\n- `agent_chat_dispatches` lists your in-flight and recent dispatches."
        # h-prompt S4: the operative rules' threading bullets, served here on describe.
        "\n\nAnswering a teammate's clarifying question: send your choice back with `agent_chat_send` carrying the `clarify_token` from their `clarify_request` - it lands in the thread the question was asked in, so `session_id` need not be right (the `session_id` their delivered reply named also works). Never send that answer with neither: a send with no clarify_token and no session_id opens a NEW thread and they lose the question's context.\n\nAddressing: teammates on your level are the @personainst_* handles in your Runtime Situation HUD. When a persona runs more than one instance, a bare persona id is refused (`ambiguous_target`) with the candidate handles - address the exact instance. Name the agent in `target`: on this machine a persona id or handle; an agent on a paired machine only by the `address` its `agent_chat_threads(machine=…)` row carries (a bare name never leaves this machine). Continue an exchange (their question, an in-task follow-up, a correction) by passing the `session_id` their delivered reply named; optionally pass a short `title` to name a new thread after the task. To recall earlier work search past sessions (`session_search`) or read a thread with `agent_chat_open` rather than keeping an unrelated thread alive; `agent_chat_threads` lists your threads."
    ),
    'agent_chat_open': (
        "Review the recent message tail of a chat thread with ONE teammate before continuing it — 'what did we last say to each other?', or 'what did that dispatched task actually say?'. Returns the newest messages (role, text, timestamp) of that teammate's CURRENT default thread (threads are task-scoped, so that is the most recently established one), or of a specific session_id you pass (which must belong to that teammate's chat lane — this is not a transcript browser, foreign sessions are refused); name the session_id when you mean an earlier task's thread. Read-only, never creates a session: if you have never chatted with the target, it says so. Prefer the persona id (e.g. dev, qa, neko_supervisor) to review the canonical primary instance's thread; pass a personainst_* handle to review a SPECIFIC instance's thread when a persona runs several. Pair with agent_chat_threads (to find your threads) and agent_chat_send (to reply)."
    ),
    'agent_chat_threads': (
        "List your agent-to-agent chat threads with the teammates on your level (the personas agent_chat_send can reach — the same @personainst_* handles shown in your Runtime Situation HUD). For each teammate: persona id, display name, canonical personainst_* handle, and their CURRENT default thread's session id + title + last activity + message count when one exists. Threads are task-scoped, so that default is the most recently established thread with that teammate, not a stable per-pair thread. A teammate you have never chatted with is listed honestly with no thread yet (no session is created just to answer this). Read-only. Use this to see who you can talk to and which conversations already exist before deciding whether to continue one (agent_chat_send carrying that session_id — an omitted session opens a fresh task thread instead) or review one first (agent_chat_open)."
    ),
    'board_card_add': (
        "Add a planning CARD to the Mission Board (a kanban board scoped to the workspace). Use this to track follow-up work worth remembering. A card is planning state only and never starts tracked work. The card lands in the board's Queued column and is attributed to you. Optional, advisory: only add a card when it is genuinely useful."
    ),
    'skill_view': (
        "Skills allow for loading information about specific tasks and workflows, as well as scripts and templates. Load a skill's full content or access its linked files (references, templates, scripts). First call returns SKILL.md content plus a 'linked_files' dict showing available references/templates/scripts. To access those, call again with file_path parameter."
    ),
    'board_cards': (
        'List the active cards on the Mission Board for the current workspace (or an explicit board_id): title, column, and priority. Read-only. Use it to check what is already tracked before adding a card.'
    ),
    'skill_search': (
        'Search installed skills and the Hermes Skills Hub by query without loading full SKILL.md bodies. Returns compact identifiers/descriptions only; use skill_view for installed matches or hermes skills install for external matches.'
    ),
    'skills_list': (
        'List available skills (name + description). Use skill_search(query) to find matching skills or skill_view(name) to load full content.'
    ),
})


def full_tool_description(name: str) -> Optional[str]:
    """The full description of ``name``, or None when the registry's own text is the full one."""
    return FULL_TOOL_DESCRIPTIONS.get(name)


__all__ = ["FULL_TOOL_DESCRIPTIONS", "full_tool_description"]
