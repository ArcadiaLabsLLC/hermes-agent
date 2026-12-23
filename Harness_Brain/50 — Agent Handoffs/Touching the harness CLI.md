---
type: handoff
program: downstream-refactor
tags: [handoff, program/downstream-refactor, program/agent-runtime-harness]
---

# Touching the harness CLI

For any change under `hermes_cli/harness_parts/`: adding a verb, moving a handler, pointing a test's patch.

> [!important] A new write is an RPC method, not a verb
> [[0003 — RPC route first]]. The command line keeps what a person or an install step runs. No chat verb exists: a
> message goes to the session owner ([[Touching a chat turn]]).

## How it is wired

- `plugins/eternia-harness/plugin.yaml` names `hermes_cli.harness_parts.entry:setup_harness_parser`, so the parser is built
  without loading the plugin.
- The tree is `harness_parts/parser/`: `PARSER_FAMILIES` in its `__init__.py` is the list of families, one module each.
- A handler is bound by name (`parser/lazy.py`) and imported only when its verb is parsed. Do not import a handler's module in
  the parser: every `hermes harness` call would pay for it.
- `entry.py::_harness_entry` wraps every handler: it does the start-time setup and turns an error into the envelope.

## Hard rules

- **A part never imports `entry`** (cycle). Refusals are in `harness_parts/errors.py`.
- **Patch a name where the code that reads it lives**, in each module that reads it. `entry` re-exports nothing.
- **Any parser change**: `python scripts/dump_cli_contract.py --check`, and read the diff before `--write`. A removed command
  or flag is an Eternia button that exits 2: renew `EterniaLauncher/tool/hermes_cli_contract/` in the same wave.
- **Read the home inside the handler**, never at import: `_apply_profile_override()` has run in a CLI process, and has not
  under pytest.
- **A change to how a profile or root setting is read** runs `tests/agent_runtime/test_root_only_knob_issues.py`.

## Tests

`tests/hermes_cli/test_harness_*.py`; the shape is held by `tests/hermes_cli/test_harness_parts_namespace.py`,
`tests/hermes_cli/test_cli_contract_dump.py` and `tests/tooling/test_fork_import_layers.py`.
