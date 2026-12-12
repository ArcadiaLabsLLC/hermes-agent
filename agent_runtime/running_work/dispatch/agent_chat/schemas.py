"""The six ``agent_chat_*`` tool schemas and the relay's message limit (a TABLE module: exempt from the 100-line floor)."""

from __future__ import annotations



__layer__ = "models"


_MESSAGE_LIMIT = 12000

AGENT_CHAT_SEND_SCHEMA = {
    "name": "agent_chat_send",
    "description": (
        "Send a conversational message to ANOTHER agent. Use this when the operator asks you to brief, prompt, deploy, hand off to, or check in with another agent conversationally. The message lands in that persona's own Mission Control chat session. This is conversational only and does not create tracked work. Prefer the persona id (e.g. neko_supervisor, dev, backend_dev, qa), which reaches that persona's canonical primary instance. When a persona runs MORE THAN ONE live instance, pass the specific @personainst_* handle from your Runtime Situation HUD to reach THAT instance exactly. Display names are not accepted.\n\n"
        "Thread control — threads are TASK-SCOPED (V3, 2026-07-27):\n- OMIT session_id → under the default `new_per_dispatch` policy this MINTS a fresh thread scoped to this task.\n- session_id=<id> → continue THAT exact thread.\n- new_session=false → continue the target's CURRENT default thread.\n- new_session=true → force a fresh thread where the policy would not have opened one. Passing new_session=true together with session_id is contradictory and refused.\n\n"
        "\nEvery request is sent at once (2026-12-04):\n- The call returns immediately with a `dispatch_id`; their turn runs on their own serve on its own budget (default 30 min, `agent_runtime.mission_chat.dispatch_max_seconds`), and their answer is delivered to you later as a NEW message in this conversation, once you are idle. The reply is NOT in this result, so carry on and do not re-send because you did not see one.\n- `notify_operator=true` - the delivered turn will instruct you to tell the operator what came back.\n- `agent_chat_dispatches` lists your in-flight and recent dispatches.\n\n"
        "Answering a teammate's clarifying question: send your choice back with `agent_chat_send` carrying the `clarify_token` from their `clarify_request` - it lands in the thread the question was asked in, so `session_id` need not be right (the `session_id` their delivered reply named also works). Never send that answer with neither: a send with no clarify_token and no session_id opens a NEW thread and they lose the question's context.\n\n"
        "Addressing: teammates on your level are the @personainst_* handles in your Runtime Situation HUD. When a persona runs more than one instance, a bare persona id is refused (`ambiguous_target`) with the candidate handles - address the exact instance. Name the agent in `target`: on this machine a persona id or handle; an agent on a paired machine only by the `address` its `agent_chat_threads(machine=…)` row carries (a bare name never leaves this machine). Continue an exchange (their question, an in-task follow-up, a correction) by passing the `session_id` their delivered reply named; optionally pass a short `title` to name a new thread after the task. To recall earlier work search past sessions (`session_search`) or read a thread with `agent_chat_open` rather than keeping an unrelated thread alive; `agent_chat_threads` lists your threads."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "target": {
                "type": "string",
                "description": (
                    "The agent's address from agent_chat_threads, or here its persona id or handle. "
                    "An agent on a paired machine is reached only by its address; "
                    "a personainst_* handle targets that instance."
                ),
            },
            "message": {
                "type": "string",
                "description": (
                    "The message to deliver, written TO the target agent: the ask, relevant context, "
                    "and what they should come back with. Include who the request originates from."
                ),
            },
            "session_id": {
                "type": "string",
                "description": (
                    "Continue THIS exact thread — pass back the session_id a previous reply "
                    "returned to answer their clarifying question or send an in-task follow-up. "
                    "Omit when dispatching a new task. Cannot be combined with new_session=true."
                ),
            },
            "clarify_token": {
                "type": "string",
                "description": (
                    "Answering a teammate's clarifying question: pass back the clarify_token that "
                    "came inside their clarify_request. It puts your answer in the thread the "
                    "question was asked in, so you do not have to get session_id right. Omit for "
                    "anything else. Cannot be combined with new_session=true."
                ),
            },
            "new_session": {
                "type": "boolean",
                "description": (
                    "Omit this: a new task dispatch already gets its own fresh thread. Pass false to "
                    "continue the target's CURRENT default thread instead — that is the most "
                    "recently established one, not a stable per-pair thread, so name the session_id "
                    "when you mean a SPECIFIC conversation. Pass true to force a fresh thread where "
                    "the default would not. Cannot be combined with session_id."
                ),
            },
            "title": {
                "type": "string",
                "description": (
                    "Optional short name for the thread this dispatch opens (e.g. 'Flaky login "
                    "test triage'). Defaults to the opening words of your message. Ignored when "
                    "you continue an existing thread."
                ),
            },
            # No schema ``default``: a provider that materialises schema defaults would
            # send it on every call, and absent must stay distinguishable from stated.
            "max_seconds": {
                "type": "number",
                "description": "Wall budget for the target's reply turn. Omit for the default (30 min).",
            },
            "notify_operator": {
                "type": "boolean",
                "description": (
                    "Pass true when the operator is waiting on this result: the delivered turn "
                    "will instruct you to tell them what came back. Default false."
                ),
            },
        },
        "required": ["target", "message"],
    },
}


