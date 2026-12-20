# The mid-size lower features: is each one job, and does every split keep imports pointing down (hermes-agent, read-only)

Lane w1220zi-hmmidlower, 2026-12-20. Measured on `origin/main` `a03e851e31` (the lower features' landing
`16fe1e0264` is in; all 13 features sit at their final homes). Nothing committed. Scope per the brief: only (1) the
jobs inside each feature and (2) whether a by-job split keeps imports downward. No upstream-duplication or bloat read.

How it was done. One index of the tree (`MIDSIZE_LOWER_listings/idx.py`: file -> feature from the repo's own
`scripts/fork_feature_map.draw()`, every import that can run with `TYPE_CHECKING` left out, lazy door names
resolved to the module that owns them). 13 Sonnet helpers each read every file of one feature and listed what
each function group does with line ranges (`MIDSIZE_LOWER_listings/h_<feature>.md`, all files marked READ). The
verdicts are mine. Every split and every re-home below was checked by me from the import index
(`chk.py`: `split()` walks edges between the proposed parts, `rehome()` checks a moved file imports nothing above
its new feature and is imported by nothing below it); job claims a verdict leans on were re-read in the code
(marked **checked**), the rest are a helper's read (**listed**).

Baseline, **checked**: none of the 13 features has an import running against the written order today (0 sites
out of them upward, 0 into them from below). A split's parts keep the parent's slot, so no outside edge can change
direction; what can go wrong is an edge between the parts, and that is what each check below walks.

## Headline

| feature | raw lines | jobs | verdict | downward-only |
|---|---:|---|---|---|
| realm-sync | 7,218 | 1 | no split | the four inner groups import each other both ways; no cut-free split exists |
| store | 7,003 | 4 | split out `runtime-config` (2,131) and `secret-files` (1,141); store keeps 3,731 | holds, one-way; an `event-log` split does NOT hold without a cut |
| realm-families | 6,186 | 1 | no split | n/a (no family imports another) |
| realm-kit | 6,025 | 3 | split out `realm-git` (2,452) and `realm-membership` (621); realm-kit keeps 2,952 | holds, one-way |
| prompt-observability | 5,424 | 1 (+ a small rider) | no split | the skills-catalog group is cyclic with the rest |
| realms | 5,285 | 4 | split into `realm-rekey` (1,530), `realm-revert` (1,845), `realm-publishing` (469), `realms` (1,441) | holds, one-way |
| skills | 4,982 | 2 (+ riders) | split out `skill-review` (860); skills keeps 4,122 | holds, no edge either way; a `shipped-skills` split does NOT hold without a cut |
| workspaces | 4,968 | 2 (+ 2 riders) | split out `workspace-access` (402); `workspace_scope.py` (201) to agents; two git files (293) to `realm-git`; workspaces keeps 4,072 | holds, no edge either way |
| install-and-update | 4,348 | 3 | split into `command-start` (2,828), `hermes-install` (1,126), `hermes-update` (394) | holds, no edge between the three |
| office | 4,133 | 1 (+ the prefab shelf, 289) | no split (an `office-prefabs` split is clean if wanted) | holds |
| mcp | 3,891 | 1 | no split | n/a |
| observability | 3,793 | 2 | `health.py` + `incidents.py` (532) leave, to console; observability keeps 3,261 | holds, no edge either way |
| peer-calls | 3,807 | 1 | no split | n/a |

Lines that re-home: **13,997** (11 new features 12,971; three file re-homes into other features 1,026; see the
table at the end). After it, the only one of the 13 still over 3.5k with more than one job in it is `store`
(3,731: record files plus the event log), and that is owner question 1.

## realm-sync (30 files / 7,218): one job. No split.

Job: keep a realm's clone and this machine's stores in step. Inner groups (**listed**; file sizes checked):

