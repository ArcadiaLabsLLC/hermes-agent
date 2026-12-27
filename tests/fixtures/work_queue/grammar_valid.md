---
type: queue
program: fixture
status: open
---

<!-- The work-queue row grammar: one valid row per status and per BLOCKED
reason, each `- **`<ID>` — <title>** · …` on one line. Shared contract (plan
docs/mission_control/subsystems/WORK_QUEUE_BOARD_2026-10-16.md D3, ADR 0025's
2026-10-18 amendment); hermes and backend port these lines to gate their own
queues. -->

- **`FX-READY` — Ready row** · surface · READY 2026-10-16
- **`FX-READY-PLAN` — Ready row with a plan** · READY 2026-10-16: plan `docs/mission_control/subsystems/WORK_QUEUE_BOARD_2026-10-16.md`
- **`FX-OWNER-DECISION` — Owner decision row** · BLOCKED 2026-10-16: owner decision — Ship the pill read-only? · Recommend: yes, writes wait for an ask
- **`FX-OWNER-SITTING` — Owner sitting row** · BLOCKED 2026-10-16: owner sitting (look at the board at 1280×800 on the desktop)
- **`FX-BACKEND` — Backend row** · BLOCKED 2026-10-16: backend — `PLATFORM-QUEUE-READ` the "queue read model" row
- **`FX-HERMES` — Hermes row** · BLOCKED 2026-10-16: hermes — `RT-SLOTS-SHOW` the "slots.show path" row
- **`FX-UPSTREAM` — Upstream row** · BLOCKED 2026-10-16: upstream — flutter/flutter#12345
- **`FX-ANOTHER-LANE` — Another lane row** · BLOCKED 2026-10-16: another lane — `FX-READY` lane w1016c-mc
- **`FX-DEFERRED` — Deferred row** · DEFERRED 2026-10-16: owner: "after the release" until 2026-11-01
- **`FX-NEEDS-PLAN` — Needs plan row** · NEEDS PLAN 2026-10-16: the read path and card fields
- **`FX-RULED` — Ruled row** · RULED 2026-10-16: one board per repo · READY 2026-10-16
- **`FX-TAKEN` — Taken row** · READY 2026-10-16 · **TAKEN 2026-10-16 w1016c-mc**
- **`FX-CODE-SPAN` — Code span row** · the separator `a · b` inside code · READY 2026-10-16
  - **`FX-NESTED` — Nested row** · READY 2026-10-16
- **`FX-LAUNCHER` — Launcher row** · BLOCKED 2026-10-18: launcher — `FX-TAKEN` the launcher half
- **`FX-ASSIGNEE` — Assigned row** · assignee: persona:alice · READY 2026-10-18
- **`FX-PERSONA-TAKEN` — Persona-claimed row** · READY 2026-10-18 · **TAKEN 2026-10-18 persona:pi_alice_01**
- **`WORK-A2B3C4` — Engine-minted row** · assignee: persona:pi_alice_01 · READY 2026-10-18
- **`FX-SKILLS` — Lent-skills row** · assignee: persona:alice · skills: `git-workflow`, `eternia/qa` · READY 2026-10-19
- **`FX-REQUIRES` — Host-bound row** · READY 2026-10-26 · REQUIRES windows, macos
- **`FX-TAKEN-PLACED` — Placed-claim row** · READY 2026-10-27 · **TAKEN 2026-10-27 w1027a-mc on box-1 as qa-user in wt-w1027a-mc**
- **`FX-GROUP` — Grouped row** · group: companion-templates · READY 2026-11-01
- **`FX-LIVE-CHECK` — Live check row** · LIVE CHECK 2026-11-12: open the board and read the pill · REQUIRES windows, linux · handoff 2026-11-12: the builder ran out of context before the live read
- **`FX-LIVE-CHECK-LANE-HANDOFF` — Live check with a handoff that names its lane row** · LIVE CHECK 2026-11-12: open the board and read the pill · handoff 2026-11-12 (w1112b-lane): the pill shows only on Windows and this lane ran on Linux · REQUIRES windows
- **`FX-DECISION` — Decision row** · DECISION 2026-11-12: Should the pill be amber? · Recommend: yes, it waits on you
- **`FX-DECISION-ALONE` — Decision with no recommendation row** · DECISION 2026-11-12: Round or square?
- **`FX-RULED-NO-COLON` — Ruling with words before its colon row** · RULED 2026-12-27 owner: yes · READY 2026-12-27
- **`FX-QUOTED-CLAIM` — A row that quotes `**TAKEN 2026-12-27 lane-q**` is not claimed** · the mark `**TAKEN 2026-12-27 lane-q**` · READY 2026-12-27
- **`FX-CLAIM-SPACED-ACCOUNT` — Claim by an account with a space row** · READY 2026-12-27 · **TAKEN 2026-12-27 lane-a on box-1 as QA User in wt-a**
- **`FX-CLAIM-BRANCH` — Claim naming its branch row** · READY 2026-12-27 · **TAKEN 2026-12-27 lane-a on box-1 as qa-user in wt-a at q/a/b**
- **`FX-READY-RECOMMEND` — Ready row with a recommendation** · READY 2026-12-27 · Recommend: yes
- **`FX-STATUS-WORD-IN-PROSE` — Status word in the prose row** · READY 2026-12-27 · DEFERRED until May, then not
- **`FX-WAITS-ROWS` — Row waiting for rows** · DEFERRED 2026-12-27: later · waits: `FX-READY`, launcher `FX-A` and hermes `FX-B`, backend `FX-C`
- **`FX-WAITS-EVENTS` — Row waiting for events** · DEFERRED 2026-12-27: later · waits: mac-sitting, phone-sitting, v0.1, android-box, stripe-enrol, owner-ruling
- **`FX-NOTES-BELOW` — Row with a list below** · READY 2026-12-27
  * a note
- **`FX-STEPS-BELOW` — Row with steps below** · READY 2026-12-27
  1. a step
- **`FX-BULLET-BELOW` — Row with a bullet below** · READY 2026-12-27
  - a bullet
