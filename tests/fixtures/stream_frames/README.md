# Stream-frame contract goldens (cross-repo)

Golden `hermes harness stream` frames shared with the EterniaLauncher repo,
which commits **byte-identical copies** under `test/fixtures/harness_stream/`
and parses them through its real decode + read-model pipeline
(`mission_stream_contract_fixture_test.dart`).

## Which files are generated, and which are hand-maintained

`MANIFEST.sha256` pins **nineteen** files, but
`scripts/generate_agent_runtime_stream_fixtures.py` writes only **eleven**. The
split is structural, not an oversight, and the script names both halves
(`GENERATED_FRAME_FILES` / `PINNED_ONLY_FILES`).

> **CROSS-STACK COPY STATUS (w1127m-hmredfix, 2026-12-03) — launcher copy OWED, bytes only.**
> The committed goldens had gone stale on `core.decision_contract_hash` (row
> `RT-PKG-EVERY-LANE-CAN-REWRITE-THE-LAYER-BASELINE-AGAIN`), and `delta_agent_create_narrow_profile.json` also on
> the lean chat lists (3fb39eb923): its bound channel's `history` carries `messages_evicted`, and its
> `persona_chat_history` row spells `messages` earlier. Regenerated `delta.json`, `delta_agent_create_narrow_profile.json`,
> `delta_batch.json`, `hydrate.json`, `hydrate_authoritative_same_offset.json`, `hydrate_running_work_owner.json`,
> `hydrate_stale_first.json` and `MANIFEST.sha256`; Eternia already parses `messages_evicted`, so its copy in
> `test/fixtures/harness_stream/` is bytes only.

> **CROSS-STACK COPY STATUS (w1124b-hermespush, 2026-11-24) — launcher copy landed with this change, bytes and a parse.**
> The `running_work` section carries `pending_approvals` (row `RT-FU-A-PENDING-APPROVAL-ARRIVES-AS-AN-UPDATE`), empty
> in every golden, and the decision-contract hash moved for the two `running_work.approval_*` events. Regenerated
> `delta.json`, `delta_agent_create_narrow_profile.json`, `delta_batch.json`, `hydrate.json`,
> `hydrate_authoritative_same_offset.json`, `hydrate_running_work_owner.json`, `hydrate_stale_first.json`,
> `persona_chat_turn.json`, `running_work.json` and `MANIFEST.sha256`, mirrored in Eternia's
> `test/fixtures/harness_stream/` in the same change; Eternia parses the key (`HarnessRunningWork.pendingApprovals`).
> The frame's chat rows also carry `clarify_token`; no golden holds a chat row, so no byte shows it.

> **CROSS-STACK COPY STATUS (w1122g-readiness, 2026-11-22) — launcher copy landed (Eternia `e6f655cd18`), bytes only.**
> Agents are readied on demand (owner 2026-11-22): every `agents` row carries `home_agent` (hermes' pick of Home's
> agent), and an agent no one asked for reads `profile_readiness: "not_checked"` with null tool scalars. So
> `patch_agent_create.json` and `delta_agent_create_narrow_profile.json` move; Eternia parses `not_checked` and
> `home_agent` from its tolerant landing on. Those two and `MANIFEST.sha256` are mirrored in `test/fixtures/harness_stream/`.

> **CROSS-STACK COPY STATUS (w1118a-pick, 2026-11-22) — launcher copy OWED, bytes only (Eternia row `MC-FU-ETERNIAS-STREAM-GOLDENS-CARRY-THE-PLACEMENTS-NEW-ANNOUNCE`).**
> Every placement now announces `persona_instance.created` beside its create upsert (row
> `RT-FU-A-CHAT-OPENED-ON-AN-AGENTS-BARE-NAME-NO-LONGER-MAKES-A-HELD-ROW`), and the event is a covered domain event, so
> the create batch stays a patch frame. `patch_agent_create.json` gains it in `events[]` (`coalesced_count` 7),
> `delta_agent_create_narrow_profile.json` carries it in its batch, and `patch_coverage_manifest.json` (hand-pinned) lists
> it in `covered_domain_events`. Eternia's fold ignores `events[]`, so the copy is bytes only: copy those three and
> `MANIFEST.sha256` into `test/fixtures/harness_stream/`.

