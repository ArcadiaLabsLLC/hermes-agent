"""The Eternia Agent Runtime Harness, registered as a Hermes plugin (seam Stages 1-2).

``register(ctx)`` registers the harness CLI, the harness's system-prompt
guidance and its request/session hooks. Every import of the harness is LAZY — inside the setup or render call
— so loading this plugin costs nothing until its own command is being built or
a prompt is being rendered. ``plugin.yaml`` declares both commands under
``cli_commands:`` so the CLI attaches them without running plugin discovery.
"""

from __future__ import annotations


__layer__ = "wiring"

_HARNESS_HELP = "Experimental Agent Runtime Harness"
_POSTINSTALL_HELP = "Bootstrap non-Python deps for pip installs (node, browser, ripgrep, ffmpeg)"
_POSTINSTALL_DESCRIPTION = (
    "One-shot post-install for pip users. Installs system dependencies that "
    "pip cannot provide, then runs setup if needed."
)


def _setup_harness_parser(parser) -> None:
    from agent_runtime.plugin_doors.harness import runs_here

    if runs_here("hermes_cli.harness_parts.entry"):  # a phone has no command line
        from agent_runtime.plugin_doors.harness import setup_harness_parser

        setup_harness_parser(parser)


def _setup_postinstall_parser(parser) -> None:
    from agent_runtime.plugin_doors.harness import runs_here

    if runs_here("hermes_cli.harness_parts.entry"):
        from agent_runtime.plugin_doors.harness import add_postinstall_arguments

        add_postinstall_arguments(parser)


def _cmd_postinstall(args):
    from agent_runtime.plugin_doors.harness import runs_here

    if runs_here("hermes_cli.harness_parts.entry"):
        from agent_runtime.plugin_doors.harness import cmd_postinstall

        return cmd_postinstall(args)


def _work_clause_gate() -> tuple[str, ...]:
    from agent_runtime.plugin_doors.harness import WORK_SUBMIT_TOOLS

    return ("delegate_task", "agent_chat_send", *sorted(WORK_SUBMIT_TOOLS))


# (gate, guidance attribute, read through the plugin's door from ``agent_runtime.turn_context.prompt_guidance``), in render order. A gate
# is one tool name or a tuple of them; the line renders when EVERY name is present.
_TOOL_GUIDANCE = (
    ("tool_describe", "TOOL_DESCRIBE_GUIDANCE"),
    ("terminal", "SHELL_TOOL_PREFERENCE_GUIDANCE"),
    ("clarify", "CLARIFY_CHOICES_GUIDANCE"),
    ("skill_manage", "SKILL_MANAGE_CONFIRM_GUIDANCE"),
    (("delegate_task", "agent_chat_send"), "DELEGATION_HANDOFF_GUIDANCE"),
    (_work_clause_gate(), "DELEGATION_HANDOFF_WORK_CLAUSE"),
)

# clause attribute -> the line it extends, joined in place of that line's final period.
_JOINED_CLAUSES = {"DELEGATION_HANDOFF_WORK_CLAUSE": "DELEGATION_HANDOFF_GUIDANCE"}


def _gate_open(gate: str | tuple[str, ...], tools: set[str]) -> bool:
    return all(name in tools for name in ((gate,) if isinstance(gate, str) else gate))


def _fixed_guidance_lines(tools: set[str]) -> list[str]:
    from agent_runtime.plugin_doors import harness as prompt_guidance

    lines: dict[str, str] = {}
    for gate, attr in _TOOL_GUIDANCE:
        if not _gate_open(gate, tools):
            continue
        target = _JOINED_CLAUSES.get(attr)
        if target is None:
            lines[attr] = getattr(prompt_guidance, attr)
        elif target in lines:
            lines[target] = lines[target].removesuffix(".") + getattr(prompt_guidance, attr)
    return list(lines.values())


def render_tool_guidance(session_info) -> str:
    """The harness's tool-conditional guidance: one line per tool present in the session.

    ``session_info["tool_names"]`` is the comma-joined sorted tool set core renders
    the prompt with. The fixed lines are the T6b policy moved OFF the brief wire
    descriptions, so they render only in a session that runs that wire — one that
    carries ``tool_describe`` — and then one line per gate whose every tool is present
    (``_gate_open``; the hand-off line needs both hand-off tools). The
    Launcher's app-function ``guidance`` lines render for any session whose list
    holds the tool. Nothing present gets an empty section, which core skips.
    """
    from agent_runtime.plugin_doors.harness import app_function_guidance_lines

    tools = set(str(session_info.get("tool_names") or "").split(","))
    lines = _fixed_guidance_lines(tools) if "tool_describe" in tools else []
    # The host's own WHEN rules (the Launcher's app-function ``guidance``), one
    # line per offered tool present in this session: the rule, the tool brief
    # and any skill then derive from one text the host owns.
    lines.extend(app_function_guidance_lines(tools))
    # RT-SAFETY-BLOCK-CLASS-FIELD: what each block_class asks of the model -- on the T6b wire only,
    # like the fixed lines, so a session without `tool_describe` keeps upstream's exact prompt bytes.
    if "terminal" in tools and "tool_describe" in tools:
        from agent_runtime.plugin_doors.harness import SAFETY_BLOCK_GUIDANCE

        lines.append(SAFETY_BLOCK_GUIDANCE)
    return "\n".join(lines)


