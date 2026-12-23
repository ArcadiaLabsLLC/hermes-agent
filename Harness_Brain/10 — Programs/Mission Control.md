---
type: program
program: mission-control
status: active
tags: [program/mission-control, program/agent-runtime-harness, program]
---

# Mission Control (the runtime side)

The runtime behind the AI part of Eternia: agents and their chats, the agent map, workspaces and realms, the Work board,
Lens, paired computers and phones. Eternia is the surface; this repository is what it asks.

## Where the truth lives

- The runtime: [`docs/agent-runtime-harness/00-index.md`](../../docs/agent-runtime-harness/00-index.md). The surface:
  `EterniaLauncher/docs/mission_control/00-index.md` and the note
  `EterniaLauncher/Launcher_Brain/10 — Programs/Mission Control.md`.
- What feature owns a call or a command, and which part of Eternia uses it:
  [fork feature map](../../docs/agent-runtime-harness/reference/fork-feature-map.md).
- Open work: [[runtime-queue]] when the fix is here,
  `EterniaLauncher/Launcher_Brain/20 — Active Initiatives/mission-control-queue.md` when it is in Eternia
  ([[0012 — The hermes half of Mission Control is queued here, split by ownership]]).
- Before you change code: [[Touching a chat turn]], [[Touching serve and boot]], [[Touching the harness CLI]].

## What Eternia reads from here (the contracts)

Each is recorded in this repository and copied into Eternia. When the code moves, the recorded file is red here; regenerate
it, read the diff, and renew Eternia's copy in the same wave. **A removed key, flag or command is the dangerous half**: an
Eternia button then fails.

| contract | recorded here | Eternia's copy |
|---|---|---|
| RPC methods, their tiers and parameters | `tests/agent_runtime/serve_rpc_manifest.expected.json` (`python -m tests.agent_runtime._serve_rpc_manifest`) | `test/fixtures/hermes_contracts/serve_rpc_manifest.expected.json` |
| the gateway's calls (the session owner) | `apps/shared/src/gateway-contract.openrpc.json` (`scripts/gen_gateway_contracts.py`) | `test/fixtures/hermes_contracts/gateway-contract.openrpc.json` |
| the command line | `tests/fixtures/hermes_cli_contract.json` (`scripts/dump_cli_contract.py`) | `test/features/mission_control/fixtures/hermes_cli_contract.json` |
| a character's payload | `tests/fixtures/charsheet_payload_contract.json` (`scripts/dump_payload_contract.py`) | `test/fixtures/charsheet/payload_contract.json` |
| recorded command answers | `tests/fixtures/response_envelopes/` (`scripts/generate_agent_runtime_response_fixtures.py`, which writes both copies) | `test/fixtures/hermes_responses/` |
| which feature owns which call | `docs/agent-runtime-harness/reference/hermes-links.json` (`scripts/fork_feature_map.py --write`) | `docs/architecture/capability_map/hermes_links.json` |

Calls the plugin adds on the session owner (`plugin.eternia-harness.*`) are registered in
`plugins/eternia-harness/__init__.py::register`.