> **CROSS-STACK COPY STATUS (w1118a-hstream, 2026-11-20) — launcher copy OWED, and it needs a fold first (row `RT-FU-ADDING-AN-AGENT-SENDS-EVERY-OPEN-ETERNIA-A-FULL-REFRESH`).**
> Regenerated; the generator runs clean again with its no-demote assert. Three reasons moved bytes.
> (1) An agent create now writes the new agent's own persona (03a63a0010), and its `persona.updated` rides beside a
> new `persona` patch: a complete `agents` row stamped `created: true`, keyed by `persona_id`. `persona.updated` is
> covered only for a subscriber declaring `persona` (token-gated, like `scope`). So `patch_agent_create.json` gains a
> third patch row (`persona`, first), `coalesced_count` 6, and the `events[]` key hrt3 owed (now three events:
> `persona.updated`, `persona_instance.chat_opened`, `office.actor.upserted`); `delta_agent_create_narrow_profile.json`
> carries the new persona in `core.agents` and the instance re-pointed at it. (2) `core.decision_contract_hash` moved
> (registry edits on main that did not regenerate) in every core-carrying golden. Copy `delta.json`,
> `delta_agent_create_narrow_profile.json`, `delta_batch.json`, `hydrate.json`, `hydrate_authoritative_same_offset.json`,
> `hydrate_running_work_owner.json`, `hydrate_stale_first.json`, `patch_agent_create.json`, `patch_coverage_manifest.json`
> (hand-pinned: `persona.updated` joins `covered_domain_events`, with a `persona` upsert case and a `persona.edit` refresh
> case) and `MANIFEST.sha256` into `test/fixtures/harness_stream/`. The `persona` row is an entity Eternia's fold does not know yet
> (`patch_unknown_entity`): the copy lands WITH the Eternia fold that upserts it into `agents` and declares `persona`.