def render_windows_tooling(session_info=None) -> str:
    """The Windows-native tooling hint: a session carrying the ``terminal`` tool, on native
    Windows (not WSL) with a local terminal backend — the host whose bash terminal can reach
    ``powershell.exe`` / ``cmd.exe``. The hint is about invoking programs FROM that
    terminal, so a session without it gets an empty section, which core skips."""
    import sys

    if "terminal" not in str((session_info or {}).get("tool_names") or "").split(","):
        return ""
    if sys.platform != "win32":
        return ""
    from hermes_constants import is_wsl
    from agent_runtime.plugin_doors.harness import terminal_env

    if is_wsl() or (terminal_env("TERMINAL_ENV", "local") or "local").strip().lower() != "local":
        return ""
    from agent_runtime.plugin_doors.harness import WINDOWS_NATIVE_TOOLING_HINT

    return WINDOWS_NATIVE_TOOLING_HINT


SKILL_SEARCH_SCHEMA = {
    "name": "skill_search",
    "description": "Search installed skills + the Hermes Skills Hub by query without loading SKILL.md bodies (compact ids/descriptions). Disambiguator: skill_view loads an installed match; `hermes skills install` fetches an external one.",
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Search query, e.g. 'flutter qa', 'github review', or 'kubernetes'.",
            },
            "source": {
                "type": "string",
                "enum": [
                    "all",
                    "installed",
                    "official",
                    "hermes-index",
                    "skills-sh",
                    "well-known",
                    "github",
                    "clawhub",
                    "claude-marketplace",
                    "lobehub",
                    "browse-sh",
                ],
                "description": "Optional source filter. Default 'all'. Use 'installed' to avoid remote hub search.",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum results to return; capped at 50.",
            },
            "include_installed": {
                "type": "boolean",
                "description": "When true, include installed local/profile skills before hub results. Default true.",
            },
        },
        "required": ["query"],
    },
}


def _handle_skill_search(args, **kw):
    from agent_runtime.plugin_doors.harness import skill_search

    return skill_search(
        query=args.get("query", ""),
        source=args.get("source", "all"),
        limit=args.get("limit", 10),
        include_installed=args.get("include_installed", True),
        task_id=kw.get("task_id"),
    )


def _check_skill_search() -> bool:
    from agent_runtime.plugin_doors.harness import check_skills_requirements

    return check_skills_requirements()


def brief_tool_descriptions(request=None, **_context):
    """``llm_request`` middleware: the run's blocked tools off the wire, the fork's short tool
    descriptions on it, what Eternia lent the turn after the person's message
    (``agent_runtime.turn_run.add_turn_text``), the fork's execution-guidance Safety sentence in the system text
    (``agent_runtime.turn_context.prompt_guidance.rewrite_request_safety_sentence``), then the persona
    prompt-cache routing (``agent_runtime.provider_connections.cache_routing.route_persona_cache``).

    The block is the one the run bound for this session (``agent_runtime.chat_tools``).
    The registry keeps upstream's full text (``tool_describe`` serves it); the briefs swap
    ``description`` by tool name in the final provider kwargs, for the chat, Responses
    and Anthropic payload shapes. Parameters are never touched.
    """
    from agent_runtime.plugin_doors.harness import (
        add_turn_text, brief_request_tools, drop_blocked_request_tools, reprune_turn_agent, rewrite_request_safety_sentence,
        route_persona_cache,
    )

    # A registry refresh since the last request may have put blocked names back on the agent.
    reprune_turn_agent(_context.get("session_id"))

    # ONE callback, every rewrite: upstream feeds every llm_request callback the same
    # original request and keeps the LAST result, so two callbacks would drop the first.
    # Block, briefs and the Safety sentence first, so the persona cache key hashes the final wire.
    unblocked = drop_blocked_request_tools(request, session_id=_context.get("session_id"))
    current = unblocked if unblocked is not None else request
    briefed = brief_request_tools(current)
    current = briefed if briefed is not None else current
    safety = rewrite_request_safety_sentence(current)
    current = safety if safety is not None else current
    added = add_turn_text(current, **_context)
    current = added if added is not None else current
    routed = route_persona_cache(current, **_context)
    current = routed if routed is not None else current
    from agent_runtime.plugin_doors.harness import capture_final_request_tools
    capture_final_request_tools(current)
    steps = (
        ("blocked tools dropped", unblocked), ("tool wire briefs", briefed),
        ("execution-guidance Safety sentence", safety), ("the message's added text", added), ("persona cache routing", routed),
    )
    reasons = [reason for reason, done in steps if done is not None]
    if not reasons:
        return None
    return {"request": current, "source": "eternia-harness", "reason": " + ".join(reasons)}


