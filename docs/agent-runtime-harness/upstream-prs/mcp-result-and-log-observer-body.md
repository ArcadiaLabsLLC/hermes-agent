# feat(mcp): observer hooks for MCP tool-call results and server log notifications

Draft PR body, drafted by lane w1127m-hmfoot1 for row FH-UP-A-PLUGIN-OBSERVES-MCP-RESULTS-AND-LOGS.
Posted only by the owner; the code and its tests are cut on an `up/` branch once the files below
are outside the upstream-sync fence.

## The problem

An MCP server can report things outside the model-visible tool text: structured content in a
`CallToolResult`, a `notifications/message` log record, a progress notification. Hermes handles
these inside `tools/mcp` (`_make_tool_handler`, the `_on_log` logging callback in the health mixin,
the message handler in the transport mixin) and the only existing plugin surface is
`pre_tool_call`/`post_tool_call` and `transform_tool_result`, which see the sanitized,
stringified result and not the server name, raw result or log. A plugin that must react to a
long-running job finishing, or relay server progress, cannot, short of editing `tools/mcp`.

## What this PR adds

- Observer hook `on_mcp_tool_result` in `VALID_HOOKS`: kwargs `server` (configured name), `tool`,
  `result` (the raw `CallToolResult`, read-only by convention), `call_context` (the tool-call kwargs
  that identify the caller/session, captured on the worker thread before the async call).
  Fired in `_make_tool_handler` right after `_call_tool_racing_stdio_death` returns.
- Observer hook `on_mcp_server_message`: kwargs `server`, `kind` (`"log"`), `params` (the
  `LoggingMessageNotificationParams`). Fired at the head of `_on_log`, before Hermes' own logging.
- Optional `on_mcp_server_message` with `kind="notification"` for the raw message handler
  (`_make_message_handler`), so a plugin sees progress notifications without wrapping the handler.
- Observer semantics as for other hooks: return values ignored, exceptions logged and swallowed,
  zero cost when no plugin subscribes (the call sites check for subscribers).

## Tests

- a fake MCP session returning a result: the hook receives server, tool and the raw result and the
  tool output is unchanged.
- a logging callback invocation fires `on_mcp_server_message` once, then logs as before.
- a subscriber that raises changes neither the tool result nor log handling.
- no subscribers: handler and callback paths take no extra work.
- a failed call (timeout, stdio death) fires no result hook.

## Downstream use

The fork's wake route and progress relay (`agent_runtime.chat_tools.mcp_job_wake`, `agent_runtime.chat_tools.mcp_progress_relay`) would
register as plugin callbacks instead of being imported by core. Two files return to upstream bytes:
`tools/mcp/handlers.py` and `tools/mcp/health.py` (their fork hunks are exactly the result and log
calls). In `tools/mcp/transport.py` the message-handler tee goes; the stdio launch signature,
the capability advertisement on session start (`advertise_job_wake`) and `instrument_session`
(progress-reset-timeout) are session-lifecycle seams, not covered, so that file stays partly forked.

Not retired and not general hooks: `tools/mcp/common.py` (the `mcp.client` / `mcp.stdio_servers`
config switches in `mcp_server_enabled`) and `tools/mcp/config.py` (`runtime_env`, per-server env
overrides, machine-root token resolution in `_build_safe_env`/`_load_mcp_config`).