> **CROSS-STACK COPY STATUS (w1118a-hrt3, 2026-11-20) — NOT regenerated; launcher copy owed at the next regeneration (row `RT-ANOTHER-REMOVAL-REACHES-ETERNIA-ONLY-WHEN-ITS-BATCH-FALLS-BACK`).**
> A patch frame now carries its batch's covered domain events as `events[]` (the `delta_batch_frame` entity shape),
> present only when the batch holds one. `patch_agent_create.json`'s batch holds two (`persona_instance.chat_opened`,
> `office.actor.upserted`), so its next regeneration adds that key; the hand-pinned `patch*.json` hold rows only and do
> not move. It was not regenerated here because the generator stops on origin/main before it (the create trail now
> starts with `persona.updated`; red on main, not this lane's). Eternia reads the key through
> `hermes_stream_event_announcements.dart` and its fold ignores it, so the copy is bytes only.

> **CROSS-STACK COPY STATUS (w1114a-hmainred-b, 2026-11-15) — launcher copy OWED (row `FH-MAIN-LANDING-GATE-RED-AT-1633EC8F55`).**
> One generated golden moved for one reason: `094fd6b446` (RT-MISSION-CHAT-PROMPT-NAMES-SESSION-SEARCH-AS-DIRECT)
> added the `tool_call` route clause to the Mission Control operative rules without regenerating, so the
> operator-channel-rules block reads 9782 chars (was 9667) with a new content sha256. Copy
> `delta_agent_create_narrow_profile.json` and `MANIFEST.sha256` into `test/fixtures/harness_stream/`.

> **CROSS-STACK COPY STATUS (w1112b-turnapp, 2026-11-12) — mirrored on launcher branch `wave/w1112b-turnapp`, landing right after this one (row `FH-STREAM-GOLDENS-RED-ON-MAIN-20261112`).**
> Seven generated goldens moved for one reason: `core.decision_contract_hash` went
> `313d619c…` → `04fa3b83…` when `6db8a4213e` (realm re-key) added two lines to
> `agent_runtime/vocabulary/event_contracts.py` without regenerating. Copy `delta.json`,
> `delta_agent_create_narrow_profile.json`, `delta_batch.json`, `hydrate.json`,
> `hydrate_authoritative_same_offset.json`, `hydrate_running_work_owner.json`,
> `hydrate_stale_first.json` and `MANIFEST.sha256` into `test/fixtures/harness_stream/`.

> **CROSS-STACK COPY STATUS (w1112b-hm-ws, 2026-11-12) — launcher copy OWED (launcher task `TASK-MANAGE-WORKSPACE-GENUI`; lane w1112b-ws).**
> Eight generated goldens moved, for three reasons. Every core-carrying frame gained top-level
> `default_realm_id` (`null` in the fixture — no realm; RT-ACCOUNT-DEFAULT-REALM). Each `workspaces[]`
> row gained `tasks_running` / `needs_you` / `last_activity_at` (`null` — no engine read;
> RT-WORKSPACE-SUMMARY-ACTIVITY). And the persona `toolsets` lists gained `browser-use`
> (FH-HARNESS-CORE-BROWSER-AFTER-V0231, `d572176d5c`, which landed without regenerating). Copy
> `delta.json`, `delta_agent_create_narrow_profile.json`, `delta_batch.json`, `hydrate.json`,
> `hydrate_authoritative_same_offset.json`, `hydrate_running_work_owner.json`, `hydrate_stale_first.json`,
> `patch_agent_create.json` and `MANIFEST.sha256` into `test/fixtures/harness_stream/`.

> **CROSS-STACK COPY STATUS (w1104a-wsabsorb2, 2026-11-04) — launcher copy OWED (launcher row `MC-WS-ABSORB-WIRE`).**
> One generated golden moved for one reason: the workspace row lost `project_ids` and
> `project_assignment_revision` (RT-WS-ABSORB-RETIRE-PROJECT — the workspace absorbed Projects). Copy
> `delta_agent_create_narrow_profile.json` and `MANIFEST.sha256` into `test/fixtures/harness_stream/`.

> **CROSS-STACK COPY STATUS (w1101f-h, 2026-11-02) — launcher copy OWED (launcher row `MC-HARNESS-STREAM-TASK-BOUND-PRUNE-MIRROR`).**
> Six generated goldens moved for one reason: RT-TASK-BOUND-WIRE-PRUNE took
> `current_task_id` off `persona_instances` rows, `kind` / `live_mission` off
> `persona_chat_history` rows and `task_id` off `persona_chat_trace` /
> `operator_channels` rows and conversations. The same regeneration settles the
> `visible_message_count` key RT-CHAT-VISIBLE-MESSAGE-COUNT (`32d8b80fa3`) added to
> `persona_chat_history` rows without regenerating. Copy
> `delta_agent_create_narrow_profile.json`, `hydrate_authoritative_same_offset.json`,
> `hydrate_running_work_owner.json`, `hydrate_stale_first.json`, `patch_agent_create.json`,
> `persona_chat_turn.json` and `MANIFEST.sha256` into `test/fixtures/harness_stream/`.

> **CROSS-STACK COPY STATUS (w1101d-h-misc, 2026-11-01) — mirrored on launcher branch `wave/w1101d-h-misc-mirror`, landing with this one.**
> One generated golden moved for one reason: each
> `core.prompt_observability.chat_contexts[]` row gained `workspace_context_receipt`
> (`null` in the fixture — no turn ran; RT-SLOT-RECEIPTS-IN-PROMPT-CONTEXT, hermes
> `3e74d28861`). Copy `delta_agent_create_narrow_profile.json` and `MANIFEST.sha256`
> into `test/fixtures/harness_stream/`. The same launcher change settles the
> msg-b note's owed `work_list_empty.json` + response-envelope manifest copy.

> **CROSS-STACK COPY STATUS (msg-b, 2026-10-19) — launcher copy OWED.**
> Every core-carrying golden moved for one reason: `running_work.sources` gained
> `messaging_turn` (p10-messaging M4). Copy the nine moved frames and
> `MANIFEST.sha256` into `test/fixtures/harness_stream/`, and `work_list_empty.json`
> with the response-envelope manifest.

> **CROSS-STACK COPY STATUS (w5-sched, 2026-10-18) — launcher copy OWED.**
> Every core-carrying golden moved for one reason: `running_work.sources` gained
> `scheduled_turn` (RT-SCHEDULE-TURN-RUNNING-WORK). Copy the nine moved frames and
> `MANIFEST.sha256` into `test/fixtures/harness_stream/`, and `work_list_empty.json`
> with the response-envelope manifest.

> **CROSS-STACK COPY STATUS (w2-agent, 2026-10-18) — launcher copy OWED.**
> One generated golden moved: the persona row's `autonomy` default reads
> `propose_only` where it read `review` (RT-AUTONOMY-APPLY-WITH-REVIEW — the field is
> typed by `AutonomyLevel`, `review` an alias of `propose_only`). Copy
> `delta_agent_create_narrow_profile.json` and `MANIFEST.sha256` into
> `test/fixtures/harness_stream/`.

> **CROSS-STACK COPY STATUS (opus-toolvis-decl, 2026-10-08) — mirrored at launcher `9292e9971c` (287 passed over the 24 test files reading `test/fixtures/harness_stream`).**
> Two generated goldens moved for one reason: every persona-instance row's
> `toolset_declaration` lost `persona_list` and gained `issues` / `unknown`
> (tool-visibility split slice 1 — the persona-level `toolsets` list was deleted;
> the declaration types read faults and unknown names). Copy
> `delta_agent_create_narrow_profile.json`, `patch_agent_create.json` and
> `MANIFEST.sha256` into `test/fixtures/harness_stream/`.

> **CROSS-STACK COPY STATUS (h-turn1-c, 2026-10-05) — mirrored in the same wave.**
> `persona_chat_turn.json` is new (plan h-turn1 §2 C1: one chat root's turn
> sections — history row, operator channel, instance row, `running_work` — with
> `base_offset` / `watermark`, the frame a subscriber declaring the
> `persona_chat_turn` token gets for a turn batch instead of a core). Its row sits
> between `delta_agent_create_narrow_profile.json` and `patch.json`. No other
> golden moved. Launcher copy: `persona_chat_turn.json` + `MANIFEST.sha256`.

> **CROSS-STACK COPY STATUS (hb-b, 2026-10-04) — OPEN, launcher mirror OWED.**
> One generated golden moved for one reason: each `core.workspaces[]` row gained
> `repo_slots` (`{"slots": {}, "reported_at": null}` in the fixture — every
> declared slot's name + this machine's last-known `bound_here` / `status` /
> `checkout`; additive, contract 54 KEPT — see the ledger in
> `docs/agent-runtime-harness/02-runtime-data-and-shapes.md`). Copy
> `delta_agent_create_narrow_profile.json` and `MANIFEST.sha256` into
> `test/fixtures/harness_stream/`.

> **CROSS-STACK COPY STATUS — mirror current as of launcher `bdd24dccbb` (2026-10-04)**,
> which mirrored hermes `01d29e1665`: every file this manifest pins, and
> `tests/fixtures/builds/build_rows.json`, is byte-identical to the launcher's
> `test/fixtures/harness_stream/` (blob-hash compare, 2026-10-04). That settles the
> AX2, S0a, C1h-bis, w18/hb, w5-rt, w6-hm, h-jobvis and hb-a H4 notes; their rulings
> live in the "54 KEPT" ledger in `docs/agent-runtime-harness/02-runtime-data-and-shapes.md`.

> **CROSS-STACK COPY STATUS (WS1, 2026-09-01) — settled in the same landing.**
> The instant-workspace-switching wave's `scope` fold entity adds
> `patch_scope.json` (a workspace switch as ONE patch frame: a single `scope`
> upsert carrying both pointers, `coalesced_count` 2 because the paired
> `workspace.activated` rides the batch and folds to nothing) and moves
> `patch_coverage_manifest.json` again — `workspace.activated` and
> `realm.activated` join `covered_domain_events`, with two new `scope` cases.
> The new file sits between `patch_office_surface.json` and
> `patch_coverage_manifest.json`, because
> `tool/test_quality/check_producer_contracts.py` compares manifest line ORDER
> before it hashes anything.
>
> **Seven generated goldens moved bytes in the same regeneration, and NOT
> because of WS1.** Their `core.decision_contract_hash` was stale: the committed
> value was `b941dae…` while the live event registry has produced `b6985ac…`
> since some earlier landing regenerated nothing. The byte pin could not see it
> — `test_stream_contract_fixture.py` compares each golden against
> `MANIFEST.sha256`, and both sides of that comparison were equally stale, which
> is the same "green while they disagree" shape this file's notes exist to
> prevent, one level in. Regenerating in WS1's landing is what makes the goldens
> reproducible from the generator again; the launcher mirror moves with them.


> **CROSS-STACK COPY STATUS (placement verb S0, settled 2026-08-26).**
> `patch_agent_create.json` and `delta_agent_create_narrow_profile.json` were
> added and mirrored byte-for-byte into the launcher's
> `test/fixtures/harness_stream/` in the same landing, rows inserted at this
> manifest's exact position (between `hydrate_authoritative_same_offset.json`
> and `patch.json`) because `check_producer_contracts.py` compares membership
> and line ORDER before it hashes anything. They are the first goldens built
> from a real store WRITE rather than from a seeded event log, which is why the
> generator grew three opt-in normalizations for them — see `_normalize`,
> `_REGISTRY_PROBED_VALUES` and `_FIXTURE_CREATE_OFFSET_BASE`. No existing
> golden's bytes moved.

