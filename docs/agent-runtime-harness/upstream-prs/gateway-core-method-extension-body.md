# feat(gateway): let a plugin extend a core `tui_gateway` method's params, result and handling

Draft pull request body, not sent: upstream pull requests wait for the owner's word (`FH-UPSTREAM-PRS-REBASE-V0231`).
The code and its tests are cut on an `up/` branch then.

## The problem

`PluginContext.register_rpc` serves `plugin.<plugin_id>.<name>`; the namespace is forced
(`plugin_event_name`). A plugin can add a method, but cannot change how a core method such as
`prompt.submit`, `session.resume` or `session.events.since` behaves. Concretely it cannot add an
optional param (an idempotency key, a read-only attach flag), add a field to the result, or run a
check before the handler and a step after it. The wire contract is also closed: methods and their
param/result models live in `tui_gateway/contracts/*` and the generated
`apps/shared/src/gateway-contract.*` is rendered by `scripts/gen_gateway_contracts.py` from that
one catalog, so any such field is invisible to the generated TypeScript and OpenRPC.

## What this PR adds

- `tui_gateway.contracts.registry.extend_method(name, *, params=None, result=None)`: a plugin-
  or host-supplied pydantic model whose fields are merged into the named core contract as optional
  fields (it may not remove or retype a core field, and a name clash is rejected at registration).
- `PluginContext.register_method_extension(method, *, before=None, after=None, params=None, result=None)`:
  `before(params, *, session_id)` may return a refusal error frame or None; `after(params, result)`
  may return extra result keys. Run by the dispatcher around the core handler; fail-open for an
  observer-style `after`, fail-closed (error frame) for `before`.
- `scripts/gen_gateway_contracts.py` renders the merged contracts, so the generated TypeScript and
  OpenRPC include extension fields; a freeze step after plugin load keeps late declarations out.
- Core handlers are unchanged apart from reading the merged contract. `register_rpc` is untouched.

## Tests

- an extension adding an optional param to `prompt.submit` validates, and a core client omitting it
  is unaffected.
- `before` refusing a call returns its error frame and the handler never runs; `after` adds a result key.
- an extension that retypes or removes a core field, or clashes on a name, is rejected.
- generator output includes extension fields, and is byte-identical with none registered.
- unloading the plugin drops its extensions.

## Downstream use

The fork adds four optional fields: `reject_if_busy` on `prompt.submit` and an exact-owner `session_id` on the answer
call (`tui_gateway/contracts/prompt_voice.py`), `require_new` and `observe_only` on session resume
(`tui_gateway/contracts/sessions.py`). Files that would return to upstream bytes if the extension API covers them:
those two, `tui_gateway/contracts/__init__.py`, `scripts/gen_gateway_contracts.py` and the two generated
`apps/shared/src/gateway-contract.*` files (rendered from the merged catalog). Partly: `tui_gateway/methods_prompt.py`
(the busy refusal and the answer acknowledgement), `tui_gateway/methods_session.py` (the `require_new` and
`observe_only` reads) and `tui_gateway/server_requests.py` (answer receipts).

Not retired by this hook (not extension points): `tui_gateway/methods_voice.py` (a `voice.mode_enabled`
config switch plus the contract-seam import), `tui_gateway/rpc_dispatch.py` (a queueing refactor and
compute-host response relay), `tui_gateway/session_auto_continue.py` (a one-line `observe_only`
check, retired only with the `observe_only` field). Some `methods_prompt.py` hunks (the
`spawn_context_thread` swap) are also unrelated.
