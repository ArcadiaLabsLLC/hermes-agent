---
type: adr
id: 0011
status: amended-by-0012
date: 2026-09-21
tags: [adr, brain, process]
---

# 0011 — One brain per repo, one Mission Control queue in the launcher

> [!summary]
> This vault (`Harness_Brain/`) is the hermes fork's child brain, shaped like `Launcher_Brain/` and routed from the same parent. It adopts the launcher's ADR 0025 work-tracking rule (one master TODO of pointers, one queue per DOMAIN, reports split on arrival, claim-before-start). **Mission Control's queue stays in the launcher's vault and covers both repos** — the domain is the surface, not the checkout. This vault holds exactly one queue, [[fork-hygiene-queue]], for the repository as a fork.

> [!note] Amended 2026-09-22
> The queue clause is superseded: the hermes half of Mission Control is now [[runtime-queue]] in this vault, split by ownership — [[0012 — The hermes half of Mission Control is queued here, split by ownership]]. The rest stands.

> [!note] Amended 2026-10-18 — the row grammar is the launcher's, and lives here
> Owner decisions 2026-10-18: the launcher's queue-row grammar is canonical across the three repos, every row carries an ID, and `VERDICT` is retired in favour of `BLOCKED … owner decision` / `RULED`. The launcher's Mission Control Queues tab reads this vault's `type: queue` notes straight from the checkout, so a row off the grammar is invisible or mis-filed on the owner's board. § Row grammar below is the grammar's one home in this repo; `tests/tooling/test_work_queue_row_grammar.py` enforces it on every `type: queue` note under `Harness_Brain/`. From 2026-12-27 the reference is the example rows in `tests/fixtures/work_queue/`: this repo owns them, the launcher and the backend carry copies, and each repo's own reader answers every one alike, with no exceptions. The reader here, for the board, its writer, `scripts/work_row.py` and the check, is `agent_runtime/work/boards/work_store/grammar/`. A closed row is held to its ID and its outcome only. Amended 2026-10-18 (Work W1): the optional assignee segment and engine-minted WORK-<6> IDs; the launcher's twin amendment is ADR 0025 "Amendment 2026-10-18b". Amended 2026-10-19 (p10-work S1): the optional `skills:` segment; the launcher's twin is ADR 0025 "Amendment 2026-10-19".

## Row grammar

Identical in the launcher, this repo and the backend; do not diverge. A rule is changed together with an example row that shows it.