def settle_turn_tools(session_id=None, **_context):
    """``pre_llm_call`` hook: the persona's tool form, settled BEFORE the turn's first request.

    Upstream's between-turns refresh (``agent/turn_context.py::_refresh_mcp_tools_between_turns``)
    re-derives the profile-wide eager list and appends the persona's deferred tools at the tail;
    the ``llm_request`` re-prune runs only after that request was built, so turn 1 shipped the
    deferred tools eager AND the bridge the actor was built with (a prewarm's catalog), while
    turn 2 shipped the bridge the re-prune re-assembled: two prompt-cache keys, turn 2 cold
    (lane h-cache-hit). This hook runs after the refresh and before the request is assembled,
    so every turn's wire is the same re-assembly of the same catalog. The form has one owner
    (``agent_runtime.chat_tools.chat_lane_tool_form.settle_turn_tool_form``): derived once from a
    content-keyed memo, published and pinned only when its bytes moved.
    """
    from agent_runtime.plugin_doors.harness import blocked_tools_for, current_persona_turn_agent, reprune_turn_agent, settle_turn_tool_form

    agent = current_persona_turn_agent()
    if agent is not None:
        from agent_runtime.plugin_doors.harness import open_spoken_turn, redact_persona_chat_text

        open_spoken_turn(agent, redact_persona_chat_text)  # its reply's sentences count from 0
        settle_turn_tool_form(agent, blocked=blocked_tools_for(session_id or getattr(agent, "session_id", None)))
        from agent_runtime.plugin_doors.harness import arm_review_prompts

        arm_review_prompts(agent)  # the harness review prompts, before any tool call (RT-REVIEW-WRITE-BIAS-UPSTREAM)
    reprune_turn_agent(session_id)


def refuse_blocked_tool(tool_name=None, session_id="", **_context):
    """``pre_tool_call`` hook: refuse a tool the run blocked, ``tool_call``-unwrapped names included."""
    from agent_runtime.plugin_doors.harness import blocked_call_message

    message = blocked_call_message(tool_name, session_id=session_id)
    return None if message is None else {"action": "block", "message": message}


def _generated_tree_write(tool_name, args):
    if tool_name not in ("write_file", "patch"):
        return None
    from agent_runtime.plugin_doors.harness import generated_tree_write_refusal, offered_to_bound_link, terminal_env

    host_paths = terminal_env("TERMINAL_ENV", "local").strip().lower() in ("", "local")
    return generated_tree_write_refusal(tool_name, args, offered=offered_to_bound_link, host_paths=host_paths)


def refuse_tool_call(tool_name=None, args=None, task_id="", session_id="", tool_call_id="", **_context):
    """``pre_tool_call`` hook: a run whose account left, a run beside an agent's chat, a blocked tool, a bundled install's write to the namespace root's or another
    profile's config (``agent_runtime.namespace_admin.namespace_config_guard``), a Lens ``act`` turn's mutating call its monitor's rules
    did not allow (``agent_runtime.lens.act``), an agent's write to a skill set to manual
    (``agent_runtime.skill_review.skill_modes``), a host write to a generated-document
    path (``agent_runtime.chat_tools.generated_tree_teach``), then a call in a folder too deep for Windows
    (``agent_runtime.tool_guards.long_folder``) and a ``flutter build`` that collides with the live
    Launcher (``agent_runtime.tool_guards.flutter_build_guard``); last, a remote requester's turn that
    manages agents or reads the serve's secrets is held for your approval (``agent_runtime.public_access.remote_turn_approval``).
    One callback for all ten.
    """
    from agent_runtime.plugin_doors.harness import (
        account_left_refusal, agent_skill_write_refusal, flutter_build_refusal, gate_tool_call, long_folder_refusal, profile_personas,
        side_run_refusal,
    )

    # Again here: a ``pre_llm_call`` that fails or runs out of time lets the run go on, this hook does not.
    side_run = account_left_refusal() or side_run_refusal(session_id, profile_personas)
    if side_run is not None:
        return {"action": "block", "message": side_run}
    blocked = refuse_blocked_tool(tool_name=tool_name, session_id=session_id)
    if blocked is not None:
        return blocked
    from agent_runtime.plugin_doors.harness import namespace_config_write_refusal

    config_write = namespace_config_write_refusal(tool_name, args, task_id)  # bundled installs only
    if config_write is not None:
        return config_write
    lens = gate_tool_call(tool_name, args, tool_call_id, task_id)
    if lens is not None:
        return {"action": "block", "message": lens}
    manual = agent_skill_write_refusal(tool_name, args, task_id)
    if manual is not None:
        return manual
    taught = _generated_tree_write(tool_name, args)
    if taught is not None:
        return taught
    message = long_folder_refusal(tool_name, args, task_id) or flutter_build_refusal(tool_name, args, task_id=task_id)
    if message is not None:
        return {"action": "block", "message": message}
    from agent_runtime.plugin_doors.harness import remote_turn_approval

    # Last, so every block above wins: a remote requester's turn asks you before it manages agents or reads secrets.
    return remote_turn_approval(tool_name, args)


def default_background_notify(tool_name=None, args=None, **_context):
    """``tool_request`` middleware — the plugin's ONE args rewriter, two rewrites in order.

    1. A background ``terminal`` spawn notifies on exit by default. Owner ruling 2026-09-24 —
       completion is decided once, at spawn, through upstream's own ``notify`` parameter; an
       explicit ``notify`` (``false`` included) is left alone.
    2. A persona turn's ``git commit`` gains ``Agent-Instance`` / ``Agent-Turn`` trailers
       (RT-AGENT-COMMIT-ATTRIBUTION, ``agent_runtime.turn_run.agent_commit_attribution``).

    One callback, because upstream's chain hands every ``tool_request`` middleware the ORIGINAL
    args (``hermes_cli.middleware._apply_request_chain``): a second rewriter would silently
    replace the first one's result.
    """
    from agent_runtime.plugin_doors.harness import attribute_commits, current_persona_turn_agent
    from agent_runtime.plugin_doors.harness import default_background_notify as _default

    reasons = []
    current = args
    notified = _default(tool_name, current)
    if notified is not None:
        current, reasons = notified, ["background notify default"]
    attributed = attribute_commits(tool_name, current, current_persona_turn_agent())
    if attributed is not None:
        current, reasons = attributed, [*reasons, "agent commit trailers"]
    if not reasons:
        return None
    return {"args": current, "source": "eternia-harness", "reason": "; ".join(reasons)}


