# 08 — Performance and debt ledger

What this runtime actually costs, measured, and what it still owes. Every number below
carries the date it was taken and the receipt, log line or commit it came from — a
performance number without a source is a rumour, and this file is where rumours go to
die. The burn-down is ordered by value, not by how interesting the work is. Rows that
were convicted and then refused with a measurement are listed too, so nobody spends a
week re-deriving a decision that was already paid for.

**All measurements are from the live install** — serve log
`X:/Eternia/.hermes/profiles/base/logs/agent.log`, launcher diag
`%TEMP%/eternia_launcher_diag.log`, and turn records. The running serve reads
`profiles/base`; measuring under another profile home measures a different runtime.

---

## Open rows — in value order

### 6. Tool-schema diet — MEASURED at ~0.6 s, GATED on row 7

**Evidence:** +39,772 B of tool schemas moved luna TTFB from 0.7–1.1 s to 1.3–1.6 s. On
big-pickle the effect is invisible under the 11 s baseline.

**Gate:** the fast-model ruling (row 7) lands first, and the audit then shows
`provider_net` p50 dominated by the tools delta. 0.6 s is real and it is the third-largest
number on the board — trimming the chat lane's 31 admitted tools requires measuring which
tools turns actually call (the turn store's `elements` name them) before cutting any.

### 7. The model default — RULED AND APPLIED 2026-08-23 (was: operator-owed, ~10 s per turn)

**Evidence:** the base profile that Mission Control rides defaults to `big-pickle` on
`opencode-zen`, measured at 10.7–12.5 s per first call at in≈10k and 429-limited under a
3-request burst, because it is the FREE tier. The alice profile's `gpt-5.6-luna` on
`openai-codex` answers the same shape at 0.7–1.6 s TTFB and 1.8–5.8 s total on 13 live
calls at *larger* prompts. This is the largest single number on the board and it is one
config value, but which model Mission Control speaks with is an operator's decision, not
an optimization.

**Gate: DISCHARGED.** The operator ruled ("change it to luna") and the change was
applied through `harness persona instance set-model` as instance-tier overrides on both
alice instances (`model_override_issued_at: 2026-08-22T14:49:24Z` on the live rows);
mission chats measured on luna the same day. The base persona still cascades to the
profile default — offered to the operator, not yet ruled. Row 6's tool-schema diet is
now unblocked (its gate was this row).

### 8. The A→B→A cross-install cycle guard — OPEN, BY DESIGN

A cross-install dispatch is a fresh chain root on the receiving install: the
relay depth/cycle policy is a fact about ONE process's turn stack, and B's turn
runs under B's own concurrency cap, budget and drain. So A→B→A is not bounded by
the guard that bounds A→A→A, and S2b's read verbs do not change that (they read;
they start no turn).

Named here rather than left implicit because the S2 wave made the surface wider
without touching it: `peer.roster.list` lets an agent SEE the far roster, so the
shape "ask them, they ask us back" is now one an agent can plan rather than
stumble into. The parent plan's §4 records it as still open by design; the fix,
when it is worth one, is a chain token that survives the wire rather than a
depth counter that does not.

### Refusals with a measurement — do NOT re-propose

- **A per-persona memo over `profile_readiness_for_persona`** (`25cd488d33`). An honest
  key must cover skill package content; that key is the stat set
  `skill_package_content_hash` already computes and caches one layer down. Reproducing it
  above the walk costs ~102 of the 146 steady-state ms to save the remaining ~44. *A key
  that costs what the body costs is the same mistake wearing a hat.* Argument written at
  `agent_runtime/agents/profiles/profile_readiness.py`.

---

## Debt register

Open refactor and dead-code rows only, each re-verified against the tree on 2026-08-22.
Executed history stays archived. The duplicate-implementation retirement's rows
(`create_free_floating`, `PERSONA_CHAT_SESSION_SOURCE`, `--message`) were struck on
2026-08-30 when its stages 1/3/4/5 finished — see
[`archive/duplicate-implementation-retirement.md`](archive/duplicate-implementation-retirement.md).