AGENT_CHAT_DISPATCHES_SCHEMA = {
    "name": "agent_chat_dispatches",
    "description": (
        "List the dispatches YOU sent with agent_chat_send. Shows who they went to, what you asked, whether they are still running or finished, and whether their answer has been delivered back to you yet. Bounded. Use it to check on long-running work without pestering the teammate. Disambiguator: this lists YOUR background dispatches; agent_chat_threads lists your threads; agent_chat_open reads one."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "limit": {
                "type": "integer",
                "description": "How many of your most recent dispatches to return. Default 10, clamped to 1..100.",
                "default": 10,
            },
            "state": {
                "type": "string",
                "description": (
                    "Optional filter: 'running' for only what is still in flight, 'done' for only "
                    "what has finished. Omit for both."
                ),
            },
            "cancel": {
                "type": "string",
                "description": "A running dispatch_id of yours to stop now (its unsent reply is lost).",
            },
        },
        "required": [],
    },
}


# --------------------------------------------------------------------------- #
# Read-only companions: list your threads / review a thread before continuing. #
#                                                                             #
# Both derive from EXISTING stores (persona-instance roster + persona-chat     #
# history / SessionDB read paths) — no new store, no new index, no mint. They  #
# resolve a target's DEFAULT thread through the SAME chokepoint the send lane  #
# uses (``resolve_default_chat_session_id_for_instance``), so what they list   #
# is exactly the thread an omitted-session ``agent_chat_send`` would continue. #
# --------------------------------------------------------------------------- #


AGENT_CHAT_THREADS_SCHEMA = {
    "name": "agent_chat_threads",
    "description": (
        "List your agent-to-agent chat threads with teammates on your level. They are the personas agent_chat_send can reach — the same @personainst_* handles shown in your Runtime Situation HUD. For each teammate: persona id, display name, canonical personainst_* handle, and their CURRENT default thread's session id + title + last activity + message count when one exists. Threads are task-scoped, so that default is the most recently established thread with that teammate, not a stable per-pair thread. A teammate you have never chatted with is listed honestly with no thread yet (no session is created just to answer this). Read-only. Use this to see who you can talk to and which conversations already exist before deciding whether to continue one (agent_chat_send carrying that session_id — an omitted session opens a fresh task thread instead) or review one first (agent_chat_open)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "persona_id": {
                "type": "string",
                "description": (
                    "Optional filter: a single persona id or personainst_* handle to list just that "
                    "teammate's thread. Omit to list your addressable teammates on this level — each "
                    "persona's deliberate placement, with the plumbing canonical row shown only when "
                    "the persona has no placement on your level."
                ),
            },
            "machine": {
                "type": "string",
                "description": (
                    "Optional: a paired machine's name or id (from agent_chat_installs); lists its "
                    "agents from the roster last fetched."
                ),
            },
        },
        "required": [],
    },
}


