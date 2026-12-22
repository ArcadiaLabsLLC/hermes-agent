# The big final features: is each one job, does it repeat upstream, what is bloat (hermes-agent, read-only)

> Replaced 2026-12-22 by `docs/agent-runtime-harness/planned/target-modules-2026-12-22.md`: the list of features, their homes, the cuts and
> the order of landings are there. Kept for its evidence.

Lane w1220zg-hmbigfeatures, 2026-12-20. Measured on `origin/main` `6424fcc9c4` (the serve move B has landed;
`serve`, `rpc_methods`, `serve_process` are at their final homes). Nothing committed. Built on `docs/agent-runtime-harness/planned/end-state-target-map-2026-12-20.md`,
`docs/agent-runtime-harness/planned/end-state-target-map-review-2026-12-20.md`, `docs/agent-runtime-harness/planned/end-state-lower-target-map-2026-12-20.md`, `docs/agent-runtime-harness/planned/end-state-lower-target-map-review-2026-12-20.md` (final feature per file from their
appendices). Scripts: `(a scratch simulator, not kept)`.

How it was done: 21 Sonnet helpers listed jobs, upstream calls and bloat candidates per feature with file:line
(their listings, each claim marked READ or GREP, are kept in `BIG_FEATURES_listings/h_<feature>.md`); the verdicts
below are mine. I re-checked from the code the claims the verdicts lean on (marked **checked**); everything else is
a helper's read and is marked **listed**. Mechanical dead code is near zero everywhere (a name-reference scan over
all production files finds under 40 lines per feature), so the bloat here is of other kinds: code for old installs,
the same rule written twice, forwarders, and prose.

## Sizes: every final feature over about 8k lines (raw production .py lines, today's tree, files at their final feature)

| feature | files | lines | in the maps' tables |
|---|---:|---:|---|
| rpc-methods | 75 | 14,664 | yes |
| providers | 81 | 14,604 | yes |
| agents | 87 | 13,954 | yes |
| chat-turn | 57 | 13,487 | yes |
| turn-engine | 54 | 12,912 | yes |
| work | 67 | 12,861 | yes |
| chat-tools | 59 | 12,785 | yes |
| harness-cli (`hermes_cli/harness_parts/`, after serve-process left) | | 12,278 | order only |
| lens | 60 | 11,522 | yes |
| characters | 47 | 10,650 | yes |
| serve | 60 | 10,235 | yes |
| devices | 45 | 10,222 | yes |
| vocabulary (8,023 today + 1,757 arriving) | 60 | 9,780 | receiving |
| install-roots | 57 | 9,336 | order only |
| agent-lifecycle | 40 | 9,072 | yes |
| serve-process | 37 | 8,809 | yes |


## Headline