| group | files | lines |
|---|---|---:|
| publish local data | `publish.py` 735, `artifacts.py` 582, `persona_artifacts.py` 465, `publish_scans.py` 329, `publish_keep.py` 152, `secret_scan.py` 48 | 2,311 |
| pull the team's data | `pull.py` 417, `record_merge.py` 388, `ledgers.py` 282, `pull_overwrite.py` 218, `pull_accounting.py` 138, `pull_receipt.py` 114, `adoption.py` 72 | 1,629 |
| walk and count local drift | `drift.py` 509, `drift_counts.py` 241, `drift_items.py` 159, `lens_recipe_drift.py` 110, `settle.py` 104, `level_drift.py` 75 | 1,198 |
| status read and its sidecar | `status.py` 492, `sidecar.py` 257, `workspace_changes.py` 147 | 896 |
| the clone | `sync_repo.py` 323, `preview.py` 70, `remote.py` 70 | 463 |
| settle a held conflict | `holds.py` 169, `journal.py` 43 | 212 |
| version history | `history.py` | 221 |
| the checked request scope | `realm_scope.py` | 121 |

These are steps of one job, not separate jobs, and the imports say so (**checked**, `r1.py`): publish -> pull 10
sites and pull -> publish 8; publish -> drift 5 and drift -> publish 5; publish -> status 6 and status -> publish
19; pull -> status 3 and status -> pull 4. Any publish / pull / drift / status split makes a new inner cycle, so
none holds. The lower landing's cut gave this feature one job.

Riders, all staying (each is pinned by a downward-only check):
- `realm_scope.py` (121) serves realms' request layer as much as sync. It cannot go down to realm-kit:
  `realm_scope.py:112` imports workspace-admin's `read_realm`, above realm-kit. It cannot go up to realms:
  `holds.py:147` and `pull_receipt.py:19` import it. Stays.
- `journal.py` (43, a before-image rollback) would be clean in realm-kit; too small to be worth a move.
- `pull_accounting.py` L83-138 archives or deletes local workspaces through workspace-admin (below; legal).

## store (36 files / 7,003): four jobs. Split out `runtime-config` and `secret-files`.

| job | files | lines |
|---|---|---:|
| Read the harness's settings out of config.yaml | `runtime_config.py` 393, `config/` (schema 163, sections 311, loader 374, persona_records 160, knobs 382, report 148, door 92), `harness_settings.py` 55, `counts.py` 53 | 2,131 |
| The event log: append, rotate, read back by cursor | `events.py` 417, `event_rotation.py` 416, `cached_event_log.py` 234, `event_cursor.py` 186, `event_summary.py` 156, `event_watermark.py` 119, `store_events.py` 101, `owner.py` 50 | 1,679 |
| The runtime's record files: workspaces, realms, runs, incidents; where each sits, its lock, its sync sidecar | `base.py` 198, `workspaces.py` 223, `realms.py` 217, `ledgers.py` 253, `locations.py` 132, `locks.py` 281, `conflicts.py` 98, `json_document.py` 63, `parse_cache.py` 249, `correlation_ids.py` 57, door 281 | 2,052 |
| Keep a secret file private on this host | `file_io.py` 239, `file_io_windows.py` 152, `host_store/` 629, `read_only_snapshot.py` 121 | 1,141 |

The config job reads upstream's config.yaml, not a fork store (the feature's `truth: hermes` is wrong for it), and
its callers are agents (14 files), harness-cli (10), chat-turn and the rest, none of them store readers. The
secret-file job's callers are providers, devices, messaging, lens and peer-calls. Neither shares a caller set or an
import with the record stores (**checked** from the listing and the walk).

Split, parts in store's slot, lowest first (**checked**, `r2.py`; every edge between parts runs down):

1. **`runtime-config`** (2,131). Job: reads the harness's settings out of config.yaml. Home
   `agent_runtime/runtime_config/`, door its `__init__.py` (today's names: `load_agent_runtime_config`,
   `load_root_runtime_config`, `harness_setting`, the knob readers). It imports no other store module. Into it from
   the rest: `events.py:51` and `locks.py:277` (both lazy `load_root_runtime_config`), both downward.
   `counts.py` (a status count) rides along because `config/report.py` imports it; left in store it would be the
   one upward edge.
2. **`store`** keeps the record files and the event log (3,731).
3. **`secret-files`** (1,141). Job: keeps a secret file private on this host (owner-only atomic writes, the Windows
   ACL, the host secure store, a read-only open). Home `agent_runtime/secret_files/`. One edge out:
   `file_io.py:68 -> locks._file_lock`, downward. Nothing in store imports it.

