---
type: operations
tags: [operations, build, run]
---

# Build & Run

The fork's day-to-day commands, on top of upstream's own guide (`AGENTS.md`, `website/docs/`).

## Install and hooks

```bash
git config core.hooksPath .githooks                      # once per clone; the one hook is post-merge
python scripts/verify_harness_skill_install.py           # installs the canonical skills, then checks them
python scripts/verify_harness_skill_install.py --check   # checks only
```

The hook copies the canonical skills to the runtime after a merge. It does not run on `git pull --rebase`; a serve
does the same at its boot. `scripts/install-mission-control-hermes.ps1` is the operator's Windows install script.

## Profiles and homes

- `hermes -p <profile> …` picks the profile's home. `hermes_cli.main._apply_profile_override()` does it before anything reads
  the disk, in a CLI process only, never under pytest.
- Without `-p` a write goes to the ACTIVE profile: name the profile.
- A running runtime's home is in its record, `serve_instances/<pid>.json`; do not assume a profile name.

## The runtime

```bash
hermes harness serve --ndjson                       # the process Eternia starts
hermes harness serve connect --probe                # is a serve answering?
hermes harness serve recover --help                 # restart or stop one, also only when idle
hermes harness status | verify | health             # look at the install and its store
hermes harness persona list | show
hermes harness gateway …                            # pairing and devices
hermes harness realm | workspace | skills | roots …
```

The whole surface is `tests/fixtures/hermes_cli_contract.json`. New writes are RPC methods
([[0003 — RPC route first]]).

## Fixtures and dumps (after the matching change)

With the test venv's `python`; `--check` reads, `--write` regenerates.

```bash
python scripts/dump_cli_contract.py --check            # the command line
python scripts/dump_payload_contract.py --check        # character payload keys
python scripts/dump_toolset_manifest.py --check        # which tool is in which toolset
python scripts/emit_harness_tool_inventory.py --check  # the manual's tool list
python scripts/generate_agent_runtime_response_fixtures.py --launcher-root <Eternia worktree>   # writes both copies
```

Heavy commands: [[Running the tests]]. Worktrees: `docs/agent_context/GIT_DISCIPLINE.md`.
