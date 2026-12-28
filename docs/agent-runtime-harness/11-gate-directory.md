# 11 — Gate directory

**Every check this repository has, what it guarantees, and what runs it.** No hook runs them on a push: a gate is a test
or a script somebody runs. How and when: `Harness_Brain/50 — Agent Handoffs/Running the tests.md`; this page is the
list.

A gate file says `pytestmark = pytest.mark.gate`. A gate stays only while it holds what a person, a device or an agent
gets, access, accounts and secrets, the import layers, the upstream footprint, or what a landing or a generated
contract needs.

Kinds: **fence** (a NEGATIVE guarantee, a source walk: "this is never written"),
**ratchet** (a count or list that may only shrink), **fresh** (a generated artifact
matches its generator), **runtime** (builds the thing and reads it), **claims** (a doc
or registry entry names something real).

## Runs and scopes

| run | command | role |
| --- | --- | --- |
| pre-push | `scripts/prepush.sh [tests]` | before every push to `main`: the queue's row grammar and a few cheap whole-tree gates, the doc-cite check, blob size, the recorded contracts when `agent_runtime/` or `hermes_cli/` changed, and the branch's touched tests. A step that does more work than its ceiling is red; one that runs out of time is stopped and named as owed, exit 0 |
| daily | `scripts/daily_full_run.sh [--out=<dir>] [--dry-run] [--only=<steps>]` | once a day, from Eternia's daily run: the whole fork suite less the upstream skip list, the pre-push gates, doc-cite and `tests/tooling/`; every step runs even after a red, and the slowest tests are named |
| landing gate | `scripts/run_tests_bundled.sh tests` (`--scope fork`) | every fork test plus the upstream tests the change reaches; once per batch |
| release merge | `scripts/run_tests_bundled.sh --since-merge <merge> tests` | what the merge produced |
| dev loop | `scripts/run_tests_bundled.sh --affected` | never a gate; skips whole-tree source walkers |
| one red | `scripts/run_tests_bundled.sh --confirm-red <node>` | proves a red pre-existing |
| measurement | `scripts/run_tests_bundled.sh --scope features` | quiet-box diagnosis, never a gate (ADR 0016) |
| runner store | `scripts/run_tests_bundled_gate.py` | the gate store (green cache, durations, deps) the runner reads |
| CI | `.github/workflows/fork-gates.yml` | selected mutation claims, blob size, the matcher crate, and on a push the suites under `tests/agent_runtime`, `tests/hermes_cli`, `tests/hermes_state`, `tests/tooling` and `tests/scripts`; it is not the landing gate |

## Structure (the god-file program and the fork's layering)

