# feat(mcp): observer hooks for MCP tool-call results and server log notifications

Draft pull request body, not sent: upstream pull requests wait for the owner's word (`FH-UPSTREAM-PRS-REBASE-V0231`).
The code and its tests are cut on an `up/` branch then.

## The problem

An MCP server can report things outside the model-visible tool text: structured content in a
`CallToolResult`, a `notifications/message` log record, a progress notification. Hermes handles
these inside `tools/mcp` (`_make_tool_handler`, the `_on_log` logging callback and the
message handler in `tools/mcp/connection.py`) and the only existing plugin surface is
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

The fork's wake route (`agent_runtime.long_tool_calls.mcp_job_wake`) would register as plugin callbacks instead of
being imported by core. `tools/mcp/handlers.py` returns to upstream bytes (its fork lines are the result observation).
`tools/mcp/connection.py` keeps one line: advertising the wake capability when a session starts is not an observation.

Not retired by this: `tools/mcp/models.py` (the `mcp.client` / `mcp.stdio_servers` switches) and
`tools/mcp/transport.py` (`runtime_env`, per-server env overrides and machine-root tokens).
