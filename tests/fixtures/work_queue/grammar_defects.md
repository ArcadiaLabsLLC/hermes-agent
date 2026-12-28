---
type: queue
program: fixture
status: open
---

<!-- One row per failure arm the grammar gate reds on. -->

- **`FX-NO-STATUS` — No status row** · surface · the plan is written
- **`FX-TWO-STATUSES` — Two statuses row** · READY 2026-10-16 · BLOCKED 2026-10-16: backend — row
- **`FX-UNKNOWN-REASON` — Unknown reason row** · BLOCKED 2026-10-16: vibes — nothing
- **`FX-NO-DATE` — Status word without a date row** · READY
- **No ID row** · READY 2026-10-16
- **`FX-DUPLICATE` — Duplicate ID row, first** · READY 2026-10-16
- **`FX-DUPLICATE` — Duplicate ID row, second** · READY 2026-10-16
- **`FX-WRAPPED` — Wrapped row** · the text runs on
  to a second line · READY 2026-10-16
- **`FX-BAD-ASSIGNEE` — Bad assignee row** · assignee: bob · READY 2026-10-18
- **`FX-TWO-ASSIGNEES` — Two assignees row** · assignee: persona:alice · assignee: persona:bob · READY 2026-10-18
- **`WORK-ABCDE` — Short engine-minted ID row** · READY 2026-10-18
- **`FX-BARE-SKILL` — Bare skill row** · skills: git-workflow · READY 2026-10-19
- **`FX-TWO-SKILLS` — Two skills segments row** · skills: `a` · skills: `b` · READY 2026-10-19
- **`FX-BAD-HOST` — Unknown host row** · READY 2026-10-26 · REQUIRES windos
- **`FX-TWO-REQUIRES` — Two REQUIRES segments row** · READY 2026-10-26 · REQUIRES windows · REQUIRES linux
- **`FX-CLAIM-NO-PLACE` — Claim naming no machine row** · READY 2026-10-27 · **TAKEN 2026-10-27 w1027a-mc**
- **`FX-EMPTY-GROUP` — Empty group row** · group: · READY 2026-11-01
- **`FX-UPPER-GROUP` — Uppercase group row** · group: Companion · READY 2026-11-01
- **`FX-CODE-GROUP` — Code-span group row** · group: `a` · READY 2026-11-01
- **`FX-TWO-GROUPS` — Two group segments row** · group: a · group: b · READY 2026-11-01
- **`FX-CLOSED-LIVE` — Live row carrying an outcome** · READY 2026-11-02 · DONE 2026-11-02 3f9c2a1
- **`FX-BARE-LIVE-CHECK` — Live check that says nothing row** · LIVE CHECK 2026-11-12
- **`FX-BARE-DECISION` — Decision that asks nothing row** · DECISION 2026-11-12
- **`FX-RETIRED-OWNER` — Retired owner ruling opener row** · READY 2026-11-12 · OWNER RULING 2026-10-15: stays deferred
- **`FX-RETIRED-PLAN` — Retired plan opener row** · PLAN written 2026-10-15 · READY 2026-11-12
- **`FX-LIVE-CHECK-NO-HANDOFF` — Live check that does not say why its builder could not check it row** · LIVE CHECK 2026-11-12: open the board and read the pill · REQUIRES windows, linux
- **`FX-LIVE-CHECK-EMPTY-HANDOFF` — Live check whose handoff says nothing row** · LIVE CHECK 2026-11-12: open the board and read the pill · handoff 2026-11-12:
- **`FX-OWNER-NO-RECOMMEND` — Owner decision with no recommendation row** · BLOCKED 2026-11-12: owner decision — amber or cyan
- **`FX-RULED-UNDATED` — Ruling with no date first row** · READY 2026-11-28 · RULED owner 2026-11-23: stays deferred
- **`FX-LEAD-ID-ALONE`** — **Lead whose ID stands alone in its bold row** · READY 2026-11-28
- [ ] **`FX-CHECKBOX` — Checkbox row** · NEEDS PLAN 2026-10-16: whatever
- **`fx-lower` — Lowercase ID row** · READY 2026-12-27
- **`FX-OPEN-LEAD` — Lead that never closes row · READY 2026-12-27
- **`FX-RUNS-ON-UNINDENTED` — Row running on with no indent** · READY 2026-12-27
to a second line
- **`FX-TWO-WAITS` — Two waits segments row** · DEFERRED 2026-12-27: later · waits: v0.1 · waits: mac-sitting
- **`FX-EMPTY-WAITS` — Empty waits row** · DEFERRED 2026-12-27: later · waits:
- **`FX-UNKNOWN-WAIT` — Unknown wait row** · DEFERRED 2026-12-27: later · waits: a mac
- **`FX-WAITS-PROSE` — Wait with prose after it row** · DEFERRED 2026-12-27: later · waits: `FX-READY` (its look)
- **`FX-ASSIGNEE-NO-SPACE` — Assignee with no space row** · assignee:persona:alice · READY 2026-12-27
- **`FX-NO-HOST` — REQUIRES naming no host row** · READY 2026-12-27 · REQUIRES
- **`FX-REPEATED-HOST` — Host named twice row** · READY 2026-12-27 · REQUIRES linux, linux
- **`FX-CLAIM-NO-MACHINE` — Claim with an account and no machine row** · READY 2026-12-27 · **TAKEN 2026-12-27 lane-a as qa-user in wt-a**
- **`FX-EMPTY-TASK` — Empty task row** · task: · READY 2026-12-27
- **`FX-UPPER-TASK` — Uppercase task row** · task: Pills · READY 2026-12-27
- **`FX-TWO-TASKS` — Two task segments row** · task: a · task: b · READY 2026-12-27
- **`FX-TASK-IN-GROUP` — Task in a group row** · task: a · group: b · READY 2026-12-27
- **`FX-RETIRED-VERDICT` — Retired verdict opener row** · READY 2026-12-27 · VERDICT 2026-10-15: keep
- **`FX-RETIRED-DESIGN` — Retired design opener row** · READY 2026-12-27 · DESIGN: one door
- **`FX-RETIRED-VERIFY` — Retired verify opener row** · READY 2026-12-27 · VERIFY on the desktop
- **`FX-LIVE-CHECK-UNDATED-HANDOFF` — Live check whose handoff has no date row** · LIVE CHECK 2026-12-27: read the pill · handoff: context spent