def log_request_effort(request=None, next_call=None, *, api_call_count=None, provider=None, model=None, **_context):
    """``llm_execution`` middleware: one log line with the effort the request carries."""
    from agent_runtime.plugin_doors.harness import log_call_effort, request_effort as effort_of, work_step

    log_call_effort(api_call_count=api_call_count, provider=provider, model=model, effort=effort_of(request))
    with work_step("model request"):
        return next_call()


def record_tool_step(next_call=None, *, session_id="", tool_call_id="", **_context):
    """``tool_execution`` middleware: the call is a step of its turn while Insights records, and holds what it starts."""
    from agent_runtime.plugin_doors.harness import work_step

    with work_step("tool", call=(session_id, tool_call_id)):
        return next_call()


def skill_view_result(**kwargs):
    """``transform_tool_result`` hook: the runtime-compat refusal and the three stamps on ``skill_view``."""
    from agent_runtime.plugin_doors.harness import transform_skill_view_result

    return transform_skill_view_result(**kwargs)


def terminal_block_result(**kwargs):
    """``transform_tool_result`` hook: a blocked terminal result says ``block_class`` (fixable / unanswered / final)."""
    from agent_runtime.plugin_doors.harness import classify_terminal_block

    return classify_terminal_block(**kwargs)


def terminal_timeout_result(**kwargs):
    from agent_runtime.plugin_doors.harness import windows_timeout_result

    return windows_timeout_result(**kwargs)


def generated_tree_result(**kwargs):
    """``transform_tool_result`` hook: a host miss on a generated-document path names the
    Launcher's tree verb (``agent_runtime.chat_tools.generated_tree_teach``); teach, never route."""
    from agent_runtime.plugin_doors.harness import generated_tree_read_result, offered_to_bound_link

    return generated_tree_read_result(**kwargs, offered=offered_to_bound_link)


def guests_words_result(**kwargs):
    """``transform_tool_result`` hook: words ``session_search`` found in a guest's chat are said to be a guest's."""
    from agent_runtime.plugin_doors.harness import runs_here

    if not runs_here("agent_runtime.messaging.platforms"):  # no phone connects a bot, so none has a guest's chat
        return None
    from agent_runtime.plugin_doors.harness import guests_words_found

    return guests_words_found(**kwargs)


def keep_console_turn(**kwargs):
    """``post_llm_call`` hook: a persona chat's finished turn, kept for its next-message suggestion."""
    from agent_runtime.plugin_doors.harness import keep_owner_capture

    keep_owner_capture(_suggestion_setting, **kwargs)


def _suggestion_setting():
    """The suggestion setting Eternia writes, off when it does not read. It is in the chat head's config, whose place
    the serve recorded: inside a turn the ambient home is the agent's own profile."""
    from agent_runtime.plugin_doors.harness import SuggestionSettings, recorded_chat_head_home

    head = recorded_chat_head_home()
    return SuggestionSettings(head).read() if head is not None else {"mode": "off"}


def record_usage_ledger_row(**kwargs):
    """``post_api_request`` hook: one per-call usage row for a bound persona-turn ledger."""
    from agent_runtime.plugin_doors.harness import on_post_api_request

    on_post_api_request(**kwargs)


def record_turn_outcome(**kwargs):
    """``post_tool_call`` hook: a terminal call or file write folds into a bound persona turn's outcome,
    and every call's measured ``duration_ms`` into the turn's review timings (``agent_runtime.skill_review.review_prompts``)."""
    from agent_runtime.plugin_doors.harness import (
        call_ended, finish_tool_call, fold_review_timing, fold_turn_outcome, note_plan_call)

    fold_turn_outcome(**kwargs)
    fold_review_timing(**kwargs)
    note_plan_call(**kwargs)
    call_ended((kwargs.get("session_id") or "", kwargs.get("tool_call_id") or ""),
               kwargs.get("status"))
    finish_tool_call(kwargs.get("tool_call_id"), kwargs.get("status"))  # a Lens act call's receipt: ran | failed


