# 08 — Performance and debt ledger

What this runtime actually costs, measured, and what it still owes. Every number below
carries the date it was taken and the receipt, log line or commit it came from — a
performance number without a source is a rumour, and this file is where rumours go to
die. The burn-down is ordered by value, not by how interesting the work is. Rows that
were convicted and then refused with a measurement are listed too, so nobody spends a
week re-deriving a decision that was already paid for.

---

## Open rows

### The A→B→A cross-install cycle guard — OPEN, BY DESIGN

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

---

## Debt register

Open refactor and dead-code rows only.

**From [`19-deferred-debt-ledger.md`](archive/2026-08-22-pre-consolidation/19-deferred-debt-ledger.md):**

- The `memory` parallel-authority ruling is owed: under the unbounded runtime default the
  upstream `memory` tool is on every chat lane's schema, so it and profile memory
  (`MEMORY.md` / `USER.md`) are two authorities over one question, and an agent can write
  where the profile-memory lane does not read.
- `hermes_cli/env_loader.py` keeps a `Path.home() / ".hermes"` fallback in its defensive
  process-home resolver.

**From [`DEAD_CODE_AUDIT_PASS_2_2026-08-18.md`](archive/2026-08-22-pre-consolidation/DEAD_CODE_AUDIT_PASS_2_2026-08-18.md):**

- `head_agent_profile` — inert config field; recommendation *defer*, trigger "next
  contract bump" (2 lines are not worth a cross-stack golden regeneration).
- `realm bind-server` / `workspace add-agent|remove-agent` — is `server_id`/`agent_ids`
  write-once-at-create? A yes cuts three verbs and three store methods. Each has exactly
  one production caller (its own CLI verb), so this is a data-model ruling, not a cleanup.
- `contract_manifest` — keep the constant after `contracts dump`, re-word the KEPT pin's
  rationale.
- Pet-gallery empty keys — keep for shape parity, comment why.
- Cross-stack, launcher-owned (verified against the launcher tree 2026-10-28):
  `runtime.office.unsubscribe` is still served
  (`agent_runtime/rpc_methods/office_read.py::_runtime_office_unsubscribe`) and still has
  zero launcher callers (NEW-2); `provider_auth_expired` still has no hermes producer
  (it is only a row in `hermes_cli/harness_parts/errors.py`'s exit-code table), and the
  launcher still feeds it as a bridge error code
  (`EterniaLauncher/test/features/mission_control/mission_control_snapshot_test.dart`).
- Not swept, so absence of a row is not a clean bill: intra-function dead branches inside
  live handlers of `harness_parts/persona/`; `realm_sync/` internals;
  `serve/socket/serve_socket/` lock and lease semantics; several wire-token vocabularies; `tests/` as subjects.
- Refused with evidence — do not re-derive: `harness contracts dump` (the only reader of
  `contract_manifest`) and H-CLI-5's store follow-ons.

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
  purpose. The debt this repays is
  attribution: a Mac-side edit of a CRLF file turned a +149-line stage into a
  2513-line whole-file rewrite nobody could review.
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
  — still-open rows carried into the debt register; its executed waves (S44–S70, the
  tombstone-registry consolidation, the S56–S58 contract waves) stay archived as history.
- [`archive/2026-08-22-pre-consolidation/REFACTOR_DEBT_AUDIT_2026-08-17.md`](archive/2026-08-22-pre-consolidation/REFACTOR_DEBT_AUDIT_2026-08-17.md)
  — all six RD-H classes verified landed and dropped (RD-H1/H3 2026-08-22, RD-H2/H4/H5/H6
  2026-10-28).
- [`archive/2026-08-22-pre-consolidation/DEAD_CODE_AUDIT_PASS_2_2026-08-18.md`](archive/2026-08-22-pre-consolidation/DEAD_CODE_AUDIT_PASS_2_2026-08-18.md)
  — its §4 rulings, §5 not-swept scope, §6 cross-stack rows and its refusals are carried;
  its landed stages (HA-*, HB-*, H-CLI-*, H-P*, R*) stay archived.