> **CROSS-STACK COPY STATUS (BO-1, settled 2026-08-22).** `hydrate_stale_first.json`
> and `hydrate_authoritative_same_offset.json` were mirrored byte-for-byte into the
> launcher's `test/fixtures/harness_stream/` (launcher `37762bc0e`), rows inserted at
> this manifest's exact position, plus the pair's convergence case in
> `mission_stream_contract_fixture_test.dart`. The launcher's
> `tool/test_quality/check_producer_contracts.py` (note: that checker lives in the
> LAUNCHER repo, invoked with `--hermes-root`; its default mode runs this repo's
> generators — use `--no-generate` for a read-only comparison) reports both manifests
> matching. That debt is settled.

> **CROSS-STACK COPY STATUS (2026-08-16).** The O-H3 wave's two entries —
> `patch_coverage_manifest.json`'s changed bytes and the new
> `patch_delete_gesture.json` — were mirrored into the launcher by
> `04e5b14e6` / `cdc481040`, so that debt is settled.
>
> D3 (the foldable `persona_instance` create) moves
> `patch_coverage_manifest.json` once more: it gains a
> `persona_instance.create` case beside `office.actor.create`. No generated
> frame moves, because `created` was already an optional key on the
> `state.patched` contract, so `decision_contract_hash` does not shift. The
> launcher copy and BOTH `MANIFEST.sha256` files are updated in the same
> cross-stack change and verified by hashing from both sides — a manifest
> updated on one side only leaves both repos green while they disagree, which
> is the exact drift this note exists to prevent.
>
> WV-H3 (the foldable office SURFACE write, 2026-08-16) adds
> `patch_office_surface.json` and moves `patch_coverage_manifest.json` again:
> `office.surface.updated` joins `covered_domain_events`, the old
> `office.surface.write` case becomes a foldable `office_surface` upsert with a
> bundled frame, and an `office.surface.created` case records the half that
> stays uncovered. Both `MANIFEST.sha256` files move in the same cross-stack
> change, and the ORDER moves with them — the new file sits between
> `patch_delete_gesture.json` and `patch_coverage_manifest.json`, because
> `tool/test_quality/check_producer_contracts.py` compares manifest line order
> BEFORE bytes.