def _session_stream(ctx):
    """The plugin's live extras on a chat's own replayable stream (``plugin.eternia-harness.<event>``), beside
    upstream's events: each hook here closes over ``ctx`` (``ctx.emit_to_session`` reads the plugin's own profile)."""

    def after_tool_call(tool_name=None, args=None, result=None, tool_call_id="", session_id="", **context):
        """``post_tool_call`` (one callback): the turn-outcome fold, then what the console shows beyond
        ``tool.complete``, joined to it by ``tool_call_id``."""
        from agent_runtime.plugin_doors.harness import keep_refused_call, show_refused_call, tool_extra

        record_turn_outcome(tool_name=tool_name, args=args, result=result, tool_call_id=tool_call_id,
                            session_id=session_id, **context)
        if context.get("status") == "blocked":
            # Only upstream's own word that it ran nothing: no answer of a tool has this status.
            refused = show_refused_call(tool_name, args, call_id=tool_call_id, session_id=session_id,
                                        told=context.get("error_message") or "")
            if refused:
                # MUTATION: leave it out and test_a_write_under_look_only_says_the_level_stopped_it reads no reason later.
                keep_refused_call(session_id, tool_call_id, refused)
            extra = {"refused": refused} if refused else None
        else:
            extra = tool_extra(tool_name, args, result) if session_id and tool_call_id else None
        if extra:
            ctx.emit_to_session(session_id, "tool.extra", {"tool_call_id": tool_call_id, **extra})

    def open_prompt(session_id="", params=None, **prompt):
        """``on_session_prompt``: a chat on the session owner waits for an approval or an answer."""
        from agent_runtime.plugin_doors.harness import owner_prompt_opened, prompt_extra

        # MUTATION: leave it out and test_an_approval_nobody_answered_leaves_every_screen hears no sentence.
        if extra := prompt_extra({**(params or {}), **prompt}):
            ctx.emit_to_session(session_id, "prompt.extra", extra)
        owner_prompt_opened(session_id=session_id, params=params, **prompt)

    def speak(session_id, payload):
        ctx.emit_to_session(session_id, "spoken_sentence", payload)

    def hear_stream_delta(session_id="", delta=None, iteration=0, kind="text", **context):
        """``on_stream_delta`` (armed only while a persona turn runs): the reply's finished sentences."""
        from agent_runtime.plugin_doors.harness import current_persona_turn_agent, hear_spoken_delta

        agent = current_persona_turn_agent()
        if agent is not None and session_id == agent.session_id:
            hear_spoken_delta(agent, delta, iteration=iteration, kind=kind, emit=speak)

    def after_llm_call(**kwargs):
        """``post_llm_call`` (one callback): the Console's turn capture, then the reply's last sentences, the last
        one ``final``, before ``message.complete``."""
        from agent_runtime.plugin_doors.harness import current_persona_turn_agent, finish_spoken_turn

        keep_console_turn(**kwargs)
        session_id, assistant_response = kwargs.get("session_id"), kwargs.get("assistant_response")
        agent = current_persona_turn_agent()
        if agent is not None and session_id == agent.session_id:  # a subagent's finish is not the persona's
            finish_spoken_turn(agent, assistant_response, emit=speak)

    return after_tool_call, hear_stream_delta, after_llm_call, open_prompt


def _loadable_skills(raw):
    from agent_runtime.plugin_doors.harness import require_loadable_turn_skills

    return require_loadable_turn_skills(raw)


def _lens_turn(lent, key):
    from agent_runtime.plugin_doors.harness import lent_lens_turn

    return lent_lens_turn(lent, key)


def _course_grant(raw):
    from agent_runtime.plugin_doors.harness import course_grant

    return course_grant(raw)


def turn_facts_rpc(params, *, session_id=None, **_context):
    """``plugin.eternia-harness.turn_facts {session_id, submission_ids?, priced?}`` -> ``{facts: [line, ...]}``, the
    chat's turn facts for a reload; ``priced``: each line's ``usage`` with its ``cost`` at today's prices. The gateway has already checked that the connection may control that chat."""
    from agent_runtime.plugin_doors.harness import price_turn_usage, read_turn_facts

    if not session_id:
        raise ValueError("turn_facts reads one chat: pass its session_id")
    facts = read_turn_facts(session_id, params.get("submission_ids"))
    for line in facts if params.get("priced") is True else ():
        if isinstance(line.get("usage"), dict):
            line["usage"]["cost"] = price_turn_usage(line["usage"])
    return {"facts": facts}


def skip_question_rpc(params, *, session_id=None, **_context):
    """``plugin.eternia-harness.question.skip {session_id, submission_id}`` -> ``{status}``: a person skips the question
    an unwatched turn (a schedule, Work) left open. The gateway checked that the connection may control the chat."""
    from agent_runtime.plugin_doors.harness import skip_question

    if not session_id or not isinstance(params.get("submission_id"), str):
        raise ValueError("a question is skipped in one chat, by the submission_id of the turn that asked it")
    return skip_question(session_id, params["submission_id"])


def request_suggestion_rpc(params, *, session_id=None, **_context):
    """``plugin.eternia-harness.suggestion.request {session_id}`` -> ``{text, submission_id}`` or ``{reason}``: the
    next message the model expects, asked for by a person. The gateway checked that the connection may control the chat."""
    import logging

    from agent_runtime.plugin_doors.harness import open_chat, request_suggestion, suggestion_failure_reason

    if not session_id:
        raise ValueError("a suggestion is asked for in one chat: pass its session_id")
    with open_chat(session_id) as (chat, _store):
        root = chat.root["id"]
    try:
        return request_suggestion(root, _suggestion_setting())
    except Exception as exc:
        logging.getLogger(__name__).info("a suggestion asked for in %s failed (%s)", root, type(exc).__name__)
        return {"reason": suggestion_failure_reason(exc)}


def chat_page_rpc(params, *, session_id=None, **_context):
    """``plugin.eternia-harness.chat_page {session_id, limit?, cursor?}``: the chat's last rows, or the ones before;
    ``prompt_extras``: the ``prompt.extra`` of each approval that waits in it."""
    from agent_runtime.plugin_doors.harness import read_chat_page, waiting_prompt_extras, with_refused_calls

    page = read_chat_page(params, session_id=session_id)
    return {**page, "messages": with_refused_calls(page["session_id"], page["messages"]),
            "prompt_extras": waiting_prompt_extras(page["session_id"])}