**From [`19-deferred-debt-ledger.md`](archive/2026-08-22-pre-consolidation/19-deferred-debt-ledger.md):**

- ~~Full `PersonaAssignmentStore` retirement is blocked on Launcher wire consumers (a
  wire-block drop is a snapshot contract bump) and on residual rows whose only settle
  path is close/archive; the module has 6 production importers.~~ **SETTLED 2026-08-31
  (§AX AX2), and the row was wrong on both halves.** The Launcher wire consumers were
  not a block, they were a STAGE: the launcher deleted every read of the
  `persona_assignments` block (`6bf48ba26`) and keeps a test feeding a payload that
  still carries it while asserting nothing in it reaches the instance, so hermes
  dropped the block, `persona_instance_runtime.assignment_store_enabled` and the
  `warnings` lane it fed. The contract-bump claim is also not what the removal rule
  says — see `snapshot.parity_envelope`'s "54 KEPT (AX2)" entry for the first KEPT
  ruling over a departure and the reason a bump was the riskier move here (an
  exact-equality launcher pin turns a bump into `mayWrite == false`). The retire's two
  assignment guards went in the same wave (tombstone wave `s76`).

  The residual-row half closed later: `72a4f8d3ba` (RT-FULL-PERSONAASSIGNMENTSTORE)
  retired `PersonaAssignmentStore` and its `persona instance close`/`archive` settle
  verbs, and archives residual rows byte-for-byte at plugin load instead of waiting
  for an operator to settle them. Stored bytes still do not retire; they move to the archive.
- ~~Launcher-side handoff: the `close`/`archive` bridge lanes have registry rows and
  argv builders but no dispatcher.~~ **CLOSED, verified 2026-10-28** in the launcher
  tree: `persona.instance.close` / `persona.instance.archive` are gone from its registry
  (`EterniaLauncher/lib/core/services/hermes/runtime/data/capabilities/harness_persona_capabilities.dart`,
  the RETIRED S70 comment). The `allowedArgs` half was already CLOSED:
  `auto_run`/`max_actions`/`max_seconds` are gone from both create specs, and `message`
  stays DECLARED on purpose — it feeds client-side reads that never rode the argv.
- The `memory` parallel-authority ruling is owed: under the unbounded runtime default the
  upstream `memory` tool is on every chat lane's schema, so it and profile memory
  (`MEMORY.md` / `USER.md`) are two authorities over one question, and an agent can write
  where the profile-memory lane does not read.
- `hermes_cli/harness.py` carries a blanket `F821` per-file ignore (`pyproject.toml:454`)
  because the exec loader makes ~62 `_cmd_*` names genuinely undefined until
  `_load_command_parts()` runs; retiring it needs full module conversion.
- After upstream synchronization, `hermes_cli/env_loader.py` routes profile-home
  decisions through the shared helper. Its remaining `Path.home() / ".hermes"`
  fallback is in the defensive process-home resolver (`:589`).
  `hermes_state.py::_default_db_path` resolves the active profile at call time;
  the import-time `DEFAULT_DB_PATH` remains only for explicit compatibility overrides.

**From [`DEAD_CODE_AUDIT_PASS_2_2026-08-18.md`](archive/2026-08-22-pre-consolidation/DEAD_CODE_AUDIT_PASS_2_2026-08-18.md)
— all ten §4 ruling subjects confirmed still present in the tree:**

- `head_agent_profile` — inert config field; recommendation *defer*, trigger "next
  contract bump" (2 lines are not worth a cross-stack golden regeneration).
- `backfill_instance_profile_ids` — RETIRED 2026-09-24 (lane FORK-CODE, per
  `archive/downstream-god-file-refactor.md` §4.1): the function and its six tests deleted.