Repoints: runtime-config 110 import sites in 81 files, secret-files 32 sites in 16 files (door names move to the
new doors; no re-export).

An **`event-log`** split does not hold as a file move. Records import the log (`base.py:19`, `realms.py:13`,
`workspaces.py:14`, and `emit_store_event` three times), and the log imports `locations.py` at 7 sites
(`events.py:18`, `event_rotation.py:58`, `event_cursor.py:29`), which the records also import (14 sites). The log
would need to sit between `locations.py` / `locks.py` and the records, which are one feature. The cut that removes
it: move the six event path functions and `lock_dir` out of `locations.py` into the log's own file. That is a code
change, not a move, so I leave the log in store and ask (question 1).

Riders staying: `config/persona_records.py` (160) builds agent persona records and all its outside callers are in
agents, but `config/knobs.py:22` and the config door import it, so it cannot go up. `read_only_snapshot.py`'s one
caller is install-and-update's `desktop_secure_store.py`; it would be clean there, but it is the secure store's
read-only open, so it goes with `secret-files`.

## realm-families (16 files / 6,186): one job. No split.

Job: how each synced family is projected, pulled and baselined. Nine families, the same three steps each:
board 404 (`board_sync.py`, `baseline_holds.py`), office 718, flow charts 702, levels and maps 718, persona
definitions 1,036, persona instances 1,392, profile files 551, workspace slots 540, door 125 (**listed**). No family
file imports another family's (**checked**, `r3.py`: zero edges between the six groups, bar board and office
sharing `baseline_holds.py`). A split by family would be a split by noun, not by job. The cut gave it one job.

Riders staying: the level and map local-store doors and row builders inside `level_sync.py` / `map_sync.py`
(read by the level and map RPC methods). `realm_kit/persona_instance_contract.py` (345) is this feature's
vocabulary but cannot come up: `agents/replicate.py:96-97` imports it from below.

## realm-kit (33 files / 6,025): three jobs. Split out `realm-git` and `realm-membership`.

The name says it: a kit. Its job line lists nine nouns. From the code:

| job | files | lines |
|---|---|---:|
| Run the git steps on the git program or the phone's pure-Python git | `git_port.py` 205, `git_plumbing.py` 220, `git_binary.py`, `git_program.py` 150, `git_redaction.py` 34, `git_dulwich*.py` (6 files), `merge_theirs.py`, `path_diff.py`, `review_pin.py`, plus `guards.py` 90 and `realm_clone.py` 73 | 2,452 |
| The realm membership credential and its backend asks | `realm_membership.py` 410, `git_authorization.py`, `host_refusal.py` 144 | 621 |
| The realm nouns: the family table, what may travel, where sync's files sit, the document store, the revoked mark, the state reads | `models.py` 197, `families.py`, `sync_admission.py` 341, `document_family.py` 594, `locations.py` 42, `realm_locations.py`, `sync_state.py` 72, `rekey_journal.py` 57, `revocation.py` 236, `persona_instance_contract.py` 345, `realm_held.py` 87, `agent_selection.py` 36, door 279 | 2,952 |

Split, parts in realm-kit's slot, lowest first (**checked**, `final.py`; all edges one way):

1. **`realm-kit`** (2,952) keeps the nouns. Imports neither other part.
2. **`realm-git`** (2,452). Job: runs the named git steps for a realm's clone on the git program or the phone's
   pure-Python git. Home `agent_runtime/realm_git/`. Into realm-kit: 8 sites, all `models.RealmSyncError` and one
   `realm_locations.realm_sync_clone_dir`. `guards.py` and `realm_clone.py` go with it, not by job alone but
   because they import it (`guards.py:12,14 -> git_plumbing, review_pin`; `realm_clone.py:15 ->
   git_program._looks_like_remote`); left in realm-kit they are 4 upward sites.
3. **`realm-membership`** (621). Job: the realm membership credential and each backend ask. Home
   `agent_runtime/realm_membership/`. Into realm-git 1 site (`git_authorization.py:12`), into realm-kit 10.