AGENT_CHAT_OPEN_SCHEMA = {
    "name": "agent_chat_open",
    "description": (
        "Review the recent message tail of a thread with ONE teammate. Read it before continuing a thread — 'what did we last say to each other?', or 'what did that dispatched task actually say?'. Returns the newest messages (role, text, timestamp) of that teammate's CURRENT default thread (threads are task-scoped, so that is the most recently established one), or of a specific session_id you pass (which must belong to that teammate's chat lane — this is not a transcript browser, foreign sessions are refused); name the session_id when you mean an earlier task's thread. Read-only, never creates a session: if you have never chatted with the target, it says so. Prefer the persona id (e.g. dev, qa, neko_supervisor) to review the canonical primary instance's thread; pass a personainst_* handle to review a SPECIFIC instance's thread when a persona runs several. Pair with agent_chat_threads (to find your threads) and agent_chat_send (to reply)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "persona_id": {
                "type": "string",
                "description": (
                    "Target teammate: a persona id (e.g. 'dev' — reaches the persona's deliberate "
                    "placement on your level, or the canonical channel when it has none) or a "
                    "personainst_* handle (reaches THAT specific instance), or an agent's address. "
                    "Display names are not accepted."
                ),
            },
            "session_id": {
                "type": "string",
                "description": (
                    "Optional specific thread to review. Omit to review the default thread with the "
                    "target. Must belong to the target's chat lane; otherwise the read is refused. "
                    "REQUIRED for a paired machine's agent: the session_id your dispatch "
                    "delivery called 'Their thread'."
                ),
            },
            "limit": {
                "type": "integer",
                "description": "How many of the newest messages to return. Default 20, clamped to 1..40.",
                "default": 20,
            },
        },
        "required": ["persona_id"],
    },
}


AGENT_CHAT_INSTALLS_SCHEMA = {
    "name": "agent_chat_installs",
    "description": (
        "List the other INSTALLS (machines) paired with this one. Shows which are reachable right now, and optionally who is on one of them. Read-only: it never pairs, never mints and never sends. Use it to find a reachable machine, then agent_chat_threads(machine=) for the address of an agent there. Disambiguator: agent_chat_installs lists MACHINES; agent_chat_threads lists teammates on this machine (or, with machine=, on one of these)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "install": {
                "type": "string",
                "description": (
                    "Optional: an install's name or id (from a previous call) to fetch THAT "
                    "install's roster of addressable agents. Omit to list the paired installs "
                    "themselves without contacting any of them."
                ),
            },
        },
        "required": [],
    },
}


AGENT_CHAT_LOG_PATH_SCHEMA = {
    "name": "agent_chat_log_path",
    "description": (
        "Get the FILE PATH of a teammate thread's transcript log. Grep/glob/tail it with your own file tools — use this when 40 messages is not enough, when you need to search a long thread for something specific, or when you want to watch what a teammate is doing while they are still working. The file is append-only JSONL and redaction-safe. It holds the thread's materialized history, and it KEEPS GROWING: appended as they happen are operator/relay messages, mid-turn steers, each turn's final reply, and compact tool start/finish lines (so you can see what they are doing right now). Not appended live: the runtime's non-final rows — the intermediate assistant messages between tool calls. Those are in the materialized history but will not show up in a live tail, so do not read their absence as 'it never happened'. Disambiguator: agent_chat_log_path gives you the thread as a greppable file; agent_chat_open is the quick bounded 40-message tail; agent_chat_threads lists your threads; agent_chat_send sends. Read-only: it never creates a chat session and never sends anything."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "persona_id": {
                "type": "string",
                "description": (
                    "Target teammate: a persona id (e.g. 'dev') or a personainst_* handle for a "
                    "specific instance. Display names are not accepted."
                ),
            },
            "session_id": {
                "type": "string",
                "description": (
                    "Optional specific thread. Omit for the default thread with the target. Must "
                    "belong to that teammate's chat lane; otherwise the request is refused."
                ),
            },
            "all_threads": {
                "type": "boolean",
                "description": (
                    "Pass true to get a path for EVERY thread you share with this teammate instead "
                    "of just the current default one. Useful when a task was dispatched into its own "
                    "thread and you do not know which."
                ),
                "default": False,
            },
        },
        "required": ["persona_id"],
    },
}