- `set_entry_point_lane` — recommendation *cut*; move its two suites to the env-var
  spelling.
- `realm bind-server` / `workspace add-agent|remove-agent` — is `server_id`/`agent_ids`
  write-once-at-create? A yes cuts three verbs and three store methods. Each has exactly
  one production caller (its own CLI verb), so this is a data-model ruling, not a cleanup.
- `contract_manifest` — keep the constant after `contracts dump`, re-word the KEPT pin's
  rationale.
- Pet-gallery empty keys — keep for shape parity, comment why.
- `task_store_stub.py` retirement — DONE 2026-10-29 (RT-TASK-STORE-STUB-FATE): the stub,
  its `TaskStore` re-export and its pinning tests deleted; tombstoned.
- `mobile_core/` — RULED 2026-09-28 (embedded-hermes plan D0 item 2, lane w1-hclean): the
  July duplicates (`core`, `auth`, `providers`, `events`, `exceptions`, `_vendor/`, the
  provider catalog, three tools, five tests, the README and dependency certification) are
  deleted; phones run the real Hermes wheel under a profile. 14 files are HELD for
  re-homing: `turn_runner.py` (the SDK-free client, plan Stage 2; it no longer imports
  until then), `redact.py` (its rules folded into `agent_runtime/vocabulary/redaction.py`), the golden
  tests, and `tools/import_gate.py` (replaced by the Stage 2 profile gate). Stage 2 lane
  p1-hloop (2026-09-28) re-homed `turn_runner.py` as `agent_runtime/provider_connections/sdk_free/client.py`
  (chat-completions wire only; its Anthropic and Responses lanes were not carried — the
  loop consumes SDK stream objects there) with its goldens under
  `tests/agent/transports/fixtures/sdk_free/`, and deleted `redact.py` and its test (the
  rules and their cases live in `agent_runtime/vocabulary/redaction.py` /
  `tests/agent_runtime/test_redaction_transport_fold.py`). `tools/import_gate.py` was
  DELETED 2026-09-28 (lane p1-hsplit), replaced by the profile gate
  `scripts/bundle_profile_gate.py` over the phone profile's whole-wheel closure. The
  last remnant (a package stub nothing imported) was DELETED 2026-12-10 (lane
  w1127m-hmsort1): `mobile_core/` is gone.
- `F401` in `pyproject.toml` with upstream per-file-ignores — **still not enabled**
  (`select = ["PLW1514", "F821"]`), and R11 already refused the naive form: F401 cannot
  model an exec namespace, and `harness.py` imports ~100 names *so the exec'd parts can
  see them*.
