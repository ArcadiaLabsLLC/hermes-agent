---
type: map
tags: [map, codebase]
aliases: [Where does X live]
---

# Codebase Map

"Where does X live?" for the fork's own code. For upstream's layout see `AGENTS.md`; for whose file it is,
[[Fork Boundary Map]].

**The answer for any feature is the [fork feature map](../../docs/agent-runtime-harness/reference/fork-feature-map.md)**:
one row per feature with what it does, its folder, its files, its calls and its commands. It is generated from the tree,
so this page does not repeat it. A feature is one folder, `agent_runtime/<feature>/`, and its `__init__.py` is the door:
read that docstring first, it names each module's job.

## Where to start

| you want | start at |
|---|---|
| a chat turn | [[Touching a chat turn]]; `agent_runtime/turn_run/`, `turn_context/`, `turn_requests/` |
| the serve, its boot, the session owner's start | [[Touching serve and boot]]; `agent_runtime/serve_process/`, `agent_runtime/serve/` |
| an RPC call Eternia makes | `agent_runtime/rpc_methods/` (one thin module per family), registered in `agent_runtime/serve_methods/serve_rpc/registry.py` |
| a call Eternia makes on the session owner | `plugins/eternia-harness/__init__.py` |
| a `hermes harness` verb | [[Touching the harness CLI]]; `hermes_cli/harness_parts/` |
| an agent: its template, instance, look, profile | `agent_runtime/agents/`; how it reads in Eternia: `agent_views/`; making or removing one: `agent_lifecycle/` |
| saved chats | `agent_runtime/chats/` (where they are kept and whose), `chat_history/` (reading back), `chat_views/`, `chat_verbs/`, `chat_undo/` |
| which tools a chat may run | `agent_runtime/chat_tools/`; what must never run: `tool_guards/`; tool servers: `mcp/` |
| one agent asking another | `agent_runtime/agent_requests/`; the tool itself is `tools/agent_chat_tool.py` |
| providers and sign-in | `agent_runtime/providers/`; the fork's own Gemini provider: `plugins/model-providers/gemini-api/` |
| realms and their git copy | `agent_runtime/realms/`, `realm_sync/`, `realm_families/`, `realm_git/`, `realm_kit/` |
| who may read or change a workspace | `agent_runtime/workspace_access/` |
| paired computers and phones | `agent_runtime/devices/`; calling one: `peer_calls/` |
| Hermes inside the phone app | `agent_runtime/phone/`, `agent_runtime/serve_process/embedded_authority.py` |
| the Work board and scheduled work | `agent_runtime/work/`, `work_schedules/` |
| Lens | `agent_runtime/lens/`, `plugins/eternia-lens/` |
| where files live on this machine | `agent_runtime/install_roots/`; each feature's own files: its `locations.py`, where it has one |
| a private upstream name | `agent_runtime/upstream_doors/`, nowhere else |

## Outside `agent_runtime/`

- `hermes_cli/fork_install/`, `fork_postinstall/`, `fork_update/`: what upstream's `hermes` command needs from the fork at
  start, after an install and at an update. `hermes_cli/namespace_cmd.py`: the `hermes namespace` command.
- `scripts/`: [gate directory](../../docs/agent-runtime-harness/11-gate-directory.md) for the checks,
  [[Build & Run]] for the generators.
- `docs/agent-runtime-harness/harness-skills/`: the four canonical skills. `agent_runtime/skills/install.py` copies them to
  the shared skills folder; a serve does it at boot, `.githooks/post-merge` after a merge.
- `tests/agent_runtime/`, `tests/_downstream/` (the fork's test harness), `tests/fixtures/` (recorded contracts).
- `crates/project_files_match/`: the file matcher built for the phone.

## Docs

`docs/agent-runtime-harness/00-index.md`, then the domain docs 01 to 09, the command directory (10) and the gate directory
(11). `planned/` is not built, `archive/` is history. The fork's contract is `docs/downstream-development.md`.