def stamp_chat_owner_rpc(params, *, session_id=None, **_context):
    """``plugin.eternia-harness.chat_owner.stamp {session_id, persona_instance_id, client_scope}``: the agent and
    account of a chat just made here, stamped once."""
    from hermes_constants import get_hermes_home

    from agent_runtime.plugin_doors.harness import profile_agent, stamp_chat_owner

    return stamp_chat_owner(params, session_id=session_id,
                            agent=profile_agent(get_hermes_home(), params.get("persona_instance_id")))


def move_chat_rpc(params, *, session_id=None, **_context):
    """``plugin.eternia-harness.chat_owner.move {session_id, persona_instance_id, client_scope}``: the saved chat
    becomes the current one of that copy of its agent."""
    from agent_runtime.plugin_doors.harness import move_chat_rpc as _move

    return _move(params, session_id=session_id)


def readable_chats_rpc(params, **_context):
    """``plugin.eternia-harness.chat_owner.readable {session_ids, client_scope}``: which of them the account may read."""
    from agent_runtime.plugin_doors.harness import readable_chats_rpc as _readable

    return _readable(params)


def archived_chats_rpc(params, **_context):
    """``plugin.eternia-harness.chat_owner.archived {client_scope, limit?, cursor?}``: the chats a person archived
    that the account may read."""
    from agent_runtime.plugin_doors.harness import archived_chats_rpc as _archived

    return _archived(params)


def begin_turn(**kwargs):
    """``pre_llm_call``: the turn's tools are settled, then the serve is told a turn of the session owner began.
    A run whose account left, and one beside an agent's chat, is refused before its model is asked."""
    from agent_runtime.plugin_doors.harness import account_left_refusal, owner_turn_started, profile_personas, side_run_refusal

    if (refused := account_left_refusal() or side_run_refusal(kwargs.get("session_id"), profile_personas)) is not None:
        return {"action": "block", "message": refused}
    settle_turn_tools(**kwargs)
    owner_turn_started(**kwargs)
    return None


def end_turn(**kwargs):
    """``on_session_end``: the serve is told the owner's turn left, and a chat shared into a workspace exports it."""
    from agent_runtime.plugin_doors.harness import owner_turn_ended

    if (ended := owner_turn_ended(**kwargs)) is not None:
        from agent_runtime.plugin_doors.harness import export_after_owner_turn

        export_after_owner_turn(*ended)


def settle_prompt(**kwargs):
    from agent_runtime.plugin_doors.harness import owner_prompt_settled

    owner_prompt_settled(**kwargs)


def adopt_legacy_chats_rpc(params, **_context):
    """``plugin.eternia-harness.chat_owner.adopt {}``: moves this profile's agents' older chats into its own store."""
    from agent_runtime.plugin_doors.harness import adopt_legacy_chats_rpc as _adopt

    return _adopt(params)


def waited_messages_rpc(params, *, session_id=None, **_context):
    """``plugin.eternia-harness.chat_owner.waited {session_id, client_scope}``: what the old engine never sent."""
    from agent_runtime.plugin_doors.harness import waited_messages_rpc as _waited

    return _waited(params, session_id=session_id)


def waited_shown_rpc(params, *, session_id=None, **_context):
    """``plugin.eternia-harness.chat_owner.waited_shown {session_id, client_scope, ids}``: the person has seen those."""
    from agent_runtime.plugin_doors.harness import waited_shown_rpc as _shown

    return _shown(params, session_id=session_id)


def running_turns_rpc(params, **_context):
    """``plugin.eternia-harness.running.turns {turn_ids}``: what those turns, running here now, are doing."""
    from agent_runtime.plugin_doors.harness import running_turns_rpc as _turns

    return _turns(params)


def stop_call_rpc(params, *, session_id=None, **_context):
    """``plugin.eternia-harness.running.stop_call {session_id, turn_id, call_id}`` (or ``handle``): one tool call of
    that chat ends, its turn goes on. The gateway has already checked that the connection may control that chat."""
    from agent_runtime.plugin_doors.harness import stop_call_rpc as _stop

    return _stop(params, session_id)


def background_call_rpc(params, *, session_id=None, **_context):
    """``plugin.eternia-harness.running.background_call {session_id, turn_id, call_id}``: that call moves on in the
    background."""
    from agent_runtime.plugin_doors.harness import background_call_rpc as _background

    return _background(params, session_id)


def chrome_connect_rpc(params, *, session_id=None, **_context):
    """``plugin.eternia-harness.chrome.connect {session_id, persona_id, connect}``: that chat's own Chrome starts or
    closes. For the serve, which has checked that this computer's own console asks; no paired device reaches it."""
    from agent_runtime.plugin_doors.harness import chrome_connect_rpc as _connect

    return _connect(params, session_id)


def chrome_address_result(**kwargs):
    """``transform_tool_result`` hook: no tool names the address of the chat's own Chrome."""
    from agent_runtime.plugin_doors.harness import hide_chrome_address

    return hide_chrome_address(**kwargs)


def mark_compaction(session_id="", **_hook):
    """``post_compaction``: the summary the compressor wrote for the model is marked before anyone reads it. In the
    owner only: a worker's store is the owner's, and it may not open it itself (agent chats run in the owner)."""
    from agent_runtime.plugin_doors.harness import is_worker_process

    # MUTATION: drop this and test_worker_rotation_adoption finds the worker holding the store.
    if is_worker_process():
        return
    from hermes_constants import get_hermes_home
    from persistence_assembly import open_persistence, profile_scope

    from agent_runtime.plugin_doors.harness import mark_compacted_rows

    with open_persistence(profile_scope(home=get_hermes_home())) as db:
        mark_compacted_rows(db, session_id)


