# feat(plugins): `ctx.register_credential_store()` — a pluggable backend for credential and `.env` files

Draft PR body, drafted by lane w1127m-hmfoot1 for row FH-UP-A-PLUGIN-CAN-SUPPLY-THE-CREDENTIAL-STORE.
Posted only by the owner; the code and its tests are cut on an `up/` branch once the files below
are outside the upstream-sync fence.

## The problem

Every credential Hermes keeps is a file under `HERMES_HOME`, and each module builds its own path and
does its own I/O: `auth.json` (`hermes_cli.auth`), the Codex, Nous and Qwen stores
(`auth_codex`, `auth_nous`, `auth_qwen`), `.anthropic_oauth.json` (`agent.anthropic_credentials`),
the MCP OAuth files (`tools.mcp.oauth`), `.env` (`hermes_cli.config`, `env_loader`,
`agent.secret_scope`), the pairing store (`gateway.pairing`) and webhook subscriptions
(`hermes_cli.webhook`). The only shared primitives are `pathlib.Path`, `open()` and
`utils.atomic_json_write`.

A host that keeps secrets somewhere other than a plaintext file (an OS keychain, a mobile secure
enclave, a vault) therefore has no door. Patching `open()`/`Path` process-wide misses any module that
reads another way and writes a plaintext secret silently. `register_secret_source` does not help: it
is read-only, fetches named environment values into the dotenv layer, and never decides where
`auth.json` or `.env` itself lives or how it is written.

## What this PR adds

- `hermes_cli/credential_store.py`: a small `CredentialStore` protocol keyed by the file path the
  caller already computed — `read_bytes(path) -> bytes | None`, `write_bytes(path, data)`,
  `delete(path)`, plus `owns_login_files() -> bool` (True when a machine-wide borrowed CLI login
  file, e.g. another tool's OAuth cache, must not be read). The default store is the filesystem, so
  with nothing registered every call behaves as today.
- Module helpers `read_secret_file(path)`, `write_secret_json(path, data, **dump_kwargs)`,
  `write_secret_text(path, text)`, `delete_secret_file(path)` that route through the active store.
- `PluginContext.register_credential_store(store)`, built on the existing
  `scoped_provider_registrar` / `register_scoped_provider` row machinery. One store at a time; a
  second registration is rejected with the first plugin named, as for other single-owner providers.
- The existing readers and writers in the modules above call the helpers instead of
  `read_text`/`open`/`atomic_json_write` directly (one line each); parsing and error handling are
  untouched. Plugins never touch core.

## Tests

- default store: every helper reads and writes the same bytes at the same path as before.
- a registered in-memory store: `auth.json`, `.env`, the pairing file and an MCP OAuth file round-trip
  with no file created on disk.
- a path the store refuses reads as absent and its write raises; nothing falls back to disk.
- `owns_login_files()` true: the Codex/Qwen borrowed-login readers return nothing.
- a second registration is rejected; unregistering on plugin unload restores the filesystem store.

## Downstream use

The fork routes these through `agent_runtime.secret_files.host_store.secret_files` (`view`, `bound`, `write_json`,
`external_logins_refused`) and would register one `CredentialStore` over it. Returning wholly to upstream
bytes: `agent/credential_sources.py`, `agent/secret_scope.py`, `gateway/pairing.py`,
`hermes_cli/env_loader.py`, `hermes_cli/webhook.py`, `tools/mcp/oauth.py` (their fork diff is only
these seams).

Only partly retired — the store hunks go, the rest of the diff stays:
- `hermes_cli/auth.py`: `provider_credential_file` (per-store home, PR #124190) is a different seam.
- `hermes_cli/auth_codex.py`, `hermes_cli/auth_nous.py`: the `on_verification`/`on_expiry` callbacks
  and the Codex pool refusal rule are not store seams.
- `hermes_cli/auth_qwen.py`: `refuse_borrowed_login` is a provider-source policy.
- `agent/anthropic_credentials.py`: the `provider_secret` binding and `credential_source` chosen-token
  path are separate.
- `hermes_cli/config.py`: the `.env` seams retire; the read-only projection, `ensure_home=False` and
  the `ensure_hermes_home` guard do not (see the read-only-invocation draft).