- **One physical line per row:** `- **`<ID>` — <title>** · <segment> · …` (no `- [ ] ` checkbox).
- **`<ID>` is required**, uppercase `^[A-Z0-9][A-Z0-9._-]*$`, unique across this vault's queues. Mint a domain-prefixed short slug (`RT-…` in [[runtime-queue]], `FORK-…` in [[fork-hygiene-queue]]); never renumber an existing ID.
- **Segments** are separated by ` · ` outside backticks. A pointer is a backticked repo-relative path, optionally `path:line` or `path::symbol`; another repo's file carries its repo prefix.
- **EXACTLY ONE status segment:**
  - `READY <date>` — a lane can start it now;
  - `BLOCKED <date>: <reason> — <detail/pointer>`, reason ∈ {`owner decision`, `owner sitting`, `backend`, `hermes`, `launcher`, `upstream`, `another lane`}. `backend` / `hermes` / `launcher` name the sibling repo the row waits on; `upstream` means only a blocker outside the three repos (NousResearch, a provider, a library); `another lane` is a lane in this repo. A live serve, the Windows box or an idle workstation is `owner sitting`. **A lane-blocked row names the row it waits on, so it cannot sit in limbo** (owner, 2026-10-18): for `backend`, `hermes`, `launcher` and `another lane` the text after ` — ` opens with the blocking row's ID in backticks — `BLOCKED <date>: launcher — `MC-SOME-ROW` <detail>`. A same-repo (`another lane`) ID must be a row in this vault unless the repo is named right after it. A row that waits on several lists them there, each later one of another brain with its brain's word first: `` `A` then `B` and backend `C`: why ``. `upstream`, `owner decision` and `owner sitting` need no ID. The lint's ceiling for rows without one (`BLOCKER_ID_CEILING`) is 0;
  - `DEFERRED <date>: <why>`;
  - `NEEDS PLAN <date>: <what the plan must decide>` — the honest default for unscoped work;
  - `LIVE CHECK <date>: <what to drive and what to read>` — everything else on the row is built; what is left is driving the app and reading the result — a read the row's builder could not do itself, with the reason in a ` · handoff <date>: …` segment, which the grammar requires (`LIVE CHECK NEEDS HANDOFF`) (owner 2026-11-12: "the same agent can open the qa to check too"; the rule is `EterniaLauncher/docs/agent_context/WORK_TRACKING.md`). Startable, like READY and NEEDS PLAN: a lane claims it, a task with one reads READY, and it still carries `REQUIRES windows, linux` (2026-11-12 amendment, owner: "add a live check status like needs plan"; `RT-QUEUE-LIVE-CHECK-STATUS`, launcher `QUEUE-LIVE-CHECK-STATUS-TOOLS-AND-RULES`). The board offers a row to a planned wave (`select_for_wave`, `agent_runtime/work/boards/row_policy.py`) only while it is READY;
  - `DECISION <date>: <the question, in plain English>` — the row waits on the owner's answer (same amendment, owner: "maybe there should be DECISION so they are all easily findable from standard blocked?"). Not startable: it holds its task as `BLOCKED <date>: owner decision` does, an optional ` · Recommend: <answer>` after it is read as before, and a task whose live subtasks all wait with a DECISION first reads `BLOCKED <date>: owner decision — `<that subtask>` … · Recommend: answer `<that subtask>``, which holds no other close. `owner sitting` stays a BLOCKED reason.