| question | answer |
|---|---|
| Is each big feature one job? | **7 of 16 are not.** providers, agents, chat-turn, chat-tools, work, install-roots hold two or more jobs that share no imports; vocabulary is a commons by design. rpc-methods, serve, serve-process, turn-engine, characters, lens, devices, agent-lifecycle and harness-cli are one job each (some with small riders that belong elsewhere). |
| Do the jobs repeat upstream? | **Almost nowhere in a way the fork can fix.** The fork already calls upstream's public functions for sign-in, credential pools, local llama, profiles, pets pixel work, steer and interrupt. Where it repeats upstream, upstream's function is private or gives a different answer (turn pipeline, method table, pairing store). The fixable repeats are small: about 0.3k lines across all 16 features (atomic writers, profile-root rule, toolset epoch counter, pid / file-stamp helpers, models.dev ids). |
| Bloat | **About 6.5k lines go** (delete or fold), plus **about 2.6k more that wait on an owner answer** (question 3), plus what `docs/agent-runtime-harness/planned/state-machine-sweep-2026-12-20.md` already filed (not recounted here). About 15k lines sit in the wrong feature and move without leaving the fork (8.5k of them are the five splits). |
| rpc-methods | **About 1,600 code lines (about 2.9k raw) are not check / call / shape**: 720 are error-code tables, 890 are domain logic, access re-checks and glue between features. 17 handlers hold more than 10 such lines each (315 lines); the rest sits in shared blocks. After the push-down rpc-methods weighs **about 11.8k raw lines** and is still one job. |
| The 15k ceiling | **Drop it as a ruling.** One job per feature is the better test, and raw lines mislead: 23% to 40% of these features is docstring and comment (serve 36%, serve-process 36%, devices 34%, characters' pipeline 40%). Keep a flag, not a limit: look again at any feature over **8k code lines** (about 12k raw) or whose job line needs an "and". |

## Per feature

Lines are raw production .py lines. "Goes" = deleted or folded away. "Leaves" = moves to the feature whose job it is.
Split checks: for every split below I walked the imports between the proposed parts with lazy door names resolved
(`BIG_FEATURES_listings/split.py`). A split is listed as clean only when edges between the parts run one way. Parts
keep their parent's slot, lowest first (runbook "A split's parts keep their parent's slot" (a)), so no outside edge
changes direction and no arm can rise; inner cycles can only fall. I did not re-run the `tl2/` simulator end to end
on these splits: it needs the new parts added to its design table, which is the split lane's first step.

### providers (81 files / 14,604): three jobs. Split out `local-models`.

| job | lines | verdict |
|---|---:|---|
| Accounts, sign-in, keys, credential choice and pool state, refusals, model and reasoning choice, usage, the Connections rows, warm connections | 8,677 | the providers job |
| Models that run on this device: `local_llama/` (1,920), `local_inference/` (802), `model_admission.py`, `managed_local_floor.py` | 3,061 | **a second job.** Nothing in it imports the rest of providers; the rest reaches it at 3 sites. `local_inference` (ONNX text embeddings and image tags) is not a model provider at all: its only production caller is `rpc_methods/local_inference.py` (**checked**) |
| Provider clients without the vendor SDKs: `sdk_free/` | 1,810 | stays: it is how a provider is called on a build that ships no SDK. Live: built at four upstream seams when `agent.provider_sdks: false`, which only `bundled-phone.yaml:71` sets (**checked**) |
| Is this Python environment whole: `runtime_environment`, `venv_integrity`, `packs`, `dependencies`, `dependency_error`, `extra_install` | 1,137 | a third job, but it does not split cleanly today: it imports `provider_refusal.py` (2 sites) while providers imports it (6). Leave it in; it is a question-3 item |

- **Split:** `local-models` ("models that run on this device: the managed llama server, small ONNX models, and the
  memory they may take"), home `local_models/`, door = today's `local_llama_*`, `local_inference_service`,
  `LocalInferenceRefused`, admission names. It sits in providers' slot, below providers. Clean: 3 edges down, 0 up.
  providers ends at about 11.5k.
- **Upstream (listed, both sides read by the helpers):** sign-in, key save, pools and local llama already call
  upstream (`auth_commands`, `credential_lifecycle`, `CredentialPool`, `LlamaServerSupervisor`,
  `resolve_runtime_provider`). Fixable repeats: `provider_env_token_remove` (35 lines) against public
  `credential_lifecycle.remove_provider_env_credential`, which also scrubs the config mirrors the fork leaves
  behind; `provider_credential_remove` (20) against public `auth_commands.release_removed_source`; `_pick_random` /
  `_pick_least_used` against public `pick_pool_entry`; `login_catalog.MODELS_DEV_LANE_IDS` (25) against public
  `agent.models_dev.models_dev_id_for` (answers differ for unlisted providers: decide which is right, keep one).
  Not fixable from the fork: `pool_verify.py` copies private `_resolve_aux_verify` (**checked**: its docstring says
  so); `set_key`'s custom-pool branch copies a private upstream function; 8 private upstream names are reached
  through doors. `PoolRotationMixin` sits first in `CredentialPool`'s MRO, so upstream's own rotation never runs and
  `request_count` is kept twice (sidecar and `auth.json`): a recorded defect candidate, not a line count.
- **Goes, about 0.4k:** unreached 45; forwarders 75; the upstream repeats above about 90; rules written twice
  inside the feature about 150 (Anthropic spend order three times in `anthropic_source.py`, the effective-provider
  id in `usage_lanes/detect.py:49` and `provider_lanes.py:27`, the "ultra when max" rule twice in `reasoning.py`);
  one-file-one-constant modules fold (243 + 182 lines in 12 files, mostly docstring).
- **Waits on question 3:** `venv_integrity.py` plus the jiter probe (409 lines for one 2026-08 incident);
  the Anthropic terminal capture in `browser_login.py` (about 120, goes when upstream's sign-in takes callbacks).
- **Landing:** not moved by LL, B, C, D or E. A carries the refusal verdict into providers (the map's L6). Land
  the deletions as cuts before A and the `local-models` move with A, so each file moves once.

### rpc-methods (75 files / 14,664): one job. 453 registered method names. See the rpc-methods section below.

### agents (87 files / 13,954): two jobs. Split out `subagents`.

| job | lines | verdict |
|---|---:|---|
| Who an agent is: persona and instance records, lookups, roster, seats and overrides, chat binding, profile binding and discovery, readiness, the shipped catalog, retire and steering records | about 12,000 | the agents job |
| An agent's child runs: inspect, steer, stop, delegation settings, skill lends (`agents/subagents/`) | 1,413 | **a second job**: no import either way with the rest of agents (checked with the split walk); different callers |
| riders | 543 | `agent_tree.py` (379, the agent's files as a tree) and `coordinator_permissions.py` (164) share nothing with the rest; they are small and the maps placed them here on purpose. Stay |

- **Split:** `subagents`, home `subagents/`, in agents' slot. It takes agent-lifecycle's two subagent files too
  (child inspection and return summary, 387 lines, which are not a lifecycle step and import nothing else there),
  so it ends near 1.8k and agents near 12.5k.
- **Upstream (listed):** no repeat of `hermes_cli/profiles.py`: layout, creation, listing and name checks all call
  it. The persona already dropped model, provider and prompt path in favour of the profile. Subagent history is a
  read-only view of upstream's tables. Small repeats: the delegation defaults table in `subagents/settings.py:67-86`
  copies `DEFAULT_CONFIG["delegation"]` (20 lines; read the default from upstream); `resolve.py:79` joins
  `SOUL.md` by hand where `HomeLayout.soul_file` exists. `display_name` lives in three places (profile, persona,
  instance) with no sync found: a defect candidate for the agents owner.
- **Goes, about 0.65k:** the legacy and alias id path (`store.py:158-196`, `identity_lookup.py:40-106`, 106) and
  the `alice_supervisor` alias pair; `repair_non_instance_steering` for the old "operator" parent (57); the
  placing-door-moved refusal (24) once the client no longer sends it; `ProfileContextRow` and its rows, built and
  never read (60); three unreached functions (37); test-patch scaffolding in `provider_readiness.py` (45); 16
  pass-through methods on `PersonaInstanceStore` (48) and other one-call wrappers (64); two paths that mint a
  persona from a profile with different id shapes (`profile_persona_discovery.py:81`, `persona_profiles.py:247`):
  keep one; the shipped ids declared in three files.
- **Theirs:** the instance lane state and run / task vocabulary (state-machine-sweep-2026-12-20 A5 + V1, about 600 lines) touches
  `store.py`, `retire.py`, `repair.py`, `staff.py`, `steering.py`, `chat_binding.py`, `errors.py`.
- **Waits on question 3:** the reconcile trio (`persona_instance_identity`, `persona_instance_prune_rules`,
  `persona_instance_graph_prune`, 912 lines) has one production caller, a CLI repair verb.
- **Landing:** C (chat core) already moves agents files. Deletions land as cuts before C; `subagents` moves in C.

### characters (47 files / 10,650): one job, with 1.0k of test and dev equipment in the production tree.

- **Jobs:** drawing a character sheet is one job and one pipeline (draft state and install 2,131; pixel pipeline
  1,660; handedness gate 1,449; QA crops 418; spec, prompts, revisions 1,211; verbs 1,259). There is no older
  generator and no reader for a retired sheet format. Riders: pet verbs (331) and avatar / portrait (231). They are
  small and are the same "an agent's picture" noun. No split.
- **Upstream (listed):** background removal, strip slicing and cell normalising already call upstream's public pet
  functions. `pets.py:210-295` repeats three private `tui_gateway` helpers (52 lines; not callable). Fixable: the
  two hand-rolled atomic writers (`_support.py:34-67`, `revisions.py:293-329`, 66 lines) against public
  `utils.atomic_json_write` / `atomic_write_bytes`, which `agent_portrait.py` already uses; `_support.slugify`
  against public `store.slugify`; 192x208 against `agent.pet.constants.FRAME_W / FRAME_H`.
- **Goes, about 0.25k:** `_cmd_characters_backfill_home` (45, a one-shot repair for old drafts); `mirrored_rows` /
  `source_of` (32, test-only since directions are flipped by the consumer); the bare-list handedness spelling (10);
  the writers and slug above (about 85); 16 one-call delegators in `draft.py:406-481` (76).
- **Leaves production, about 0.7k:** `verbs/payload_contract.py` (676) is a contract dump that only a CLI verb, a
  script and tests run (**checked**): it belongs under `scripts/` or the tests. `fake_draftsman.py` (383) is test
  equipment chosen by an env switch, but three production files import it, so it needs a hand-in first; listed, not
  counted.
- **Stale reasoning to settle:** `draft_lock.py` (299) explains itself by a wheel boundary that `_support.py:70-77`
  says is gone. If `store/locks` can name the holder, the lock is a duplicate; not checked.
- **Landing:** E. All of the above land as cuts before E, so the deleted and script files never move.

### serve (60 files / 10,235): one job in two layers; about 1.0k belongs to other features.

- **Jobs:** socket transport (core 2,428, hello 256, owner lock and target 744, client 632) and the method lane
  (1,811) with authorization (1,025) and the serve's registry records (1,076 plus busy / idle 271, recovery 238,
  gateway listener 490). It is "carries calls". No split.
- **Upstream (listed):** the fork cannot use `tui_gateway.server.register_method`: its handlers take a context,
  have a tier gate and ignore unknown params by contract, and upstream needs a pydantic contract per name. The
  socket is a raw TLS listener with an HMAC hello; nothing upstream replaces it. Copies of private upstream code
  are small (`_normalize_request` 44, `ok` / `err` 18, `_disable_nagle`). One behaviour difference worth a row:
  `WorkspaceSubscriptions.publish` calls each socket's sink on the publisher's thread, so one stuck socket holds
  the publisher; upstream's `FanoutTransport` gives each peer a mailbox.
- **Leaves, about 1.0k:** `twin_params.py` (133, per-method key tables) to rpc-methods, where the methods are;
  the feature feeds in `socket/` (`instance_push.py` 45 to agents, `serve_peer_directory_subscriptions.py` 71 to
  devices, `list_changes.py` 238, the feed code in `serve_workspace_subscriptions.py:82-132`); the device, peer and
  computer hello methods in `client.py` (about 260) and `join_hello.py` (49) to devices / peer-calls; `cli_route.py`
  (223) to harness-cli. Each needs its direction checked against the order (devices is below serve, so its feed
  must be handed in, not imported).
- **Goes, about 0.35k:** `lane_hello` and `pair_hello` (65, tests only); `serve_auth.verify` (21, tests only);
  the `serve_rpc/__init__.py` re-exports nothing imports (62); the `subscribed` field never set; the cancel readers
  nothing calls (6); forwarders (64); rules written twice (the handler-failed frame in `dispatch.py` and
  `protocol.py`; `invalid_client_scope` mapped to two different codes at `dispatch.py:196` and `protocol.py:366`,
  which is a defect; the manifest's key lists fed from five sources).
- **Landing:** B has landed, so all of this is cuts after B.

### chat-turn (57 files / 13,487): at least two jobs; the review's split stands, with four islands to send home.

- **Jobs (listed, import graph by AST):** the turn record (journal, outcome words, timing 3,661; what a turn left
  behind 1,672) and live turn state (2,237) import nothing from each other. Around them: send queue, reservations,
  settle outbox (1,831), budgets (1,007), operator send inputs (640), workdir (437), and four islands that are
  another feature's words: chat-history vocabulary (452), profile-runner words (648), retry-wait frame (178), Lens
  provenance (53).
- **Verdict:** end-state-target-map-review-2026-12-20's two-way split (records keep the id; live state gets its own feature) is right
  and should be decided in C as the review says. The islands should go to their users (chat-history, operator-turn,
  lens) only if their importers allow it by order; that is the split lane's simulator check, not done here.
- **Upstream (listed):** upstream stores the same token counters per session; the fork stores them per turn, plus
  per-call rows and timing upstream does not keep. Not a duplicate. The chat-root turn lease (`lease.py:101-236`)
  sits beside upstream's public `acquire_turn_lease_waiting` on a different lock store: whether they can be one is
  not checked and is the state-machine-sweep-2026-12-20 owner's (T5 / T10 family).
- **Goes, about 0.5k:** the `mission_chat_turns/__init__.py` re-export hub (100) and other forwarders (43); a
  bounded-integer check written at about 10 sites, `provider_usage` cleaned twice, `operator_images.py` and
  `operator_files.py` as near-twin pipelines (about 230 together); retired branches (67); the re-validation half of
  `turn_usage.py` (65).
- **Landing:** C. Cuts before C.

### turn-engine (54 files / 12,912): one job.

- The pipeline (5,967), frames and presence (1,602), sends (1,236), steer (829), progress (793), queue admission
  (584), stop (293) are all "run one chat turn". No split.
- **Upstream (listed):** every step also exists in upstream's gateway turn, but as private `_hmwa_*` methods on
  `GatewayRunner`; both end at public `AIAgent.run_conversation`. Steer and stop already deliver through upstream's
  `AIAgent.steer` and `InterruptScope.cancel`. Nothing the fork can call instead.
- **Goes, about 0.2k:** `_append_persona_assistant_text` (38, tests only); the overlap watch in
  `turn_activity.py:340-387` (52, tests only); `turn_presence_publishes` (11); forwarders (65); the stdout JSON-line
  writer written twice (20).
- **Landing:** D. Cuts before D.

### work (67 files / 12,861): two jobs. `shared-chats` is not board work.

- **Jobs (listed):** board rows, store, git writer, worktrees, batch planner, tasks, schedules, the default brain
  and its promotion (11.8k) are the Work board. `chats/workspace_shared/` (1,046, which end-state-target-map-2026-12-20 moves into
  `work/shared_chats/`) commits chat turns into a workspace's git slot. No work module imports it (**checked**); it
  imports work at 12 sites.
- **Split:** make it its own small feature `shared-chats` right above work instead of a folder inside work. Clean
  (12 edges down, 0 up).
- **Upstream (listed):** `schedule_clock.py` (131) overlaps public `cron.jobs.compute_next_run`, kept because a
  phone ships neither cron nor croniter; rows and store are not upstream's kanban or todo. Nothing to reuse.
- **Goes, about 0.2k:** `work_store/waits.py` (91, a script and tests only), `ManualScheduler` (35, tests only),
  small test-only helpers and one-entry dispatch left from the retired `native` kind (about 50), forwarders (20).
- **Theirs:** the Work engine's run records (state-machine-sweep-2026-12-20 W1) in `work_store/engine.py`, `run_targets.py`.
- **Landing:** A carries the work split. `shared-chats` moves in A straight to its own home; cuts before A.

### chat-tools (59 files / 12,785): two jobs. Split out `long-tool-calls`.

- **Jobs (listed):** "which tools a lane sees and may run" is 8.3k (resolve 3,631, cost and wire 1,292,
  permissions 868, terminal command gate 2,028, approval seams 506). Not that job: long tool calls and MCP wake
  (1,570), terminal and file environment seams (1,056), app functions offered as tools (752), plugin load selection
  (517), loop stand-ins (287).
- **Split:** `long-tool-calls` ("a tool call that outlives its turn: promote, wake, relay progress") has no import
  either way with the rest. Clean. Its row machines are state-machine-sweep-2026-12-20 L1 + L2 (about 300 lines go there first).
  The other riders are imported by the core and stay.
- **Upstream (listed):** `registry_probe_accounting.py:14,44-60` keeps an epoch counter that public
  `tools.registry.check_fn_cache_epoch()` already answers: delete the fork's. `cached_tool_names_for_toolsets`
  (`tool_names.py:48-82`) is a second toolset resolution that gives a different answer from upstream's
  `resolve_toolset` (it cannot see `browser_exec`, per `tool_surface.py:292-300`): a defect candidate, fix by
  calling upstream. The terminal command gate overlaps upstream's danger patterns but answers a different
  question (class and grant, no prompt): not a duplicate.
- **Goes, about 0.4k:** `toolset_scan.py` (194, a dev script's only: move under `scripts/`); four unreached
  functions and a key with no reader (40); 20 forwarders (70); tool-name extraction written four times beside
  public `session_tool_names` (50); the epoch counter (20); retired (21).
- **Landing:** no landing moves chat_tools except plugin uses arriving in A. Own row after A.

### lens (60 files / 11,522): one job.

- Lens watches numbers and acts on a breach (contracts 2,456, poll 1,780, push 994, store 2,404, exit door 2,378).
  One import graph. The recipe shelf (604) is used only by realm sync and could sit with realm-families; small,
  stays unless the lower lane wants it.
- **Upstream (listed):** two security checks are weaker than upstream's public ones and should call them:
  outbound private-address refusal (`sources/transport.py:176-199` against `utils/url_safety.is_safe_url`, which
  also covers CGNAT and embedded IPv4 and guards at connect) and Retry-After parsing (`:128-148` against
  `agent/retry_utils.parse_retry_after_seconds`).
- **Goes, about 0.2k:** unreached 33 and 9 door names; retired branches 20; forwarders 42; five store modules that
  re-run `CREATE TABLE` on every call beside `store_schema.py`, and Svix checking written twice (80).
- **Landing:** none moves it. Own row.

### devices (45 files / 10,222): one job, with the proof ladder written twice.

- "Who may connect to this serve over the LAN": device credentials (1,446) and peer credentials (2,395) share one
  pairing state file, lock and refusal. TLS (513), endpoints (929), listener facts (613), peer lane (1,176), verbs
  (1,533). Media (1,111) shares only one path helper and is a rider.
- **Upstream (listed):** the pairing-code store imitates `gateway/pairing.py` on purpose; upstream's is keyed by
  platform and user and stores no credential, so it cannot be called instead.
- **Goes, about 0.5k:** `verify_device_proof` (`devices.py:64-130`) and `verify_peer_proof`
  (`trust_store.py:106-175`) are the same ladder; mint and redeem are written once for devices (`pairing.py`) and
  once for peers (`ceremony.py`), already with two different texts for the same refusal; the HMAC body six times
  (about 250 together); sub-door re-exports that the top door repeats (about 200 of 417); forwarders (97).
- **Landing:** none moves it. Own row.

### agent-lifecycle (40 files / 9,072): one job, with 0.4k for old installs.

- Create (3,563), copy (771), retire and delete (789), shipped agents (543), edit (1,815), rebind (557), reads
  (647). The two subagent files (387) go to `subagents` (above).
- **Upstream (listed):** `create_profile` is called once, correctly. **Defect candidate:** `stage_shipped_profile`
  (`sort_existing.py:116-129`) and `fresh_install_seed.py` stage a profile by hand and skip what upstream's
  `create_profile` does around the same step (tombstone clear, memory-provider and multiplexer notices, the gateway
  service), the very gap `agent_profile_create.py:3-13` says it fixed for copies. Call `create_profile`. Delete a
  copy archives by `os.replace` and never calls `delete_profile`, so the gateway service and wrapper script stay.
- **Goes, about 0.55k:** `sort_existing.py` plan / apply (112, a one-shot for installs older than shipped agents);
  `fold_discovered.py` (112, the old `profile_<name>` ids); seat repair in `seat.py` (139, repairs what the old
  argv doors left); legacy branches (9); unreached (35); forwarders (60); the retired-agents archive move written
  three times and the canonical-JSON hash twice (80).
- **Worth an owner look, not counted:** create has about 936 code lines of receipt, reservation, recovery and
  replay around about 450 lines that write the agent (2.3 to 1). It is the same family as state-machine-sweep-2026-12-20' findings
  and should be read by that task, not here.
- **Landing:** C. The 0.4k for old installs lands as cuts before C, so those files never move.

### serve-process (37 files / 8,809): one job.

- Boot and host shell (2,617), frames and dispatcher (1,434), request execution (1,274), drain and ending (1,403),
  wire words (823), queued turns and settle push (718), in-memory transport (397, the phone's host app).
- **Ceremony to cut:** an RPC chat turn is turned into an argv, parsed by argparse and run as a CLI verb
  (`spawn_chat_turn` builds an `_ArgvRequest`; listed). The owner kept the argv lane and the per-call CLI path
  (12-20), so this is not legacy, but the RPC path has no reason to pass through argv. Ending that also ends the
  inversion below (an RPC method running a CLI handler).
- **Goes, about 0.17k:** the subscribe lane that only refuses (27); gateway refusals repeated in four handlers
  after `refuse_gateway_denied_op` already refused at the door (51); chat-turn admission written twice (25);
  forwarders (65).
- **Waits on question 3:** the poll cache for `harness status --json` (about 365 lines, `constants.py:589`
  (**checked**), fingerprint code in `boot.py:129-298`); its sender is the Launcher, outside this repo.
- **Not bloat:** `vocabulary/serve_scope.py`'s `owner_of` has no reader yet (**checked**) because the owner
  slices follow the scope skeleton that landed today.
- **Theirs:** TurnClaims (S4), settle-push outbox (T4), queued turns (T5); threads belong to the daemon sweep.
- **Landing:** cuts after B.

### vocabulary (60 files / 9,780 with the arrivals): a commons, not a job. Test it per file.

- 14 groups; about 6.1k words and 3.7k plumbing. The right test is "read by two or more features". Files with one
  reader go home: `event_record` (store), `journal_cursor` (rpc-methods), `process_env_defaults` (harness-cli),
  `running_work/running/vocabulary.py` (running-work). end-state-target-map-review-2026-12-20 already said the five running-work word
  files (1.1k) should stay home by cutting 12 foreign sites; I agree, and it keeps vocabulary near 8.5k.
- **Upstream (listed), fixable with public functions:** `serde.read_json_dict` against `read_json_or_empty`;
  `file_memo._stamp` / `_racy` against `file_signature` / `mtime_is_racy` (the racy windows differ: 100 ms and 2 s);
  `process_start._proc_started` against `process_start_time_stdlib`; `parent_watch.process_alive` against
  `pid_exists_stdlib` (they disagree on zombies; pick one). About 60 lines.
- **Goes, about 0.5k:** `PersonaAssignment` (34, referenced nowhere, **checked**) and the assignment state sets;
  `section_rows`, `yaml_io.dump_to`, `scrub_tree` and helpers (58); 14 retired task-state words, the
  `recall_shared_projects` alias, old autonomy spellings, the alice / neko alias, the v1-only `upgrade` hook
  (about 100 code lines); 26 forwarders (about 100); `stripped_str` and `optional_str` with one body, two id
  sanitisers, two order-keeping dedupes, the hex check twice, canonical-JSON hash three times (about 80).
- **Landing:** A carries the words-down move. Cuts before A; do not move the running-work words in at all.

### install-roots (57 files / 9,336): four jobs. Only 29% is about roots.

| job | lines | verdict |
|---|---:|---|
| Roots, homes, the machine registry, the root anchor, machine and install id | 3,812 | the install-roots job |
| Namespaces: ids, layout, manifest, admin verbs, config guard, the seed | 1,992 | a second job, tied to roots by two back edges (`namespace_seed/instances.py:40`, `namespace_config_guard.py:61`): split after those are cut, or after the seed goes |
| Which build is this: code tree, build stamp, stale-build notice | 1,369 | **a third job**; clean top part (it imports the others, nothing imports it back) |
| Bundled-install profiles and switches | 1,221 | a fourth job; stays until the namespace edges are cut |
| Wire-contract catalog 578, serve discovery 400, Claude Code release lookup 101 | 1,079 | riders; serve discovery imports nothing here and nothing here imports it: it belongs with serve's registry records |

- **Split now:** `build-identity` (1.4k) out, in install-roots' slot, above it. install-roots ends near 8k and
  near 6k once namespaces can follow.
- **Upstream (listed), fixable:** the "profile home to root" expression is written four times
  (`profile_home.py:281`, `namespace_config_guard.py:66`, `runtime_resolution.py:204`, `profile_identity.py:33`)
  where public `hermes_constants.profile_layout_root` exists; six hand-rolled temp-and-replace writes bypass both
  upstream's and the fork's atomic writer; the "bundled edition" test three times beside public
  `hermes_cli.steward.is_bundled_payload`.
- **Goes, about 0.3k:** test-only resets and stubs (38); schema-1 active record, manifests without `origin` /
  `epoch`, the older registry shape (about 70 for old records); forwarders (105); the repeats above (about 100).
- **Waits on question 3:** `namespace_seed/` (752) copies the pre-namespace layout into namespaces.
- **Landing:** none moves it. Own row; it is the lowest feature here, so nothing waits on it.

### harness-cli (76 files / 12,278): one job, and the same rule as rpc-methods applies to it.

- 169 verbs. About 52 handlers hold more than 15 lines of their own logic (listed in
  `BIG_FEATURES_listings/h_harness-cli.md` section D), the same finding as rpc-methods on the other door.
- **Inversion (checked):** `runtime.persona.instance.create` calls `chats.create_persona_instance`, which runs the
  CLI handler `_cmd_persona_instance_create` through `run_cli_chat_verb`. About 270 lines of agent and chat logic
  live in the CLI for that reason. They belong behind one door that both the method and the verb call.
- **Same rule twice across the two doors:** each feature refusal is translated to a wire code in the RPC's tables
  and again in the CLI's (`errors.py` `ERROR_EXIT_CODES`, `_CODE_BY_TYPE`). See the rpc-methods section.
- **Goes, about 0.4k:** dead alias lines and the retired assignment lane refusal (44); kept-then-refused flags and
  the old `runtime_resolution` block (100); forwarders (110); 70 hand-rolled `print(emit_json(` beside 92
  `emit_envelope` calls, the "no workspace selected" text eight times, two roster loops (about 150).
- **Landing:** none moves it; the CLI-handlers row that opened after B is the carrier.

## rpc-methods: the methods with logic

Measured on today's tree (`BIG_FEATURES_listings/rpcfn.txt`, by AST): 713 functions, **39 over 40 lines, 37 with
more than 25 code lines** (the earlier review's 44 and about 23 were counted before B). Both helpers read every
function with 12 or more code lines (160 of them) and split each body into check / call / shape / other. Their
"other" counts are good to about 15%.

| | code lines |
|---|---:|
| rpc-methods code lines (raw 14,664) | about 8,100 |
| not check / call / shape | **about 1,610** (853 in `__init__.py` .. `map.py`, 761 in `media.py` .. `workspace_slots.py`) |
| of which error-to-code tables and except arms | about 720 |
| of which domain logic, access re-checks, glue between features | about 890 |
| handlers with more than 10 such lines of their own | 17, holding 315 |

About 120 of the 240 methods in the second half are already a single door call, so the job description is true for
most methods; the logic is concentrated.

**Handlers with logic, and where it belongs** (lines are the "other" lines, not the function length):

| method | lines | what the block decides | belongs in |
|---|---:|---|---|
| the 31 `discussion.*` names (one handler, `discussion.py:77`) | 47 | routes hosted-room calls and translates their errors | discussions |
| `runtime.map.set` / `.clear`, `runtime.level.set` / `.clear` | 24 / 14 / 18 / 14 | compare-and-set against the synced baseline, the same arms in both files | realm-families (one function for both nouns) |
| `runtime.events.after` | 22 | merges lens, chat and store journal events under one visibility rule | store events, with lens and chats handing in their readers |
| `runtime.channel.message` | 21 | opens a chat then sends, merging the two results | messaging |
| `runtime.lists.subscribe` | 20 | which list feeds a caller may watch | serve's feeds (or the list owner) |
| `runtime.persona.permission.preview` / `.set` | 20 / 20 | reads tools, agents and store to build a permission view | chat-tools |
| `runtime.office.resolve_conflict` | 14 | which side of an office conflict wins, handing realms' settle to the office store | office |
| `runtime.persona.instance.detail`, `prompt_observability.agent`, `prompt_context.chat`, `default_model.set` | 14 each | small merges of two features' rows | agents, prompt-observability, turn-context, providers |
| `runtime.prefab.set` | 13 | prefab write rules | office |
| `runtime.lens.subscribe` | 12 | who owns a lens feed | lens |

**Shared blocks that carry the rest:**

| block | lines | belongs in |
|---|---:|---|
| `account_fence.py` and the per-read fence in `workspace_reads.py` | 75 + 67 | chats / workspaces: "may this account read this" is a feature rule, asked through one door |
| `reverse_lane.py` (grant, reoffer, accept), `peer_roster.py`, `peer.py` | 67 + 17 + 14 | devices / peer-calls |
| `chat_refusals.py`, the `chat_verbs` `REFUSAL_CODES` table (the two share 11 keys with the same codes) | 50 + 36 | chats |
| `provider_agent_scope.py` (persona to profile binding, also written in three `chats/console` files and `prompt_observability/skills_context.py:506`) | 37 | agents |
| board tables and `_card_write` | 41 | board |
| media index and context-file write | 41 | devices / chat-media |
| characters media and lane logic, reading image files directly | 26 | characters |
| `edit_reply`, agent-files table and `_ask_virtual` | 20 + 22 | agents |
| `chat_send_params.py:211-223` (the model-override rule, third copy) and `:157-179` (the correlation-id rule, second copy) | about 35 | chats / serve params: delete the copies |
| office, workspaces, realm, work, skills, messaging error tables | about 390 | each feature |

**The error tables are the biggest single item (720 code lines, 15 tables in 14 files in the second half
alone, four of them the same two-row dict).** They exist because a feature raises a reason and the wire needs a
code, and the CLI keeps its own second set. One rule removes both sets: a feature's refusal carries its wire code
(one field on the feature's typed refusal), and the method lane's one `refusal_frame` reads it. That is a deletion
on both doors, not a move.

**Weight after:** 14,664 raw, less about 2.9k raw for the 1,610 code lines, plus `twin_params.py` (133) arriving
from serve: **about 11.8k raw (about 6.5k code)**. Still the largest file count (75) and still one job. Splitting
it by family would buy nothing: 44 of its files call two or more features, which is why it is one wiring feature.

**Carrier:** the existing row `RT-PKG-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER`, as cuts after B.
Its list should grow from the map's "about 20 methods" to the two tables above, and it should take the refusal-code
rule first, because that one change removes the most lines and touches every family once.

## Totals

| feature | split | upstream repeat the fork can fix | goes | leaves to another feature | waits on question 3 |
|---|---|---|---:|---:|---:|
| rpc-methods | no | none | about 0.9k raw (tables collapse) | about 2.0k raw | |
| providers | `local-models` 3.1k | 4 small (about 90 lines) | 0.4k | 3.1k | 0.5k |
| agents | `subagents` 1.4k | 2 small | 0.65k | 1.4k | 0.9k |
| characters | no | writers, slug | 0.25k | 0.7k (to scripts) | |
| serve | no | none | 0.35k | 1.0k | |
| chat-turn | records / live (the review's) | none | 0.5k | islands 1.3k | |
| turn-engine | no | none | 0.2k | | |
| work | `shared-chats` 1.0k | none | 0.2k | 1.0k | |
| chat-tools | `long-tool-calls` 1.6k | epoch counter, toolset resolve | 0.4k | 1.6k | |
| lens | no | 2 security checks | 0.2k | | |
| devices | no | none | 0.5k | | |
| agent-lifecycle | no | `create_profile` for shipped agents | 0.55k | 0.4k | |
| serve-process | no | none | 0.17k | | 0.4k |
| vocabulary | no (per-file test) | 4 small | 0.5k | 1.1k not arriving | |
| install-roots | `build-identity` 1.4k | profile-root rule, writers | 0.3k | 1.4k | 0.75k |
| harness-cli | no | none | 0.4k | 0.3k | |
| **total** | 5 new small features | about 0.3k | **about 6.5k** | about 15k re-homed | **about 2.6k** |

Biggest feature after all of it: turn-engine 12.7k, agents 12.5k, rpc-methods 11.8k, work 11.7k, providers
11.5k. None is over 8k code lines.

## Fit with the plan

| landing | what this adds | when |
|---|---|---|
| LL (lower, running) | nothing. The lens recipe shelf could join realm-families; not worth disturbing a running lane |  |
| B (serve, landed) | rpc-methods push-down and the refusal-code rule; serve's 1.0k of other features' code; serve-process's 0.17k; ending the RPC chat turn's trip through argv | cuts after B, under the existing rpc-methods row and the CLI-handlers row |
| A (outer) | `shared-chats` as its own feature instead of `work/shared_chats/`; running-work words stay home; vocabulary and work deletions; `local-models` out of providers; providers deletions | deletions as cuts before A; the three moves inside A, so each file moves once |
| C (chat core) | agents and agent-lifecycle deletions (1.2k); `subagents`; the chat-turn records / live decision and its 0.5k | cuts before C; moves inside C |
| D (turn pipeline) | turn-engine's 0.2k | cuts before D |
| E (chats and characters) | characters' 0.25k and `payload_contract.py` to scripts | cuts before E |
| no landing | chat-tools (`long-tool-calls`, after state-machine-sweep-2026-12-20 L1 + L2), lens, devices, install-roots (`build-identity`), harness-cli | own rows; none blocks a landing |

## Defect candidates seen (not fixed; for rows under the owning features)

1. `stage_shipped_profile` and the fresh-install seed stage a profile by hand and skip upstream `create_profile`'s
   notices and service registration (agent-lifecycle).
2. `invalid_client_scope` maps to two different codes (`serve/.../dispatch.py:196`, `protocol.py:366`).
3. `cached_tool_names_for_toolsets` resolves toolsets differently from upstream and cannot see `browser_exec`.
4. Lens's private-address refusal misses CGNAT and embedded-IPv4 and resolves the host twice.
5. `provider_env_token_remove` leaves the config mirrors upstream's public remover scrubs.
6. `PoolRotationMixin` ahead of `CredentialPool` in the MRO: upstream's rotation never runs; `request_count` is
   kept twice.
7. `agent_duplicate.py:196` saves the persona with no compensation if the repoint at `:207` raises.
8. `display_name` in profile, persona and instance with no sync found.
9. `WorkspaceSubscriptions.publish` runs each socket's sink on the publisher's thread.

All nine are **listed** (helper reads), not re-checked by me.

## Owner questions

1. **Replace the 15k ceiling with the one-job test and a size flag?** Recommendation: yes. A feature is right when
   its job line needs no "and" and its parts import each other; flag for a second look at 8k code lines (about
   12k raw). Raw lines count prose, which is a quarter to two fifths of these features.
2. **Approve five new small features by name, each in its parent's slot:** `local-models` (from providers),
   `subagents` (from agents and agent-lifecycle), `shared-chats` (instead of a folder in work), `long-tool-calls`
   (from chat-tools), `build-identity` (from install-roots). Recommendation: approve the first three now, because A
   and C move those files anyway; the last two get their own rows. Runbook "A split's parts keep their parent's
   slot" (a) covers the slots; the names are what needs the owner.
3. **Is code that repairs or reads an older install legacy under "delete, no converter"?** It decides about 2.6k
   lines. Recommendation: delete the ones that only move or rewrite old data: `namespace_seed/` (752), and (already
   counted above) `sort_existing`, `fold_discovered`, seat repair, the alias id paths. Keep the ones that are
   checks, not converters, but ask their owners whether anything still calls them: the agents reconcile trio (912),
   `venv_integrity` (409), the `harness status` poll cache (365, the Launcher is its only sender).

## What was not checked

- The `tl2/` simulator was not re-run on the five splits; the split walk here covers edges between the parts only.
- Whether any Eternia client still calls each RPC method or CLI verb (the app is outside this repo).
- Helper claims marked GREP in the listings, and the nine defect candidates, were not re-read by me.
- Test lines that go with each deletion were not counted.