- `updated_by` on `archive_orphaned_surface` — wire it or drop it (recommendation: wire).
- Cross-stack, launcher-owned (verified against the launcher tree 2026-10-28):
  `runtime.office.unsubscribe` is still served
  (`agent_runtime/rpc_methods/office_read.py::_runtime_office_unsubscribe`) and still has
  zero launcher callers (NEW-2); `provider_auth_expired` still has no hermes producer
  (it is only a row in `hermes_cli/harness_parts/errors.py`'s exit-code table), and the
  launcher still feeds it as a bridge error code
  (`EterniaLauncher/test/features/mission_control/mission_control_snapshot_test.dart`).
  ~~`hermes_cli_contract.json` is stale in both directions~~ — refuted: the launcher's
  `test/features/mission_control/fixtures/hermes_cli_contract.json` is byte-identical to
  hermes's `tests/fixtures/hermes_cli_contract.json`, which `scripts/dump_cli_contract.py
  --check` reports fresh (227 command paths).
- Not swept, so absence of a row is not a clean bill: intra-function dead branches inside
  live handlers of `harness.py` / `serve.py` / `harness_parts/persona/`; `core_cache.py` and
  `realm_sync/` internals; `serve_socket.py` and `serve_office_subscriptions.py` lock
  and lease semantics; several wire-token vocabularies; `tests/` as subjects.
- Refused with evidence — do not re-derive: the persona-chat append seam (NEW-1, a
  chokepoint between callers, pinned by `tests/hermes_cli/test_persona_chat_append_seam.py` (deleted with the old chat engine)),
  `harness contracts dump` (the only reader of `contract_manifest`), R11 as written, and
  H-CLI-5's store follow-ons.

**From the 2026-08-28 realm skill-delete build (field notes retired with the
plan at the canon fold; lane shipped as `45abf82803` + `32f41be19f` +
`dfc18b882f`, canon in 01 §Skills):**

- **A second member's FIRST `sync pull --ff-only` dies on `.gitattributes`.**
  `_ensure_sync_repo` → `_ensure_repo_gitattributes` writes the managed file
  into the clone *before* the pull runs; once any member's publish has
  committed it, every clone predating that publish holds it untracked and git
  refuses the merge even though the bytes are identical. Pre-existing, hit on
  the first two-HOME round-trip.
- **A pull INSTALLS the `CANONICAL_SHARED_SKILL_IDS` into the puller's shared
  root, and that member's next publish exports them** even if the member never
  adopted a harness skill (`install_harness_skills` on every pull ×
  `_skill_artifacts`). Pre-existing; reproduced in both the S1/S2 round-trip
  and the S3 smoke, and precisely why ruling R-B refuses tombstones on
  canonical ids.
- ~~**Three pre-existing reds in the full `tests/hermes_cli` floor**~~, verified
  failing identically at `32f41be19f` with the S3 change stashed:
  `test_error_exit_code_producers` (`runtime_unavailable` gained a producer —
  deleting the spelling is a cross-stack call the launcher owns),
  `test_completion::test_valid_bash_syntax`, and `test_xai_provider_labels`.
  **All three CLOSED**: the first two by `00fa94dd75` (2026-08-30 — the
  `runtime_unavailable` premise fell once the gateway lane minted it at five
  sites), and all three re-run green at `51b96505f0` on 2026-08-31. The
  unrun-gate CLASS the row belongs to is not closed by that, only these
  instances.

**From the 2026-08-31 decision-close wave (11 stages; field notes in
`planned/dcw-*-field-notes-2026-08-31.md`):**

- **The repo is ALL-LF, and zero is the ratchet** (`301946bc57`). The census at
  `0c744aa586` was 8862 LF blobs against 33 CRLF and 5 mixed; the 38
  CR-carrying blobs were normalized in one commit and **there are no deliberate
  keepers** — that is the finding, not an omission. Every one was a minority
  outlier in its own directory, and every Windows-only script (`*.ps1`,
  `*.cmd`) was already LF. `.gitattributes` does not enforce it: attributes govern conversion, and say nothing about blobs
  already committed. A deliberate CRLF file is declarable — a `-text` rule plus
  a row in that gate's keeper set, with the reason; the set is empty on
  purpose. (Unrelated to the `_ensure_repo_gitattributes` row above, which is
  about the realm-sync CLONE's managed file.) The debt this repays is
  attribution: a Mac-side edit of a CRLF file turned a +149-line stage into a
  2513-line whole-file rewrite nobody could review.
- **The mutation gate selects by SYMBOL as well as by line**
  (`scripts/changed_line_mutation_check.py`, `301946bc57`). A claim is now also
  selected when the diff touched the DEFINITION around its needle rather than
  the needle itself, and `SELECTION_KEY` reports which reason fired, because a
  widening nobody can see in the output is indistinguishable from the gate
  having gone vague. Two additions ride with it: `--claims-for
  SYMBOL|PATH|PATH::SYMBOL` is a pre-flight REPORT — "which claims anchor in
  the symbol I am about to rewrite", answerable before there is a base to diff
  against, and it reports unresolvable anchors rather than dying on the first
  one, because mid-rewrite is exactly when it is most useful; and a `platforms`
  claim field (`{posix, windows}`) exists for the one module with a
  module-level platform fork, `agent_runtime/locks.py`, whose duplicate
  definitions have no unambiguous AST node and so anchor at `module`.
- **No test under `tests/hermes_cli` can start a live gateway**
  (`tests/hermes_cli/_gateway_fence.py`, `a35144d584` + `2a0cd784cf`). Measured
  on this workstation: `_cmd_update_impl` parks
  `_resume_windows_gateways_after_update` on `atexit`, which runs AFTER every
  fixture has torn down and every `monkeypatch` has been undone — so
  `HERMES_HOME` is back to the operator's real store and the spawn starts the
  OPERATOR's gateway, silently, because the cold-start path swallows its own
  exceptions by design. `tests/conftest.py::_live_system_guard` is an autouse
  FIXTURE and provably cannot cover that window. The fence is three layers at
  the three levels the escape used. The follow-up correction matters as much as
  the fence: it was first installed process-wide at conftest import and refused
  another directory's honest work, so it is now armed only for the duration of
  this directory's tests (`_gateway_fence_is_armed_for_this_test`) — and the
  original red-proof could not have caught that, which is the lesson the second
  commit records.

**From [`REFACTOR_DEBT_AUDIT_2026-08-17.md`](archive/2026-08-22-pre-consolidation/REFACTOR_DEBT_AUDIT_2026-08-17.md):**

- All six of its defect classes are landed, so none is carried.

**From the seam Stage 1 proof (2026-09-23):**

- `hermes harness` parser build **+70 ms** (median, A/B 2026-09-23) from reading 59 plugin manifests at
  pre-discovery; every launcher-spawned harness process pays it. Accepted by the owner 2026-09-23. The
  text pre-scan was built and measured (side branch `seam/s1-textscan` `d9e862938e`): −10 ms vs
  `af093265e1`, still +51.5 ms vs baseline. Most of the scan's ~21 ms is the directory walk's `stat`s and
  the first config read, not YAML. Retire = cache the declared rows keyed on the plugin roots' mtimes,
  plus skip the gate's config read for bundled `backend`s (note §5). Evidence:
  [`archive/seam-s1-proof-2026-09-23.md`](archive/seam-s1-proof-2026-09-23.md) §4–§5.

---

## Supersedes

- [`archive/2026-08-22-pre-consolidation/19-deferred-debt-ledger.md`](archive/2026-08-22-pre-consolidation/19-deferred-debt-ledger.md)
  — nine still-open rows carried into the debt register; its executed waves (S44–S70, the
  tombstone-registry consolidation, the S56–S58 contract waves) stay archived as history.
- [`archive/2026-08-22-pre-consolidation/REFACTOR_DEBT_AUDIT_2026-08-17.md`](archive/2026-08-22-pre-consolidation/REFACTOR_DEBT_AUDIT_2026-08-17.md)
  — all six RD-H classes verified landed and dropped (RD-H1/H3 2026-08-22, RD-H2/H4/H5/H6
  2026-10-28).
- [`archive/2026-08-22-pre-consolidation/DEAD_CODE_AUDIT_PASS_2_2026-08-18.md`](archive/2026-08-22-pre-consolidation/DEAD_CODE_AUDIT_PASS_2_2026-08-18.md)
  — its §4 rulings, §5 not-swept scope, §6 cross-stack rows and its refusals are carried;
  its landed stages (HA-*, HB-*, H-CLI-*, H-P*, R*) stay archived.
Live provider and drop evidence is sourced from the launcher Brain and is **read-only
from this repo**: `chat-provider-timing-and-speed-2026-08-22.md` and
`mission-control-agent-drop-latency-2026-08-21.md` under
`EterniaLauncher/Launcher_Brain/20 — Active Initiatives/`. Their remedy stages own the
tool-schema design; open row 6 above links to it rather than
restates it.
