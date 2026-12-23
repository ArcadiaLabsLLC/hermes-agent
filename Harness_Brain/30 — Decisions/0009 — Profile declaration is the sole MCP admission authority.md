---
type: adr
id: 0009
status: accepted
date: 2026-08-15
tags: [adr, runtime, mcp, security]
---

# 0009 — Profile declaration is the sole MCP admission authority

> [!summary]
> Which MCP servers a persona's turn may reach is decided ONLY by the profile's declaration (`agent_runtime/mcp/admission/`: `resolve_mcp_admission` → `admit_mcp_servers`). Role fields are reporting-only.

## Context

MCP admission had two authorities — a role table and the profile declaration — and they disagreed in the field: an agent admitted by role reached a server its profile never declared.

## Decision

One authority. A profile that declares no server admits none.

## How the code holds it

- The requested set is the servers in the profile's own `mcp_servers` plus the persona's `required_mcp_servers`; no role adds one (`resolve.py::_requested_servers`); the machine and the permission mode can only narrow it.
- One switch turns admission on, `agent_runtime.mcp_admission.enabled` in the ROOT config, off by default (`agent_runtime/runtime_config/runtime_config.py::McpAdmissionConfig`): a profile's own config cannot grant itself admission.
- Isolation between agents is the toolset scope: `scope_toolsets_to_admission` strips every `mcp-*` toolset the run was not admitted.
- An agent that does not get a server it declared is told so in one line (`render_mcp_admission_line`).

## Consequences

- A "why can't my agent see tool X" question is answered by the profile's declaration, never by a role.
- `read_only` permission admits from a positive list of tools (`agent_runtime/mcp/vocabulary.py::READ_ONLY_INCLUDED_TOOLS`), so a tool a server grows later is denied until it is listed.

## Alternatives

Role-derived admission (rejected: two authorities, one of them silent).
