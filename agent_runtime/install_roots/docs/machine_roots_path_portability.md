# Machine roots: config paths that work on every machine

A profile's `config.yaml` names places in *other* checkouts: the QA server inside EterniaLauncher, a helper
script. An absolute path there is useless on a second machine, and a path relative to the Hermes install is
no better: how far that is from an unrelated checkout differs per machine too. So the config names a
logical root plus a tail inside the repository, and each machine says where the root is.

| Layer | Where | Synced? |
| --- | --- | --- |
| Capability: "this persona needs `launcher_qa`" | `AgentPersona.required_mcp_servers` | yes |
| Config: "it lives at `${roots.eternia_launcher}/tool/...`" | `mcp_servers.<name>.command` | yes |
| Machine: "`eternia_launcher` is this folder here" | `machine_roots.json` | **never** |

## Grammar

| Token | Expands to |
| --- | --- |
| `${roots.<name>}` | the absolute local path bound to `<name>` (letters, digits, underscores) |
| `${exe_suffix}` | `.exe` on Windows, nothing elsewhere |

```yaml
mcp_servers:
  launcher_qa:
    platforms: [windows]          # optional: where this entry can run at all
    command: ${roots.eternia_launcher}\tool\stagec_qa_mcp_server\build\stagec_qa_mcp_server${exe_suffix}
    env:
      STAGEC_QA_REPO_ROOT: ${roots.eternia_launcher}
```

Tails are split on both `/` and `\` and joined again with `pathlib`, so one text works on every system. A token
may sit inside a longer command string: only its path part is joined.

An entry whose `platforms:` leaves this system out is reported as unavailable, never started. Without the key it
runs everywhere. A value with no token is returned unchanged, so a plain absolute path keeps working.

A configured `launcher_qa` block is also compared with its canonical template
(`agent_runtime/mcp/server_templates.py::CANONICAL_LAUNCHER_QA_MCP_SERVER`): readiness reports a difference as
`mcp_server_template_drift`.

## The registry

`machine_roots.json` is read from the default Hermes root first, then from `$HERMES_HOME`; the second wins key by
key.

```json
{
  "schema_version": 3,
  "config_roots": {"eternia_launcher": "C:\\dev\\EterniaLauncher", "hermes_agent": "C:\\dev\\hermes-agent"},
  "slot_folders": {"ws_example": {"brain": "C:\\dev\\brain"}}
}
```

`slot_folders` holds each workspace's folder slots on this machine. A token answers from `config_roots`, else
from a slot of that name when every workspace that binds it names the same folder. (`expand_config_paths` can also
take a `workspace_id`, whose slot then comes first.)

A file in any other shape is refused with `invalid_registry` and a hint to delete it and set the roots
again. `machine_roots.json` is in `agent_runtime/realm_kit/models.py::HARD_EXCLUDED_PATH_PARTS`: a realm publish that would carry
it is refused with `sync_secret_excluded`. A namespace seed on the same machine does copy it
(`agent_runtime/namespace_admin/namespace_seed/seed.py::ROOT_SEED`).

```bash
hermes harness roots list
hermes harness roots set eternia_launcher "C:\dev\EterniaLauncher"   # --allow-missing, --dry-run
hermes harness roots unset eternia_launcher
```

`set` refuses a relative path, and a path that does not exist unless you pass `--allow-missing`.

## One place resolves

`agent_runtime/install_roots/root_tokens.py` is the only code that expands these tokens:

- `expand_config_paths(value, ...)` raises `MachineRootError`: use it where a dead path must never reach a
  started process or a working folder.
- `path_token_issues(value, ...)` returns typed `PathTokenIssue` rows: use it where the caller reports.
- `resolve_mcp_servers(servers, ...)` expands an `mcp_servers` map and applies `platforms:`. An entry that
  cannot run is dropped with a logged reason (or handed to `on_issue`).

| Who asks | Where | On failure |
| --- | --- | --- |
| Runtime MCP client | `tools/mcp/transport.py::_load_mcp_config` | the server is dropped; `logger.error` with the code |
| A turn's MCP admission | `agent_runtime/mcp/admission/resolve.py` | the server is denied, with the code and the fix |
| `hermes mcp` probe | `hermes_cli/mcp_config.py::_resolve_mcp_server_config` | raises |
| Readiness | `agent_runtime/agent_readiness/profile_readiness.py` | `mcp_attention` and `machine_root_issues[]` |
| A persona's `repo_scope` | `agent_runtime/runtime_config/persona_records.py::_expand_machine_root_tokens` | the literal token stays, so readiness can name the fix |

Codes (`root_issues.py`): `unbound_root`, `root_target_missing`, `root_ambiguous` (a slot that workspaces bind to
different folders), `invalid_root_token`, `invalid_registry`, `platform_unsupported`, `mcp_server_template_drift`.

## A probe run cannot write into the real store

A test or QA run that must not touch the real runtime store sets both:

```
HERMES_REQUIRE_ISOLATED_ROOT=1
HERMES_AGENT_RUNTIME_ROOT=<temp folder>/agent-runtime-probe-<stamp>
```

`install_roots/roots.py::store_root` then raises `ProbeIsolationViolation` before any store access, unless the
root came from the environment and its folder name starts with `agent-runtime-probe`
(`runtime_resolution.py::assert_probe_isolation`). A run that sets neither is not guarded.