`revocation.py` and `sync_state.py` stay in realm-kit: `sync_state.py:39` lazily imports `revocation`, and
revocation imports only `models`, so keeping both low is the arrangement with no upward edge (my first grouping,
revocation with membership, made one; `r3.py` then `final.py`).

Repoints: realm-git 114 sites in 36 files, realm-membership 32 sites in 20 files.

Riders: `realm_held.py` (87) is read only by office and board; it would be clean in office (`r4.py`) but is a realm
ledger noun; stays. The remaining realm-kit is under 3.5k but its name is still a grab-bag; a plainer id
(`realm-nouns`, `realm-family-table`) is a naming call.

## prompt-observability (18 files / 5,424): one job. No split.

Job: what each turn sent the model, stored and shown. Groups (**listed**): persist and read the rows 589
(`locations.py`, `context_store.py` L80-470, `catalog_store.py`); build a turn's row 1,368 (`mission_chat.py`,
`context_files.py`, `workspace_agents.py`, `turn_results.py`, `spans.py`, `turn_resolvers.py`); safe views and the
token budget 1,130 (`safe_views.py`, `context_budget.py`); which skills reached the turn 1,013
(`skills_resolver.py`, `skills_context.py`, `installed_skills.py`); one agent's section 933 (`agent_section.py`,
`hoist.py`, `context_store.py` L473-676).

The one group that looks like another job is the skills catalog (the installed-skill list for the skill picker,
no turn involved). It does not split (**checked**, `r5.py`, `r6.py`): `skills_resolver.py:20-21` imports
`context_budget` and `spans`, and `context_store.py:30`, `mission_chat.py:36`, `agent_section.py:30` import the
group back, 19 sites one way and 5 the other. `installed_skills.py` alone (51) cannot go down to skills either:
lines 21-22 import `skills_context` and `skills_resolver`. Stays; a rider of about 300 lines.

## realms (29 files / 5,285): four jobs. Split along the parts the folders already draw.

| job | folder | lines |
|---|---|---:|
| Adopt, leave, share into and send reviewed requests to a realm | `realms/membership/` (`requests.py`, `realm_verbs.py`, `realm_selection.py`, `realm_params.py`, `realm_adopt.py`, `realm_leave.py`, `realm_sharing.py`, `skill_share.py`, `skill_repoint.py`) + door | 1,441 |
| Give a realm that turned local its own keys, agents and commit | `realms/rekey/` (7 files) | 1,530 |
| Put unpublished changes back to the realm's version | `realms/revert/` (6 files) | 1,845 |
| Put a ready-made folder on the web | `realms/publishing/` (`push.py` 435) | 469 |

The lower landing's cut left realms as "adopt, leave, share, requests, re-key, revert and publishing": a list of
verbs. Re-key and revert share no import with each other or with publishing (**checked**, `r3.py`): the only edges
between the four are membership -> rekey 12 sites, membership -> revert 2, membership -> publishing 2. One way.

Split, in realms' slot, lowest first: **`realm-rekey`** (1,530, `agent_runtime/realm_rekey/`), **`realm-revert`**
(1,845, `agent_runtime/realm_revert/`), **`realm-publishing`** (469, `agent_runtime/realm_publishing/`),
**`realms`** (1,441, keeps the id, the `runtime.realm.*` calls and the `harness realm *` commands;
`harness realm sync revert` goes to realm-revert, `runtime.realm.agent_rekeys.resolve` to realm-rekey).
Repoints from outside: 19 sites / 7 files, 3 / 2, 2 / 1.

Riders staying: `realm_rekey_triggers.py` (306) is called by serve-process (above; legal).
`rekey/realm_rekey_journal.py` L1-104 is the adopt flow's owner binding, used by `realm_adopt.py` (downward after
the split). `skill_share.py` + `skill_repoint.py` (about 300) write the skills store for a realm share; they import
realm-sync, so they cannot go down to skills.

## skills (28 files / 4,982): two jobs. Split out `skill-review`.