- **An open owner question** is `DECISION <date>: <question> · Recommend: <answer>` (from 2026-11-12), or the earlier `BLOCKED <date>: owner decision — <question> · Recommend: <answer>`, still read; an agent's own row tool and a drop on the board's "needs you" column write the question as `DECISION`. A `LIVE CHECK` or `DECISION` with no body is a defect (the launcher's `FX-BARE-*` fixture rows). Once answered it becomes a `RULED <date>: <decision>` record beside a real status.
- **Records beside the status:** `RULED <date>: <decision>`, always dated; write new ones with the colon straight after the date (`RULED 2026-10-15: owner — …`), which is the form the board reads as a ruling (older `RULED <date> owner: …` records are kept as written). `VERDICT`, `DESIGN`, `OWNER`, `PLAN` and `VERIFY` are not statuses and never open a segment. **Evidence and rewrite records (2026-11-12, owner: "the filing of the new rows seems to be lower quality than expected" — "good idea"):** a row labels what it states with an evidence segment (` · seen live: …`, ` · guess: …` and the others the rule lists), carries ` · done when: …`, and a row rewritten before it is built keeps its old title in ` · rewritten <date>: was …`. They are ordinary segments the grammar reads and does not gate. A task's follow-ups are rows under its follow-up task from the minute they arrive, never lines on the task row (owner 2026-11-12, "agreed", then "Yes, apply them" to an independent review of the first wording). The rule's one home is `EterniaLauncher/docs/agent_context/WORK_TRACKING.md`, "A row says what was SEEN…" and "A task closes when…".
- **Claim:** `**TAKEN <date> <who>**` on the row's own line — after a bare `READY <date>` as its own ` · ` segment. A claim, never a status. What `<who>` holds: "Claim place" below.
- **Assignee (amendment 2026-10-18, Work W1):** an optional segment `assignee: persona:<token>` names who the
  row is FOR — `<token>` is a persona instance id (this instance) or a persona id (any instance of that
  persona); the token is `[A-Za-z0-9_.-]+`. At most one such segment; a segment opening `assignee:` in any
  other shape is a defect. A claim for an agent is
  `**TAKEN <date> persona:<instance_id> on <machine>**`; a claim by a
  lane keeps its lane name. The assignee is not a status and does not change the status.
- **Skills (amendment 2026-10-19, p10-work S1):** an optional segment `skills: `<slug>`, `<slug>`` lends
  skills to whoever works the row; each slug is a code span of `[A-Za-z0-9_./-]+`; at most one such
  segment; a segment opening `skills:` in any other shape is a defect. The launcher's twin is ADR 0025
  "Amendment 2026-10-19".
- **Group (amendment 2026-11-02, twin of launcher ADR 0025's 2026-11-01 amendment):** an optional segment
  `group: <slug>` names the feature a row belongs to, the same slug in all three brains; the slug is bare
  (no code span) `[a-z0-9][a-z0-9.-]*`, written first after the bold lead. At most one such segment; a
  segment opening `group:` empty or in any other shape is a defect. A row citing a `planned/` doc carries
  one (the lint's `GROUP_MISSING_CEILING` is 0). The code reads it as `Row.group`, serves it on every
  `runtime.work.list` row, filters by `group?` and writes it from `runtime.work.start`'s `group?`. Plan:
  `EterniaLauncher/docs/mission_control/subsystems/QUEUE_ROW_GROUPS_2026-11-01.md`.
- **Task (amendment 2026-11-09, `RT-QUEUE-TASKS-GRAMMAR`, twin of launcher ADR 0025's 2026-11-09 amendment):**
  `task: <slug>` (same slug shape) makes the row the TASK of that slug, the plain-English parent of every row
  whose `group:` is the slug or a dotted `<slug>.<sub>`; a task row carries no `group:`, and an empty,
  malformed or second `task:`, or one beside a `group:`, is `BAD TASK`. Every row is a task or a subtask; across
  this vault and the sibling brains checked out beside it the lint names `TWO TASKS`, `GROUP HAS NO TASK`
  (only with both siblings visible), `ROW HAS NO TASK` and `TASK TITLE` (a code span, path or row ID in the
  title, or over 100 characters) — `agent_runtime/work/boards/work_store/tasks.py::task_defects`, the no-task pair under
  the shrink-only `TASK_DEFECT_CEILING` (0). A claim (`runtime.work.claim`, `scripts/work_row.py claim`) refuses a
  subtask whose task holds its subtasks back (`task_not_ready`): a task that is DEFERRED, NEEDS PLAN, a DECISION, or
  BLOCKED on an owner reason of its own. A close archives a task with its last open subtask (only with both sibling
  brains checked out beside this one) and sets a BLOCKED task READY once one of its subtasks can start. Plan:
  `EterniaLauncher/docs/mission_control/subsystems/QUEUE_TASKS_AND_SUBTASKS_2026-11-09.md` D1–D4, D7.
- **Claim place (amendment 2026-10-27, twin of launcher ADR 0025's 2026-10-26 amendment):** a lane claim is
  `**TAKEN <date> <lane> on <machine> as <git account> in <worktree>**`; one dated 2026-10-27 or later with no
  `on <machine>` is a defect. Persona claims and earlier marks are exempt. `scripts/work_row.py claim` fills the place
  itself (`--machine`, `--account`, `--worktree` override it); a batch lane's claim ends with ` at <branch>`.
- **Host (amendment 2026-10-27, twin of launcher ADR 0025's 2026-10-26b amendment):** an optional segment
  `REQUIRES <host>[, <host>…]` (host `windows` | `macos` | `linux`, each once) names the OS a row must be
  worked on — a record like RULED, never a status. An unknown or repeated host, no host, or a second
  `REQUIRES` segment is a defect.
- **Wait (`waits:`):** a DEFERRED or BLOCKED row names what it waits for in `waits: <entry>[, <entry>…]`: a backticked
  row ID, the brain's word first for another brain (`` launcher `BRAIN-A` ``), or an event of `mac-sitting`,
  `phone-sitting`, `v0.1`, `android-box`, `stripe-enrol`, `owner-ruling`. A BLOCKED row whose status already lists the
  rows it waits on needs none. An unreadable or second `waits:` is a defect, and the lint allows no waiting row without one
  (`WAITS_MISSING_CEILING` is 0). A close LISTS the rows whose field names the closed row; it never changes their status.
- **Closing ARCHIVES (amendment 2026-11-03, `RT-QUEUE-ARCHIVE-GRAMMAR`; launcher plan
  `EterniaLauncher/docs/mission_control/subsystems/QUEUE_CLOSED_ROW_ARCHIVE_2026-11-02.md` D1–D6):** a closed row
  is moved, never deleted, to `Harness_Brain/80 — Archive/Queues/<queue stem>-<YYYY-MM>.md` (`type:
  queue-archive`, `queue:`, `program:`, `month:` frontmatter and one banner line; the month is the outcome's
  date), as the live line with its `**TAKEN …**` mark removed and its status (with any `Recommend:` after it)
  replaced by ONE outcome: `DONE <date> <commit>`, `REFUTED <date> <commit>` (`<commit>` 7–40 lowercase hex,
  or `here` when the delivery is the close commit; a commit of a sibling repository is followed by
  `outcome repo: <repo>`) or `CLOSED <date>: owner — <the owner's words>`; then at
  most one `result: <line ≤ 300>` and one `review: <words>`. An outcome on a live row is `CLOSED ROW LIVE`; a
  status or claim on an archived row `ARCHIVE ROW OPEN`; zero, two or a malformed outcome `BAD OUTCOME`; an
  ID both live and archived `ARCHIVED ROW LIVE`. The close is `scripts/work_row.py close <ID> --done <sha>`
  (or `--refuted <sha>` / `--owner "<words>"`; a sibling repository's commit is `<repo>@<sha>`), one queue-only commit
  after the delivery; it refuses a commit that is not on the branch it pushes to (`sha_not_on_main`), and the Work
  writer's close runs the same step (`close_step.py::close_and_step`). In the same commit it puts every row of this
  brain that was BLOCKED on the closed row alone back to READY with an `unblocked` segment. The lint parses the current
  and previous month in full and ID-scans every month. Nothing checks here that a row that left a live queue has an
  archive line (that test was deleted 2026-12-22): never drop a finished row by hand or with `delete`.
- **Engine-minted IDs (amendment 2026-10-18, Work W1):** a row the Work writer appends is `WORK-<6>` —
  `WORK-` plus six base32 characters (`[A-Z2-7]{6}`), minted by `grammar/rows.py::mint_id`, unique within the brain like
  any ID. Lane rows keep their domain prefixes; nothing existing is renumbered.

## Context

The hermes side had no brain: standing rulings lived in one operator's per-machine session memory, cursors in plan headers. Opening a second Mission Control queue here would create the "two copies of a moving list" defect ADR 0025 retires. The operator asked for the vault on 2026-09-21 ("populate the new obsidian brain … with our fork specific logic").

## Decision

- Folders mirror the launcher: `00 — Maps`, `10 — Programs`, `20 — Active Initiatives`, `30 — Decisions`, `40 — Cross-Brain`, `50 — Agent Handoffs`, `60 — Operations`, `80 — Archive`, `Templates`.
- Truth routing: the canon (`docs/agent-runtime-harness/`) and the fork contract (`docs/downstream-development.md`) own facts; this vault owns navigation, WHY, cursors, handoffs and gotchas; session memory is scratch that graduates here.
- Cross-repo cites use a repo prefix in backticks, never a link (this repo's `scripts/doc_cite_adjacency.py` walks `docs/agent-runtime-harness` only, but the convention is shared).
- The vault is committed (like `Launcher_Brain/`), its `.obsidian/` settings too.

## Consequences

- The launcher's vault points here: `EterniaLauncher/Launcher_Brain/40 — Cross-Brain/Harness Brain Pointer.md`.
- Runtime findings are filed in [[runtime-queue]] (amended by 0012), cross-repo ones on the side that must move first.

## Alternatives

A brain in the parent for both (rejected: repo-relative links break across machines); no brain, memory only (rejected: per-machine, per-operator, invisible to lanes).
