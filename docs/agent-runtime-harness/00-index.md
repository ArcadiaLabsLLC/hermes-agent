# Agent Runtime Harness — Master Index

> **What this system is.** The Hermes service consumed by Mission Control and
> Intelligence through focused adapters. It owns operator chat, independent
> native conversations, discussion execution, identity, history, workspaces,
> office and board state. Consumers share runtime authority, not one session.
> Independent conversations reuse the Desktop/TUI engine in runtime-owned
> workers; discussion uses the existing executor without requiring furniture.
> See [transport](03-transport-and-wire.md#native-conversation-methods),
> [lifecycle](04-boot-and-lifecycle.md#native-conversation-workers) and
> [turn ownership](05-chat-turn-lane.md#independent-native-conversations).
> The old goal/task mission lane remains removed.

Consolidated 2026-08-22 from 56 files. The rules that keep it consolidated are
at the bottom; read them before adding a document.

## Operator commands

[10 — Command directory](10-command-directory.md) starts with the task: inspect
placed agents and XY positions, place/retire an agent, chat, manage the environment,
and diagnose the runtime. Its [complete command reference](reference/harness-commands.md)
is generated from the live argparse tree, not a second handwritten registry.

[11 — Gate directory](11-gate-directory.md) lists every check the repository has,
what it guarantees and what runs it; `tests/tooling/test_gate_directory_current.py`
keeps it current.

The [fork feature map](reference/fork-feature-map.md) says what each fork feature does, where it will live
and how each of its files is sorted; the [fork extraction runbook](reference/fork-extraction-runbook.md) says
how a feature moves into its folder.

## The nine domains

Read in this order for a full picture; each stands alone for its own territory.

| Doc | Domain — the question it answers |
| --- | --- |
| [01 — System architecture](01-system-architecture.md) | What the entities ARE: persona template → durable instance → chat root → scene actor; the agent graph; personas and profiles as data; the realm-sync lane (canonical home since 2026-09-03); what the mission-lane removal deleted. |
| [02 — Runtime data and shapes](02-runtime-data-and-shapes.md) | Where state lives: the store layout, SessionDB, the snapshot core and its sections, the core cache and its fingerprint model, event-log offsets and rotation — and the honest status of the O(world) build. |
| [Shared character assignment](character-assignment.md) | Persona inheritance, instance character records, revision-checked edits, migration receipts and legacy compatibility. |
| [03 — Transport and wire](03-transport-and-wire.md) | How shapes leave the process: the serve, the stream and its fold negotiation, patch frames, the RPC lane, the PUSH-vs-RPC fork boundary, and the additive-only wire rule with its cross-repo byte pin. |
| [04 — Boot and lifecycle](04-boot-and-lifecycle.md) | The bundled-desktop build (profile, engine packs, measured phases), then what happens between spawn and authoritative, stage by stage, each with its receipt: boot timeline, prewarm, the first core build, the cache consult, shutdown. |
| [05 — Chat turn lane](05-chat-turn-lane.md) | One chat turn end to end: admission and its guards, the turn-phases contract, model selection cascade, tool-access posture, MCP admission, envelope grants, durability, budgets, the create path, provider dispatch. |
| [06 — Office and board](06-office-and-board.md) | The scene surface: office write verbs on the RPC lane, folds, optimistic rendering vs snapshot truth, drops and their timings, the board's (unmigrated) lane. |
| [07 — Observability](07-observability.md) | How the system is measured: the honesty contract (canonical home), the receipt census (emitter → format → consumer), the audit tools, the zero-scan lesson. |
| [08 — Performance and debt ledger](08-performance-and-debt-ledger.md) | The numbers: live baselines with dates and sources, landed optimizations with shas, the value-ordered burn-down, the open debt register. |
| [09 — Multi-device runtime](09-multi-device-runtime.md) | One account, many machines, one runtime per machine: the target picture, the three tiers, the entities a runtime holds (install, runtime, paired device, paired peer, peer directory), the credential doors and their membership sets, code-free pairing by account grant, dialable addresses, cross-install chat and reads, the runtime that outlives its launcher — and the ledger of what landed. The launcher half is `EterniaLauncher/docs/mission_control/10-multi-device-architecture.md`. Added 2026-09-06: the material was spread over 01/03/04 and eleven plans, and none of them said what the whole was for. |

## planned/ — designed, not implemented

- [The slot setup recipe, as its own design](planned/slot-setup-recipe-2026-11-15.md) — 2026-11-15:
  the recipe lives in the repository (`.eternia/setup/`), one per platform, blank by default, gates nothing, and
  its script runs only on a click. Accepted by the owner; slices 1 (the reader) and 2 (Run on a click) built 2026-11-16.
- [Sharing a Lens monitor's recipe with a workspace](planned/lens-shared-recipes-2026-11-15.md) — 2026-11-15:
  a `lens_recipe` realm-sync family that fills a per-workspace shelf; a pulled recipe becomes a draft only when
  this PC's person adds it. Designed, not built; three hermes slices and one Eternia row.
- [Moving a workspace out of a server-bound realm](planned/workspace-move-out-of-server-realm-2026-11-12.md) — 2026-11-12:
  the four slices and the owner decision. S1–S3 (hermes) are BUILT 2026-11-12 — the truth is
  [03 — Transport and wire](03-transport-and-wire.md) § `runtime.workspace.move_realm`; S4 (Eternia's confirm
  dialog and publish offer) is the part still planned.
- [Leaving and re-joining a server: the local copy stays, the server's realm comes back fresh](planned/rejoin-fresh-realm-2026-11-12.md) — 2026-11-12:
  the owned re-key of a realm that turned local (three classes of place: moves, parks, history), the owed journal
  and its triggers, the local copy's new agents, the fresh adopt, what Eternia is told. Task
  `TASK-REJOIN-FRESH-REALM`; planned, nothing switched over.

- [Agent Console suggestion completion](planned/console-next-prompt-completion-2026-10-27.md) — 2026-10-27 completion recommendations; documentation only, implementation deferred by the owner.

- [Agent Console follow-up suggestions](05-chat-turn-lane.md#opt-in-follow-up-drafts) — implemented through existing native owners; off by default. Historical design is archived and live qualification remains named in the domain queue.
- [QA checkout dependency identity](planned/qa-checkout-dependency-identity-2026-11-05.md) — a pinned QA
  worktree borrows the lender CHECKOUT's environment (`HERMES_DEPENDENCY_CHECKOUT` beside
  `HERMES_DEPENDENCY_ROOT`), refused when the dependency inputs differ. Build rows `RT-QA-CHECKOUT-BORROW-*`.
- [External gateway namespace access](planned/external-gateway-namespace-access-2026-11-05.md) — the owner's own
  gateways as serve clients over the gateway lane with a per-gateway `channel` credential (recommended; the
  shape is the owner's ruling, `RT-EXTERNAL-GATEWAY-SHAPE-RULING`). Build rows `RT-EXTERNAL-GATEWAY-*`.
- [Generated-tree host-path teach](planned/generated-tree-host-path-teach-2026-10-31.md) — a host file
  tool handed a `/doc` · `/runtime` · `/ref` path answers the `launcher_generated_*` verb to use (teach,
  never route); how a generated path is told from a real host one. Build rows `RT-GENERATED-TREE-TEACH-*`.
- [Naming and address map](planned/naming-and-address-map-2026-10-25.md) — machine, install,
  namespace, agent profile, persona instance, realm workspace and repo slot as one typed address;
  the as-built map verified 2026-10-25 and the owner's rulings; the hermes half shipped 2026-10-25..26,
  the launcher half is its row `MC-ADDRESS-VALUE-LAUNCHER`.
- [POSIX runner scratch under the named test-temp root](planned/posix-runner-scratch-root_2026-10-30.md) —
  `HERMES_TEST_TMP_ROOT` owns the per-file runner's own scratch on POSIX too (one additive line
  upstream, the seam in `scripts/_fork_runner.py`) and the 40-byte AF_UNIX budget a named root keeps.
- [Chat head per agent profile](planned/chat-head-per-profile-2026-10-26.md),
  [chat folder in the namespace](archive/chat-folder-in-namespace-2026-10-26.md) — the build plans for
  naming-map rulings 4 and 5. Ruling 6's plan, [machine roots' two halves](archive/machine-roots-two-halves-2026-10-26.md),
  is built and archived.

Everything in [planned/](planned/) is a design that has NOT shipped. One file
per plan, each carrying its evidence and the gate that opens the work. The
domain docs link into this folder from their `## Open rows`; nothing in a
domain doc describes unbuilt behavior. When a plan ships, its file's content
moves into the owning domain doc as verified truth and the planned file leaves
`planned/` in the same commit — **deleted** when nothing in it outlives the
fold-in, **moved to `archive/`** under a sha-stamped header when it carries
evidence (measurements, falsified assumptions, rejected designs) that the domain
doc states the conclusion of rather than the proof. Field notes are always the
second kind. A plan whose header still says "not built" after it shipped is
corrected BEFORE it moves, so the archive never receives a document that lies
about the code it shipped (operator ruling, 2026-08-30).

## archive/ — history, not truth

[archive/2026-08-22-pre-consolidation/](archive/2026-08-22-pre-consolidation/)
holds all 56 pre-consolidation files unchanged (`git log --follow` preserves
their history). Each domain doc's `## Supersedes` names the archived files it
replaces. Archived docs are quotable as history only — several were verified
stale at consolidation time, and every claim worth keeping was re-verified
against code before it entered a domain doc. If an archived claim is not in a
domain doc, treat it as unverified or false until re-proven.

`archive/` also holds **shipped plans and their field notes**, moved out of
`planned/` at the landing that finished them (first wave 2026-08-30). The
sentence above governs them identically — the domain doc and the code are the
truth. Each one names its shipping shas in its header, and where a plan's own
findings were later measured false, the correction is stamped in the section
that carried the claim rather than only at the top.

## Not in this tree

- `harness-skills/` — live installed source (tests read it), not prose.
- `upstream-prs/` — PR material for the upstream boundary.
- The launcher's own docs — `EterniaLauncher/Launcher_Brain/` (its latency
  initiative docs are cited from 07/08 where their numbers are load-bearing).
- General Hermes CLI docs — the rest of `docs/` (gateway, billing, middleware,
  mcp-expansion) is not Mission Control canon.

## The rules that keep this consolidated

1. **A domain doc states implemented, verified truth only.** Every factual
   claim carries a code anchor (`path:line` or named symbol), a quoted receipt,
   or sits under an explicit `## Unverified carry-forward` naming its source.
2. **Unimplemented work goes in `planned/`, one file per plan** — evidence and
   opening gate included. Domain docs link; they do not inline.
3. **No new root files.** New knowledge folds into the owning domain doc (or a
   planned file). A dated plan/audit/scout file at the root is the sprawl this
   consolidation removed; if a document cannot be folded, the domain partition
   is wrong and should be re-argued instead of bypassed. The operator-requested
   `10-command-directory.md` and `11-gate-directory.md` (added
   2026-10-18) are navigation exceptions, not architecture domains; generated syntax lives under `reference/`, and behavior
   remains in the owning domain docs.
4. **Staleness is the enemy.** When code moves, the domain doc moves in the
   same change set, or the claim is deleted. An anchor that no longer supports
   its sentence is a defect, not a nuisance.
5. **The wire rule rides above all docs:** observability lands as log receipts,
   never as new keys on the parity envelope — byte-pinned goldens on both repos
   enforce it (see 03 and 07).