def forget_deleted_chats(session_id="", deleted_ids=None, reason="", **_hook):
    """``on_session_delete``, however the chats were deleted: no agent names them any more and their turn facts go with
    them. An archive fires the same event and changes nothing: the chat comes back."""
    from agent_runtime.plugin_doors.harness import forget_turn_facts, let_go_of_chats

    if reason == "archive":
        return
    gone = deleted_ids if isinstance(deleted_ids, (list, tuple)) else [session_id]
    let_go_of_chats(gone)
    forget_turn_facts(gone)


# Process-env defaults (kanban claim TTL, lazy installs) are NOT written here: plugin code
# writes no process env, because discovery runs at unpredictable points in any process.
# The serve and the conversation-worker composer apply
# ``hermes_cli.harness_parts.process_env_defaults`` instead (v0216 plan §2).


def _register_chat_owner_rpcs(ctx) -> None:
    """Whose a chat is, and what the switch to the session owner left of it."""
    for verb, handler in (
        ("stamp", stamp_chat_owner_rpc), ("move", move_chat_rpc), ("readable", readable_chats_rpc), ("archived", archived_chats_rpc),
        ("adopt", adopt_legacy_chats_rpc), ("waited", waited_messages_rpc), ("waited_shown", waited_shown_rpc),
    ):
        ctx.register_rpc(f"chat_owner.{verb}", handler)


def _computer_stands(computer_id: str) -> bool:
    """Asked only of a message a computer left waiting, so what knows the computers loads only then."""
    from agent_runtime.plugin_doors.harness import computer_stands

    return computer_stands(computer_id)


def _put_eternias_part_on_the_gateway() -> None:
    """Each holds for every chat of the process and takes hold once. Only a session owner has the gateway; it takes no
    chat before all of this is on (``owner_whole``)."""
    from agent_runtime.plugin_doors.harness import (
        compress_local_chats_on_a_lent_model, fall_back_as_the_install,
        hold_connections_to_their_account,
        keep_agents_on_the_installs_model, keep_what_a_removed_device_left_waiting, learn_eternias_model_picks,
        lent_local_model, make_agent_ready, mask_settled_inputs, pause_goals_of_removed_devices, reach_every_listed_helper,
        settle_lost_automation, shorten_the_gateways_start, start_programs_in_their_agents_place, tell_chat_moves)

    # Eternia signed in as one account changes no chat of another's, and a new chat it opens has its agent built ahead.
    hold_connections_to_their_account(make_agent_ready)
    keep_what_a_removed_device_left_waiting(_computer_stands)  # its waiting messages start when a person lets them
    pause_goals_of_removed_devices()  # and a goal it set stops after the round under way
    mask_settled_inputs()  # a message whose turn ended keeps no secret its sender typed
    learn_eternias_model_picks()
    settle_lost_automation()  # a chat owner's start ends the automated messages the last one lost, so their chats go on
    fall_back_as_the_install()  # an agent whose profile names no fallback models has the person's
    keep_agents_on_the_installs_model()  # an agent on its install's model is not built again for every turn
    reach_every_listed_helper()  # a helper that outlives its agent's turn can still be steered and stopped
    start_programs_in_their_agents_place()  # code and tool servers get nothing of another agent's
    tell_chat_moves()  # a chat renamed, archived or deleted here is told to every window
    compress_local_chats_on_a_lent_model(lent_local_model)
    shorten_the_gateways_start()  # what one profile's start costs is paid again for each agent


def _put_eternias_rules_on_the_agents() -> None:
    """The same in every process that runs an agent."""
    from agent_runtime.plugin_doors.harness import (
        helpers_turns_are_steps, hold_other_shells, keep_answers_where_they_were_given,
        leave_remote_writes_to_the_owners_answer, put_on_the_owner, quicken_owner_start, read_documents_in_a_helper,
        read_every_zone_name, runs_here, say_why_a_call_is_refused, surface_answers_since, surface_gateway_session)

    hold_other_shells()  # an agent without the shell gets none through Codex or a language server
    say_why_a_call_is_refused()
    leave_remote_writes_to_the_owners_answer()
    keep_answers_where_they_were_given(ours=surface_gateway_session, mode_since=surface_answers_since)
    quicken_owner_start()
    if runs_here("agent_runtime.chat_tools.document_helper"):
        read_documents_in_a_helper()
    helpers_turns_are_steps()
    read_every_zone_name()  # a message's time stands once before it on Windows too
    put_on_the_owner(_put_eternias_part_on_the_gateway)