| job | files | lines |
|---|---|---:|
| Find, resolve, install and show skills | resolution (`resolution.py`, `root_registry.py`, `root_freshness.py`, `scan.py`, `frontmatter.py`) 858, `pointers.py` 207, `policy.py` 164, `content_hash.py` 148; shipped skills (`install.py`, `freshness.py`) 649, `external_links.py` 282; `publishability.py` 550, `inventory.py` 202; the agent-facing tools (`search.py`, `inspection.py`, `view_result.py`, `queued.py`, `activity.py`, `selection.py`, `prompt_index.py`, `workspace.py`, `refusals.py`) 879; door 183 | 4,122 |
| Hold the background review's skill changes until the owner approves | `review_gate.py` 113, `review_pending.py` 150, `review_changes.py` 344, `review_words.py` 88, `review_prompts.py` 165 | 860 |

**checked**: the five review files import no other skills module and no other skills module imports them (zero
edges both ways, `r5.py`; I read every import statement in the five). They work on upstream's write-approval store
and skill ledger, not on the fork's resolver.

Split: **`skill-review`** (860). Job: holds a background review's shared-skill write until the owner approves it,
and records which turn it came from. Home `agent_runtime/skill_review/`. Sits beside skills in its slot (either
order; no edge). Repoints: 10 sites in 2 fork files (`rpc_methods/skills_pending.py`,
`harness_parts/skills_pending_commands.py`) plus the plugin hooks.

A second split, **shipped skills** (`install.py`, `freshness.py`, `external_links.py`, 931), does not hold as a
file move: shipped -> resolver 6 sites, and `publishability.py:397` lazily imports `install.HARNESS_SKILLS` back.
The cut: move that one table to a file the resolver side owns. Widening the part to take `publishability.py` and
`inventory.py` leaves no back edge (`r6.py`: 17 sites, all shipped -> resolver) but joins the share check to the
installer, which is not one job. Not recommended now; skills at 4,122 stays flagged.

## workspaces (25 files / 4,968): two jobs and two riders.

| job | files | lines |
|---|---|---:|
| A workspace's repository slots: the slot document, this machine's fill, setting a repo up, the context an agent's turns load from its slots | `slots/` bar the two git files, `manage/workspace_categories.py` 308, `announcements.py`, `locations.py`, doors | 4,072 |
| Who may read or change a workspace or a realm | `access.py` | 402 |
| rider: which agents a workspace's roster shows | `manage/workspace_scope.py` | 201 |
| rider: git helpers | `slots/git_remote_adopt.py` 181, `slots/git_line_endings.py` 112 | 293 |

**checked** (`r5.py`): `access.py`, `workspace_scope.py` and the two git files import nothing else in workspaces
and nothing else in workspaces imports them. Four disjoint islands.

- **`workspace-access`** (402). Job: the one account access rule for a workspace or a realm. Home
  `agent_runtime/workspace_access/`. In workspaces' slot, lowest. It imports store and realm-kit's membership
  and revocation (after the realm-kit split: realm-membership and realm-kit, both still below). It cannot go
  lower than this slot (`access.py:307` imports realm-kit; `rehome -> store` shows 5 upward sites). Repoints: 40
  sites in 16 files.
- `workspace_scope.py` (201) answers which persona instances a workspace's roster advertises; it reads no
  workspace data. It belongs to **agents** (the roster). Clean there (**checked**, `r7.py`: imports only
  vocabulary; all 20 importing files are in agents or above). end-state-lower-target-map-2026-12-20 listed it as "stays"; this is a
  by-job change to that line. 26 sites.
- `git_remote_adopt.py` + `git_line_endings.py` (293) go to **`realm-git`**. end-state-lower-target-map-2026-12-20 already had
  `git_remote_adopt.py` moving to realm-kit; on main it is still in workspaces. Clean (**checked**, `r6.py`). 14
  sites in 5 files.

The 4,072 that stay are one job (slots). `persona_slots.py` L341-417 (prompt de-dup) and
`workspace_categories.py` (categories and guidance) are the nearest to riders; both are read by the slot context
path. A plainer id for what is left is `workspace-slots`; a naming call.

## install-and-update (38 files / 4,348): three jobs. Split in three.