| gate | kind | guarantees |
| --- | --- | --- |
| `tests/tooling/test_fork_import_layers.py` | fence | imports run only down the layers and the written feature order, through doors, and never in a circle ([the layers](reference/fork-extraction-runbook.md#the-layers)) |
| `tests/agent_runtime/test_upstream_doors_door.py` | contract | every private upstream name a door reads still exists and is called the way upstream defines it |
| `tests/tooling/test_serve_threads_start_bound.py` | fence | every thread the serve engine starts runs bound to its serve's scope: `agent_runtime/serve_process/` starts one only through `vocabulary.start_serve_thread` |
| `tests/tooling/test_function_local_imports_resolve.py` | fence | a deferred `from <fork module> import <name>` names something bound |
| `tests/tooling/test_seam_local_imports_resolve.py` | fence | a deferred fork import inside an upstream file resolves |
| `tests/tooling/test_plugin_imports_public_surface.py` | fence | `plugins/eternia-harness/` never imports the fork's edits to upstream files |
| `tests/tooling/test_fork_modules_do_not_import_pyyaml.py` | fence | YAML goes through `agent_runtime.vocabulary.yaml_io`, never `yaml` |
| `tests/tooling/test_no_secret_word_decisions.py` | fence | no "is this a secret?" decision by looking for a word |
| `tests/agent_runtime/test_launcher_catalog_fixture_parses.py` | runtime | every vendored Launcher catalog entry parses as the wire does; names follow the id rule |
| `tests/agent_runtime/test_project_files_spec_mirror.py` | runtime | the vendored project-folder rule spec matches its pin (no hand edit) and, with an Eternia checkout beside, Eternia's spec |
| `tests/agent_runtime/test_project_files_rules_pin.py` | runtime | the project-folder reader's constants equal the vendored rule spec's `rules.json` |
| `tests/hermes_cli/test_declared_cli_cache_superset.py` | runtime | the declared-command cache's fingerprint stats every manifest the upstream plugin walk parses |

## One authority per value

| gate | kind | guarantees |
| --- | --- | --- |
| `tests/test_no_frozen_hermes_home.py` | ratchet | no new module-level value frozen against `HERMES_HOME` |
| `tests/agent_runtime/test_hermes_home_env_gate.py` | fence | only named authorities read `HERMES_HOME` from the environment |
| `tests/agent_runtime/test_skills_root_call_time_gate.py` | runtime | the skills root resolves at call time |
| `tests/agent_runtime/test_realm_sync_dulwich_spawns_nothing.py` | fence | the phone's realm-sync git (every `realm_git/git_dulwich*.py` module, `merge_theirs.py`) names no process spawner, no URL-guessed transport, no `porcelain` network verb, no `do_commit` and no GPL-only `merge3` |
| `tests/test_path_identity_gate.py` | fence | no guard under `tools/` compares raw path strings |
| `tests/hermes_cli/test_error_exit_code_producers.py` | fence | a refusal exits with the code of its wire error and prints its reason word; anything else is `internal_error` |

## Generated artifacts are fresh

| gate | kind | guarantees |
| --- | --- | --- |
| `scripts/dump_cli_contract.py --check` ↔ `tests/hermes_cli/test_cli_contract_dump.py` | fresh | the launcher's argv contract |
| `scripts/dump_payload_contract.py --check` ↔ `tests/hermes_cli/test_payload_contract_dump.py` | fresh | the launcher's character-payload keys |
| `scripts/dump_toolset_manifest.py` ↔ `tests/agent_runtime/chat_tools/test_toolset_manifest.py` | fresh | `agent_runtime/chat_tools/toolset_manifest.json` |
| `tests/agent_runtime/test_harness_tool_inventory.py` | fresh | the manual's in-turn tool inventory |
| `tests/agent_runtime/test_harness_core_ratchet.py` | ratchet | 34 tools, 0 withheld, 0 requirement failures per persona |

## Docs, claims and registries name real things

| gate | kind | guarantees |
| --- | --- | --- |
| `scripts/doc_cite_adjacency.py` | claims | a canon cite lands on the thing the sentence names (run with `--exclude archive --exclude planned`) |
| `tests/tooling/test_work_queue_row_grammar.py` | claims | every `type: queue` row under `Harness_Brain/` is one the Tasks board can read and edit, by the board's own judge, and that judge answers the shared example rows (`tests/fixtures/work_queue/`) as their files say |
| `scripts/work_row.py` ↔ `tests/tooling/test_work_row_script.py` | runtime | a row change commits only its own file and pushes; a lost race is retried on the fetched tip, a lost claim is refused (`already_taken`), and `close --done <sha>` refuses a commit that is not on the target branch |
| `Harness_Brain/.gitattributes` ↔ `tests/tooling/test_queue_archive_union_merge.py` | runtime | the closed-row archive month files merge with git's union driver, so two branches that each closed a row merge and rebase without a conflict on the file's last line; the live queues keep the default merge |

## The suite and its runner

| gate | kind | guarantees |
| --- | --- | --- |
| `tests/scripts/test_upstream_skip_list.py` | claims | the skip list names upstream files only, unused rows cite ADR 0015, and the runner skips exactly them |
| `tests/tooling/test_session_chain_contract.py` | runtime | one test per promise the session chain (conftests, `tests/_downstream/`, bundle plugins) makes |
| `tests/scripts/test_kept_facts.py` | runtime | an answer kept from an earlier run is never used for a file that has changed since |
| `tests/scripts/test_run_tests_bundled_scope_chain.py` | runtime | a change to the session chain runs the chain's contract and a sample of every folder |
| `tests/tooling/test_registry_write_fence.py` | runtime | the registry-write fence is live in a test process |
| `tests/tooling/test_registry_write_fence_children.py` | runtime | a child a test spawns cannot write the registry either |
| `tests/tooling/test_registry_path_fence.py` | runtime | only the installer-owned root may add its `bin` to the user PATH |

`HERMES_REGISTRY_WRITE_FENCE=1` keeps a test or a trial run off the user's real Windows `Path`. It is an environment
variable so children inherit it: Hermes refuses the registry write (`hermes_cli/fork_install/registry_write_fence.py`)
and `scripts/install.ps1` skips its own. `scripts/prune_user_path.ps1` lists what earlier runs left and removes it only
with `-Apply`.

## Upstream footprint and merges

| gate | kind | guarantees |
| --- | --- | --- |
| `scripts/upstream_footprint.py` ↔ `tests/scripts/test_upstream_footprint.py` | ratchet | the fork's footprint in upstream files only goes down; every raise cites an owner ruling |
| `scripts/fork_upstream_copies.py` ↔ `tests/tooling/test_fork_upstream_copies.py` | ratchet | the count of fork files copying upstream code, today's or since refactored out (`[up-copy]`), only goes down; reads the committed `tests/fixtures/fork_upstream_copies.json` (`--write` refreshes) |
| `scripts/upstream_sync_gate.py` | runtime | the weekly merge's sync gate |
| `scripts/check_carried_prs.py` | runtime | carried upstream-PR hunks have not drifted |
| `scripts/upstream_retirement_scan.py` | fence | no fork import or patch target names an upstream module or name the merged release tag (the manifest's base) lacks; the scan's other arms (`hunks`, `twins`, `carried`) report only |

## The mutation gate

| gate | kind | guarantees |
| --- | --- | --- |
| `scripts/changed_line_mutation_check.py` | runtime | every claimed test line still kills its mutation (`--list --base origin/main` is safe unattended; a real run takes `.mutation_gate.lock`) |

## Phone bundle

| gate | kind | guarantees |
| --- | --- | --- |
| `scripts/bundle_profile_gate.py` ↔ `tests/scripts/test_bundle_profile_gate.py` | fence | what the phone profile refuses in kept source and shipped distributions |
| `tests/agent/transports/test_sdk_free_phone_imports.py` | runtime | the phone's provider path loads with no provider SDK or pydantic |
| `scripts/bundle_vuln_scan.py` ↔ `tests/scripts/test_bundle_vuln_scan.py` | runtime | OSV ranges, waivers and the exit code |

## Lint checkers

`python scripts/check` runs every blocking lint that CI runs, with the same pinned tools: ruff, the code-health ratchet
and the guards named in its own table (`scripts/check`; `--only <name>` runs one). They are upstream's, but for the
fork-line rule (`scripts/code_health/fork_scope.py`): in an upstream file, ruff and the Windows checks judge only the
fork's lines. The fork's own beside them: `tests/scripts/test_no_machine_paths_in_fork_scripts.py`, no fork script holds
one machine's paths.

## A new gate

It lands with the mutation that turns it red named and that red recorded in the commit; a gate nobody has seen fail
proves nothing. Mark its file `pytest.mark.gate` and add its row here in the same commit.