def register(ctx) -> None:
    from agent_runtime.plugin_doors.harness import register_summary_tasks

    register_summary_tasks(ctx)  # runtime.text.summarize's auxiliary slots (message_digest)
    from agent_runtime.plugin_doors.harness import arm_summary_usage

    arm_summary_usage()  # RT-ITERATION-SUMMARY-CALL-UNCOUNTED: the summary call's usage, read where a turn's client is traced
    from agent_runtime.plugin_doors.fork_tools import import_fork_tool_modules

    import_fork_tool_modules()  # agent chat, board and course tools: upstream's builtin list names only its own
    from agent_runtime.plugin_doors.harness import install_harness_globals

    # The door, harness_core, process presence and the guard's names. No start-time migration: a plugin
    # load happens wherever discovery first runs (a chat's close included); the process entry runs those.
    install_harness_globals()
    _put_eternias_rules_on_the_agents()
    ctx.register_system_prompt_section("eternia-harness.tool-guidance", render_tool_guidance)
    ctx.register_system_prompt_section("eternia-harness.windows-tooling", render_windows_tooling)
    ctx.register_middleware("llm_request", brief_tool_descriptions)
    ctx.register_middleware("tool_request", default_background_notify)
    ctx.register_middleware("llm_execution", log_request_effort)
    ctx.register_middleware("tool_execution", record_tool_step)
    from agent_runtime.plugin_doors.harness import (
        AuthorityAnswerers, SubmissionLends, lent_local_model, lent_turn_token)

    # Eternia's app functions on a session-authority turn: one answerer per chat, held by this registration.
    answerers = AuthorityAnswerers(ctx, lent_turn_token, lent_local_model)
    ctx.register_rpc("app_functions.declare", answerers.declare)
    ctx.register_rpc("app_functions.answer", answerers.answer)
    _register_chat_owner_rpcs(ctx)
    # The skills, added text and course grant Eternia lends one message's turn, held here until that turn takes them.
    ctx.register_rpc("submission.lend", SubmissionLends(_loadable_skills, _course_grant, _lens_turn).lend)
    ctx.register_hook("pre_llm_call", begin_turn)
    ctx.register_hook("on_session_end", end_turn)
    ctx.register_hook("on_session_prompt_settled", settle_prompt)
    ctx.register_hook("pre_tool_call", refuse_tool_call)
    ctx.register_hook("post_api_request", record_usage_ledger_row)
    after_tool_call, hear_stream_delta, after_llm_call, open_prompt = _session_stream(ctx)
    ctx.register_hook("post_llm_call", after_llm_call)
    ctx.register_hook("post_tool_call", after_tool_call)
    ctx.register_hook("on_session_prompt", open_prompt)
    ctx.register_hook("on_session_delete", forget_deleted_chats)
    ctx.register_hook("post_compaction", mark_compaction)
    ctx.register_rpc("turn_facts", turn_facts_rpc)
    ctx.register_rpc("question.skip", skip_question_rpc)
    ctx.register_rpc("chat_page", chat_page_rpc)
    ctx.register_rpc("running.turns", running_turns_rpc)
    ctx.register_rpc("running.stop_call", stop_call_rpc)
    ctx.register_rpc("running.background_call", background_call_rpc)
    ctx.register_rpc("chrome.connect", chrome_connect_rpc)
    ctx.register_rpc("suggestion.request", request_suggestion_rpc)
    from agent_runtime.plugin_doors.harness import classify_challenge_refusal

    # A 403 challenge page, typed (transport_mismatch / upstream_blocked) and named by its path.
    ctx.register_hook("transform_api_error_classification", classify_challenge_refusal)
    # The on_stream_delta observer registers only while a persona turn runs: any
    # registered one makes upstream treat EVERY agent in the process as a stream consumer.
    from agent_runtime.plugin_doors.harness import install_stream_observer

    install_stream_observer(ctx.register_hook, hear_stream_delta)
    for transform in (skill_view_result, terminal_block_result, terminal_timeout_result, generated_tree_result, guests_words_result,
                      chrome_address_result):
        ctx.register_hook("transform_tool_result", transform)
    # Joins the built-in `skills` toolset by registry membership: a platform bundle reaches it through
    # `skills` (hermes_cli.tools_config._get_platform_tools maps a bundle onto its member toolsets), and
    # stays in the direct tool list through the never-defer set in agent_runtime/chat_tools/never_defer.py.
    ctx.register_tool(
        "skill_search", toolset="skills", schema=SKILL_SEARCH_SCHEMA, handler=_handle_skill_search,
        check_fn=_check_skill_search, emoji="🔎",
    )
    # The agent's row tool (owner ruling 2026-12-20): an agent marks its own claimed board row from its turn. It joins
    # the `board` toolset (in harness_core) by registry membership, so every persona has it where the board runs
    # (a phone's profile switches it off).
    from agent_runtime.plugin_doors.harness import runs_here

    if runs_here("agent_runtime.work.boards.store"):
        from agent_runtime.plugin_doors.harness import WORK_ROW_SCHEMA, WORK_ROW_TOOL, handle_work_row

        ctx.register_tool(WORK_ROW_TOOL, toolset="board", schema=WORK_ROW_SCHEMA, handler=handle_work_row, emoji="✅")
    # The serve scheduler's one tool (dispatcher plan §4, B4), in the opt-in `schedule` toolset — never
    # harness_core: a persona schedules only when the operator opted its profile in.
    from agent_runtime.plugin_doors.harness import SCHEDULE_MANAGE_SCHEMA, SCHEDULE_TOOLSET, handle_schedule_manage

    ctx.register_tool("schedule_manage", toolset=SCHEDULE_TOOLSET, schema=SCHEDULE_MANAGE_SCHEMA,
                      handler=handle_schedule_manage, emoji="⏰")
    # handler_fn=None: every harness subparser sets its own func= (behind _harness_entry).
    ctx.register_cli_command("harness", help=_HARNESS_HELP, setup_fn=_setup_harness_parser, handler_fn=None)
    ctx.register_cli_command(
        "postinstall", help=_POSTINSTALL_HELP, description=_POSTINSTALL_DESCRIPTION,
        setup_fn=_setup_postinstall_parser, handler_fn=_cmd_postinstall,
    )