The feature is the fork's carve-outs from upstream's install, start and update files, grouped by where they came
from. By job (**listed**; the three-way import walk **checked**, `r5.py`: no edge between the three parts, only
`namespace_bootstrap.py:217` reaching its own door):

| job | files | lines |
|---|---|---:|
| What the `hermes` command does before it runs a command | `boot_clock.py` 211, `bytecode_sweep.py` 213, `profile_bootstrap.py` 146, `gettext_find_memo.py` 60, `read_only_invocation.py` 50, the declared plugin commands (5 files) 517, `launch_relaunch.py` 83, `interpreter_abi.py` 73, `borrowed_home.py` 85, `dependency_borrow.py` 192, `child_interpreter.py` 32, `namespace_bootstrap.py` 220, `qa_provider_pool.py` 102, `registry_write_fence.py` 160, `desktop_secure_store.py` 155, `version_info_cache.py` 341, `windows_console.py` 19, door 169 | 2,828 |
| Install Hermes on this machine | `downstream_cli.py` 141, `install_method.py` 36, `path_setup.py` 311, `windows_env.py` 119, `postinstall_flags.py` 29, `kept_launcher_refresh.py` 138, `gateway_windows_launcher.py` 112, `default_extras.py` 96, `python_flavor.py` 60, `worker_exit.py` 25, `utf8_console.py` 22, `base_profile_config.py` 37 | 1,126 |
| Check an update is safe and say what restarted | `update_history.py` 134, `update_inventory_history.py` 64, `update_restart_truth.py` 143, `update_fleet_roster.py` 53 | 394 |

Split, in the slot, any order (no edges): **`command-start`** (2,828, keeps the folder `hermes_cli/fork_install/`
under the new id, the fewest files moved; or `hermes_cli/fork_start/` if the folder name should follow),
**`hermes-install`** (1,126, `hermes_cli/fork_postinstall/`, the `postinstall` command), **`hermes-update`**
(394, `hermes_cli/fork_update/`). The fork callers are upstream files' fork lines (`main.py`, `pm/*.py`,
`update_cmd*.py`), so the repoint is in those lines, not in fork modules.

`command-start` is one job by when it runs, and under 3.5k. Its riders: `version_info_cache.py` (341, read only by
`version_info.py`) and `boot_clock.py` (read by serve-process, above; legal).

## office (18 files / 4,133): one job, one rider. No split.

Job: where each agent sits on the office floor and the surfaces on it. Groups (**listed**): local writes 2,160
(`store.py`, `actor_writes.py`, `surface_writes.py`, `guards.py`, `files.py`, `noop.py`, `normalize.py`,
`models.py`, `changes.py`, `locations.py`, `defaults.py`); placing unaimed items 320 (`layout_policy.py`); retire
and orphan archival 386 (`archive.py`); the realm hooks 513 (`adoption.py`, `conflicts.py`); the read projection
166; door 155. `adoption.py` and `conflicts.py` are the office's own data under a pull, called by realm-families
from above, and `store.py:49,51` imports them: they stay.

Rider: the prefab shelf (`prefabs.py` 289, a separate profile store). Nothing in office imports it and it imports
only `locations.py` (**checked**). An `office-prefabs` split is clean if the owner wants the job line to lose its
"and the prefabs you save"; I do not recommend a 289-line feature for it.

## mcp (15 files / 3,891): one job. No split.

Job: which MCP servers a run may use. Decide (`admission/resolve.py`, `outcomes.py`, `declarations.py`,
`vocabulary.py`, about 1,280), register and meter the admitted ones (`registration.py`, `transport.py`,
`resident.py`, `call_budget.py`, `release.py`, 1,408), tell the agent what it did not get (`lane.py`, 443)
(**listed**). Riders (488, **checked** one-way: `registration.py:98 -> environment`): `server_templates.py` 336,
`environment.py` 112, `guardrail_names.py` 40.

## observability (19 files / 3,793): two jobs. The health envelope leaves.