| File | Origin |
| --- | --- |
| `hydrate.json`, `delta.json`, `heartbeat.json`, `delta_batch.json` | **Generated.** Built from a **seeded isolated runtime root** (empty store + two `state.reconciled` events) by the current production frame builders — never from a live store. |
| `hydrate_running_work_owner.json` | **Generated.** A second hydrate frame, taken after the same isolated root is seeded with one persona instance and two background delegations — one spawned from that instance's chat root, one from a plain CLI session. It is the cross-repo pin for `running_work.rows[].owner`, and it exists because the launcher's Activity surface **groups by owner**: a null owner does not make work late, it makes it invisible. Both halves are golden — the owned row names its agent, the unowned row ships an **empty** owner rather than a guess. `pid` / `elapsed_seconds` are normalized (this run's process and wall clock); `status` / `pid_verified` deliberately are **not** — the seed clears the spawn baseline so every platform agrees on `unknown` / `false`. |
| `running_work.json` | **Generated.** The w4-stream section frame `StreamSession.flush` ships ALONE when a batch ends a chat turn: `type:"running_work"`, `schema_version`, `generated_at`, `as_of_offset`, `running_work` — and **no `watermark`**, because it is an overlay of one section on the held core and must never move a consumer's sequence. Read on the same seeded root right after `hydrate_running_work_owner.json` and at its offset, so its section IS that hydrate's section (pinned value-level). Paired with `hydrate.json` (offset 0, no rows) it is the overlay that applies; paired with the owner hydrate (same offset) it is the one that must change nothing. |
| `hydrate_stale_first.json`, `hydrate_authoritative_same_offset.json` | **Generated, and the only goldens that are a PAIR.** EG-3.1's mismatch half taken off the real producer: frame 1 wraps `core_cache.take_stale_first_core`'s labelled core (`freshness.state="stale"`, `core_stale:true`, `core_source:"cache"`), frame 2 is a real gated rebuild (`freshness.state="fresh"`, no `core_stale`, `core_source:"rebuilt"`), and **both carry the same `watermark.event_offset`** because the store's log is idle between them. That equality is the contract: the launcher's ordinary sequence gate is strict `>`, so only `MissionReadModel.staleHeldAwaitsAuthoritative` lets frame 2 land, and a producer that deduped the same-offset re-hydrate would freeze every launcher on a stale canvas. The mismatch is arranged by re-persisting the seeded persona-instance row — a real durable write that appends **no** event, which is both why the fingerprint misses and why the offsets stay equal. They also pin the producer's non-stale token as `fresh` on real bytes for the first time. |
| `patch_agent_create.json`, `delta_agent_create_narrow_profile.json` | **Generated, and the second PAIR here.** The placement verb's S0 (hermes `docs/agent-runtime-harness/06-office-and-board.md`; the plan file this cell used to cite shipped and was deleted 2026-08-27): ONE real `perform_agent_create` against a seeded workspace, rendered through `stream._batch_frames_with_liveness` — the promotion decision itself — for two different subscribers. Frame 1 is what a client declaring the launcher's own `kMissionFoldDeclaredEntities` receives: ONE `patch` carrying the `persona_instance` and `office_actor` creates, both stamped `created: true`, `coalesced_count` 4 because the two paired domain events ride the batch and fold to nothing. Frame 2 is the SAME batch seen by a subscriber declaring only the historical `{persona_instance, incident}` — the full-core demote `accepted_fold_entities`' intersection forces on the whole room the moment one narrow client joins it. Neither says anything alone: the pair's contract is that the promotion decision is the SUBSCRIBER's declaration and nothing else about the create. They are the only goldens built from a real store write, so three values are pinned rather than measured — the event-log byte OFFSETS (a create's events embed absolute paths, so the log's positions are a function of the generating machine's temp dir; the frames' contract is the strict ordering `base_offset` < every `seq` ≤ `watermark`, which the rank map preserves), the four registry-probed tool scalars (`tool_count` / `blocked_tools_count` / `effective_toolsets` / `mutation_boundary`, all counted off the import-populated tool registry), and the `ts` / `last_event_ts` wall clocks. `delta.json` and `delta_batch.json` deliberately do NOT normalize those two stamps — their one-second gap is the batch's own evidence it coalesced two events — which is why the rule is opt-in per frame. |
| `patch.json`, `patch_upsert_profile.json`, `patch_remove.json` | **Hand-maintained.** S6 v2 field-patch frames carrying real wall-clock stamps (`2026-07-17T04:22:55.149761Z`, not the generator's `FIXED_TIME`) and hand-chosen `base_offset`/`seq` pairs demonstrating specific fold semantics over entities the seeded root does not contain. `patch_remove.json` is additionally **un-emittable today**: it is the `incident.closed` remove fold, and S65 de-registered that event with its last writer (`agent_runtime/patch_coverage.py` keeps it in `HISTORICAL_COVERED_DOMAIN_EVENT_TYPES` so an old replayed batch still classifies the way the launcher folded it). Regenerating it would mean resurrecting a retired lane. |
| `patch_delete_gesture.json` | **Hand-maintained.** The office fold-promotion milestone (O-H3, 2026-08-16): the DELETE gesture's coalesced batch as one patch frame — a `persona_instance` remove beside an `office_actor` remove, `coalesced_count` 4 because the two paired domain events ride the batch and fold to nothing. Pinned rather than generated for its siblings' reason (the seeded isolated root has no office surface and no retired placement), and it carries the MIXED batch on purpose: one frame, one watermark, both removes, which is the pairing the office sink's old filtered forwarding broke. |
| `patch_office_surface.json` | **Hand-maintained.** The office write-verbs milestone (WV-H3, 2026-08-16): a FOLDER change as one patch frame — a single `office_surface` **subset** upsert carrying the three fields `update_surface` moves, `coalesced_count` 2 because the paired `office.surface.updated` rides the batch and folds to nothing. Worth a cross-repo pin because it is the row whose shape the two sides could most easily disagree about in silence: it MERGES onto the office row, unlike its `office_actor` sibling's complete-row replace, so a launcher folding it as a replace would drop the actor list on every folder rename with nothing on the producer side able to see it. |
| `patch_scope.json` | **Hand-maintained.** The instant-workspace-switching milestone (WS1, 2026-09-01): a WORKSPACE SWITCH as one patch frame — a single `scope` **upsert** carrying BOTH pointers, `coalesced_count` 2 because the paired `workspace.activated` rides the batch and folds to nothing. `scope` is the first entity here that is not a keyed table row: it writes two TOP-LEVEL core scalars (`active_workspace_id` / `active_realm_id`), and every per-row `active` flag the launcher renders is DERIVED from them at parse time rather than sent — so these bytes are what make "the patch and the core flip the same flags" checkable on both sides instead of a shared intention. The second pointer is the one a reader will want to argue about: a plain workspace switch does not move the realm, and the row carries it anyway. That is the contract (both, always), and this fixture states it in bytes. Pinned rather than generated for its siblings' reason — the seeded isolated root has no realm and no second workspace to switch between. |
| `patch_coverage_manifest.json` | **Hand-maintained.** Not a frame at all — the S7-A coverage table. |

The hand-maintained ones are validated by **shape + live-classifier agreement**
(`test_stream_patch.py`), not by byte-regeneration. Editing one is a hand edit
under the update rule below; the generator only hashes them.

- Regenerate the ten with
  `python scripts/generate_agent_runtime_stream_fixtures.py`; it calls the
  current production builders and normalizes only volatile timestamps, timings,
  the temporary root spelling, and `core.repo_scopes[*].resolved`.
- **`repo_scopes[*].resolved` is a pinned fixture constant, not a measurement.**
  `snapshot._repo_scope_entry` derives it from
  `resolve_affected_repo_workdir()`, which now resolves the logical
  `eternia_launcher` / `eternia_backend` bindings through the machine-local
  `machine_roots.json` authority. The isolated generator deliberately has no
  operator bindings, while the committed fixtures preserve the production-like
  `true` values used by both repos. Normalization therefore remains necessary:
  it separates a fixture choice from the generating machine's configuration.
  The three `label` values are contractual and are **not** normalized.
- `MANIFEST.sha256` pins the bytes; `test_stream_contract_fixture.py` fails if
  either drifts.
- `delta_batch.json` pins the W1 coalescing shape (`events[]`,
  `coalesced_count`, `entity` = last event, watermark at final offset).
- `patch.json` pins the S6 v2 field-patch frame (`type:"patch"`,
  `schema_version:2`, `base_offset`, `patches[] = {seq,ts,entity,id,changed}`,
  `coalesced_count`, **no `core`**). Shipped only when
  `read_model.delta_patches` is on and the batch is fully coverable; the
  launcher folds it into its keyed tables (`mission_read_model_test.dart`).

**Update rule:** these fixtures change only in a cross-stack change that lands
hermes **and** the launcher together (regenerate, copy bytes, update both
manifests in the same change). Plan:
`EterniaLauncher/docs/archive/mission_control/2026-08-22-pre-consolidation/TRANSPORT_ENTERPRISE_PLAN_2026-07-16.md`.