| job | files | lines |
|---|---|---:|
| Timing evidence of a turn: write the receipts, read them back | the receipts (`conversation.py`, `transport_phase_trace.py`, `send_window_receipt.py`, `stream_gap_receipt.py`, `transport_dispatch_evidence.py`, `codex_stream.py`, `agent_init.py`, `send_prep_receipt.py`, `context_build_receipt.py`, `turn_context_timing.py`, `receipt_sink.py`, `receipts.py`, `correlation_acceptance.py`), the read-back tools (`agent_log_files.py`, `turn_timing_census.py`, `turn_latency_check.py`, 656), door | 3,261 |
| Mission Control's health envelope: runs, incidents and events summed into interventions | `health.py` 475, `incidents.py` 57 | 532 |

**checked**: `health.py` measures no time. `build_observability` (L32) takes runs, incidents and events and
returns interventions, severities and display rows; it imports only vocabulary, store and `incidents.py`. Neither
file imports the timing code nor is imported by it. Its two callers are harness-cli (`read.py`,
`runtime_commands.py`).

Re-home: `health.py` + `incidents.py` (532) to **console** (the Mission Control strip). Clean at console, and at
any slot from store up (**checked**, `r6.py`). 2 sites. If the owner prefers not to grow console, it holds equally
as its own `run-health` feature in observability's slot.

## peer-calls (17 files / 3,807): one job. No split.

Job: one device's engine calling another's. The pair call 1,492 (`pair_call/`), the phone's grants 330
(`grants.py`), the reverse lane 1,260 (`reverse_lane/`), the gateway hello's credential table 382
(`serve_gateway_credentials.py`), the peer dial 295 (`dial.py`). Edges run reverse lane -> pair call -> grants and
credentials, one way (**checked**, `r5.py`); `reverse_lane/lanes.py` owns `PairCalls` and routes its hellos, so
the two are one mechanism, not two jobs. Rider: `dial.py` is a devices job by subject but imports
`serve.client` (`dial.py:231`), above devices; stays.

## Fit the plan: which landing moves what

All 13 features are already at their final homes (LL and B have landed), so every split here is its own move;
no pending landing (A, C, D, E) moves any of these files, and none of these moves touches a folder those landings
move. Each file moves once.

| move | lines | when |
|---|---:|---|
| store -> `runtime-config`, `secret-files` | 3,272 | own move; before A is cheapest (142 repoint sites, many in files A / C / D will move anyway) |
| realm-kit -> `realm-git`, `realm-membership`; workspaces' two git files into `realm-git` | 3,366 | own move, one landing |
| realms -> `realm-rekey`, `realm-revert`, `realm-publishing` | 3,844 | own move |
| skills -> `skill-review` | 860 | own move |
| workspaces -> `workspace-access` | 402 | own move, after the realm-kit split (it imports the membership door) |
| `workspace_scope.py` -> agents | 201 | rides A (the "into agents" step), so agents' folder is edited once |
| install-and-update -> `hermes-install`, `hermes-update` leave `fork_install/`; `command-start` keeps the folder under the new id | 1,520 | own move (if `hermes-install` keeps the folder instead, 3,222 move) |
| `health.py`, `incidents.py` -> console | 532 | own move, after A's chat-views step has taken its files out of console |

Total re-homed: 2,131 + 1,141 + 2,452 + 621 + 293 + 1,530 + 1,845 + 469 + 860 + 402 + 201 + 532 + 1,126 + 394
= **13,997** lines (counting `hermes-install` and `hermes-update` as the two that leave `fork_install/`;
`command-start` moving instead makes it 15,699).

## Owner questions

1. **store keeps the event log?** Recommend yes for now: split out `runtime-config` and `secret-files` (clean file
   moves), and leave the log with the record files at 3,731. A separate `event-log` needs the event paths cut out
   of `locations.py` first; file that as a cut row if you want the log alone.
2. **Small features when the job is distinct?** `realm-publishing` (469), `workspace-access` (402),
   `hermes-update` (394), `realm-membership` (621). Recommend yes: each has one caller set and no import shared
   with its old neighbours, and the alternative is a parent whose job line needs "and".
3. **The health envelope: console or its own `run-health`?** Recommend console (it is Mission Control's read, 532
   lines, two callers). Either holds downward.
