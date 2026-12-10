# Hermes Agent — fork-side session rules

This file is fork-owned; it does not exist in `NousResearch/hermes-agent`. Upstream's
development guide is [AGENTS.md](AGENTS.md); the fork's working contract is
[docs/downstream-development.md](docs/downstream-development.md); the runtime canon is
[docs/agent-runtime-harness/00-index.md](docs/agent-runtime-harness/00-index.md). Those
three own the facts. This file owns how a session works in this repository: the brain,
subagents, git, and where the test rules live. A rule is
stated once, as a fact, with the measurement or incident that bought it where one exists.

# Obsidian Brain Network

This repo carries its project vault at `Harness_Brain/`. It is the hermes fork's child
brain: navigation, decision rationale, in-flight snapshots, handoff primers, operational
gotchas. It never duplicates the canon.

Start here:

- `Harness_Brain/Brain Index.md` — routing table and the brain network.

Brain network links from this repo (paths are repo-relative; the launcher is under the
Unreal tree, not beside this checkout):

- Launcher sibling brain: `../../Unreal Engine/Engine/Launcher/EterniaLauncher/Launcher_Brain/`
- Parent/company brain: `../../Unreal Engine/Engine/ArcadiaLabs_Brain/`
- Backend sibling brain: `../../Unreal Engine/Engine/EterniaBackend/eternia-backend/EterniaBackend_Brain/`

Brain-routing rules:

- Runtime and fork truth belongs in `docs/`; the brain cites it and records the WHY.
- Mission Control and Intelligence consume the same runtime authorities through
  typed ports; Intelligence is Launcher's AI umbrella, with Chat one route.
  Provider catalog, authentication, credentials and health remain Hermes-owned.
  Runtime work is split by
  REPOSITORY: a row lives where its fix lives. The hermes half is
  `Harness_Brain/20 — Active Initiatives/runtime-queue.md`, grouped by the Fork Boundary
  Map's three kinds of file (fork-owned / seams / upstream-owned) so the heading says what
  a lane may edit; the launcher half is the launcher's
  `Launcher_Brain/20 — Active Initiatives/mission-control-queue.md`. A cross-repo finding
  is filed on the side that must move first and names the other. Fork findings (CI, the
  suite, the mutation gate, upstream reds) go to
  `Harness_Brain/20 — Active Initiatives/fork-hygiene-queue.md` whichever repo noticed
  them. Rulings: `Harness_Brain/30 — Decisions/0012` (amending `0011`).
- Cite a file in another repo with its repo prefix in backticks
  (`EterniaLauncher/docs/…`, `eternia-backend/…`), never as a link. No machine paths in
  committed notes.
- Treat `.obsidian/` as vault runtime state. Read it only for Obsidian setup.

Work tracking (adopted from the launcher's ADR 0025):

- `Harness_Brain/TODO.md` is the master pointer list and holds no items, counts or
  statuses. Work is filed by the SURFACE it serves, never the layer it lives in and never
  the lane that found it.
- **Every queue row is in the launcher's grammar**, because the launcher's Mission Control
  Queues tab reads these notes from the checkout: `- **`<ID>` — <title>** · … · <status>`,
  one line, a unique ID, EXACTLY ONE of `READY <date>` / `BLOCKED <date>: <reason> — …` /
  `DEFERRED <date>: …` / `NEEDS PLAN <date>: …` / `LIVE CHECK <date>: <what to drive and what to read>` (everything on the row is built; startable like READY and NEEDS PLAN; left only for a live read its builder could not do, the reason in a ` · handoff <date>: …` segment, which the grammar requires) / `DECISION <date>: <the question>` (waits on the owner's answer; not startable); a `backend` / `hermes` / `launcher` / `another lane`
  block opens its detail with the blocking row's `ID` (no limbo); an open owner question is
  `BLOCKED <date>: owner decision — … · Recommend: …`, an answer a `RULED <date>:` record;
  `VERDICT` is retired. `owner sitting` is for the owner looking at something, not for a host: a row whose only obstacle is the OS it must run on keeps its real status (normally READY) and carries ` · REQUIRES <host>[, <host>…]` (host `windows` | `macos` | `linux`) — a record like RULED, never a status — and a lane claims it only when `hostname`'s OS is in that list (launcher ADR 0025's 2026-10-26b amendment). The grammar's one home is `Harness_Brain/30 — Decisions/0011`
  § Row grammar; `tests/tooling/test_work_queue_row_grammar.py` enforces it.
- **Claim a row before you start it:** fetch, append
  `**TAKEN <date> <lane> on <machine> as <git account> in <worktree>**` to the row's line as
  its own ` · ` segment after the status (`<machine>` = `hostname`, `<git account>` =
  `git config user.name`, `<worktree>` = the worktree's folder name, never a full path — the
  owner runs lanes on several machines; launcher ADR 0025's 2026-10-26 amendment), commit that
  alone, push, then cut the worktree. The Work engine's `persona:<instance_id>` claim is
  unchanged. A row already marked `TAKEN` is someone else's. The claim is discharged by closing the row
  (`scripts/work_row.py close <ID> --done <sha>`, which archives it — ADR 0011), never by deleting it.
- **Any lane works any READY row, whoever filed it (owner ruling 2026-11-01: "doesn't matter who filed them do them all if they are ready, remove any contradictory rulings").** Filing a row gives no ownership: any lane may claim a READY row and close it DONE when delivered whole, narrow it to what is left, or close it REFUTED with the closing evidence, with no ask to its filer. A row's `RULED` segments are records and stay on it until it closes. The only hold is a claim — a `TAKEN` mark, or a claim commit naming the row that was not released — and a claimed row is its claimant's. The queue row guard no longer checks who filed a deleted row (its filer arm was retired, `FH-QUEUE-GUARD-FILER-ARM-RETIRE`); an `Authorized-by:` line is still what passes a dropped `RULED` segment or a rolled-back status date (`EterniaLauncher/Launcher_Brain/30 — Decisions/0038 — A teammate's row is deleted only on that teammate's explicit authorization.md`, 2026-11-01 amendment).
- **A row's title is plain English: what doing it gets the user (owner 2026-11-09).** The bold lead after the ID is one sentence a non-engineer can follow; IDs, paths, symbols and lane words go in the segments after it.
- **A row says what was SEEN and marks what is guessed, and a lane tests a row's premise before it builds (owner 2026-11-12).** How a row is filed (symptom title, evidence labels, siblings, the class row at the third of a kind, ` · done when: …`) and how one is started (when to reproduce, not reproduced is not refuted, rewriting a wrong row) is stated once — read it before filing or starting a row: `EterniaLauncher/docs/agent_context/WORK_TRACKING.md`, "A row says what was SEEN…". Here the labels are ordinary segments `scripts/work_row.py` and the queue grammar read and do not gate.
- **Every row belongs to a task; look for an existing task before filing a new one (owner 2026-11-09).** A task is one row `- **`TASK-<SLUG>` — <what the user gets>** · task: <slug> · … · <status>` under a queue's `## Tasks — …` heading; a subtask carries ` · group: <slug>` (or `<slug>.<feature>` when it also builds a plan's feature). Find one with `git grep -h "task: "` over the three brains' queues — a task may span all three; file a new task only when none fits. Full rule: `EterniaLauncher/docs/agent_context/WORK_TRACKING.md`, plan `EterniaLauncher/docs/mission_control/subsystems/QUEUE_TASKS_AND_SUBTASKS_2026-11-09.md`. **Only the feature itself holds a task open** (owner 2026-11-09): a live QA check runs on Linux or Windows (`REQUIRES windows, linux`; `windows` alone only for Windows-only behaviour), and a performance check never blocks a feature — the lane checks speed is reasonable and moves on, and measured performance work goes in the surface's speed task, batched by feature later on Windows (owner 2026-11-09).
- **Doing a task means finishing what it specified, as far as it can go (owner 2026-11-09, amended 2026-11-12).** The task's main lane claims the `TASK-…` row; it and any row lanes beside it work every READY subtask, keep going as closes wake the next ones, stop only when none is READY (a subtask waiting only on a READY row of another task is not a stop: claim and do that row too), then update the task line (count, and READY / BLOCKED on its first waiting subtask / closed) and report what each remaining subtask waits on. A task row is READY only when a subtask can start. Full rule: `EterniaLauncher/docs/agent_context/WORK_TRACKING.md`.
- **A task closes when what it specified works; everything else found on the way is its follow-up task (owner 2026-11-12).** A defect in the task's own work stays in the task. Anything else is filed as a row the moment it arrives under the domain queue's ONE standing follow-ups task, `TASK-<DOMAIN>-FOLLOWUPS` (here `TASK-RUNTIME-FOLLOWUPS`; opened then if need be; or a standing task that fits), with a `from:` segment naming the task it came from (owner 2026-11-15: "yea do the cleanup"; a new task needs at least two subtasks, else the row goes under an existing task — a lone deferred row under the queue's `TASK-<DOMAIN>-PARKED`) — nothing is collected on the task row — and those rows are read once together before the task's last close. The tests for which is which, and the rest: `EterniaLauncher/docs/agent_context/WORK_TRACKING.md`, "A task closes when…". Here `scripts/work_row.py close` of a task's last subtask archives the task row in that commit, so the read comes first.
- **Rows filed during a wave are reviewed during it (owner 2026-11-13/14); a running task's own new rows wait for one churn review once its original rows are done (owner 2026-12-10).** No row skips review except a defect in a lane's own just-built work, fixed at once; a hermes lane takes a row filed this wave only once it carries ` · reviewed <date> <wave>.<n>`. Rules: `EterniaLauncher/docs/agent_context/ORCHESTRATION.md`, "Review batches"; `EterniaLauncher/docs/development/CAPABILITY_EXTRACTION_AND_PAGE_PULL_RUNBOOK.md`, "Rows found during a task wait at the bottom for one churn review".
- **The lane that builds or fixes a thing reads it live itself before it reports (owner 2026-11-12: "the same agent can open the qa to check too").** A hermes change that shows in Eternia is not done on its tests alone — pin the test through the entry point the app uses, then read the change in a QA copy of Eternia served from the lane's OWN worktree (`launch_or_attach`'s `hermes_checkout`, through `launcher_qa`; how, and the launch-safety rules: `EterniaLauncher/docs/agent_context/STAGEC_QA.md`). The primary checkout is never moved for it. A `LIVE CHECK` row or a separate live lane is only for what the builder could not read, with the reason on the row; a speed measurement stays the perf lane's. Full rule, in one place: `EterniaLauncher/docs/agent_context/WORK_TRACKING.md`, "The lane that builds or fixes a thing…".
- **A wave of tasks runs one main lane per task and one repository per lane, and a handoff travels on the row (owner 2026-11-09).** A lane works its task's subtasks in its own repository; a task whose READY rows touch different files runs a row lane for each file-disjoint set beside its main lane, which alone holds the TAKEN mark and rewrites the task line (row lanes check `origin/main` before each row and rebase before each landing); performance rows never ride in a feature lane — a wave runs them as a separate perf lane per domain (the surface's speed task, quiet box) — and a row the plan would drop as Windows-only is first re-read for a Linux-capable QA check (`REQUIRES windows, linux`) (owner 2026-11-10); the task's rows in another repository go to a separate agent there, started when they are READY (the orchestrator relays cross-brain wakes). Whoever leaves, releases, files or wakes a row for another agent writes ` · handoff <date>: <found, how far, likely fix>` on that row in the same commit — a record, never a status (`scripts/work_row.py handoff <ID> --who <lane> --text "…"` adds it). Full statement: `EterniaLauncher/docs/agent_context/WORK_TRACKING.md`, "A wave of tasks…".
- **File a finding when it arrives, not at the end of the session.** A report, a review
  verdict, an audit result is EVIDENCE; the queue rows point at it. The one exception is a
  finding you are fixing in this change, where the commit is the record. For a lane working a
  task, a finding that is not a defect in the task's own work is filed under the task's
  follow-up task, not the task — still a row, still that minute, still pushed.

When starting non-trivial work:

1. Read `Harness_Brain/Brain Index.md` before planning, coding, reviewing or QA.
2. Follow its links to the program note, the canon domain doc, and the plan under
   `docs/agent-runtime-harness/planned/` before editing.
3. If the work crosses into the launcher or backend, read the cross-brain pointer and
   the sibling note it names.
4. When spawning a subagent, the brief names the ONE page it reads (a handoff under
   `Harness_Brain/50 — Agent Handoffs/`, or a program's EXEC_CARD). Do not assume the
   parent's context carries over, and do not paste it.
5. Durable knowledge you discover goes into the brain note or the canon doc that owns it,
   not into chat or session memory alone.

## Briefing a subagent (owner ruling 2026-09-21, adopted from the launcher)

A brief is a work order, not an essay. It carries: the setup commands; the one page to
read and the sheet or plan section; the steps, in order; the report fields with a length
cap. Nothing else — no history, no rationale, no warnings, no restated rules. A rule is
stated once as a fact ("one MOVE commit, one CHANGE commit"). A judgment call gets a
one-line decision rule ("if the tree differs from the sheet, follow the tree and say so in
the commit"). Forty lines at most; twenty-five for a mechanical lane. The report is capped
the same way (thirty lines). Queue rows are not capped and not held for the report (owner
2026-10-02, the ruling that retired this three-row cap in the launcher: "File as you go" in
`EterniaLauncher/docs/agent_context/WORK_TRACKING.md`). The owner reads these briefs; "a bunch of what feels heckin extra" is the
failure this rule retires. Rulings, history and the reasons behind a rule live in the plan
and the brain, where a lane that needs them can follow the pointer.

How a many-lane program is run — bulk mode, cluster lanes, one batched landing at a time
with concurrent gates, tool-call counts per lane, model tiering, and the measured journey
that bought each rule — is
`EterniaLauncher/docs/tooling/SUBAGENT_DEPLOYMENT_PLAYBOOK_2026-09-21.md`, restated for
this repo in `docs/agent-runtime-harness/archive/downstream-god-file-refactor.md` §6 and
`Harness_Brain/50 — Agent Handoffs/Dispatching a lane.md`. Read it before orchestrating
more than two subagents on one program.

The tiering: design on the strongest model, ONE such lane at a time; review, apply,
execution and landing on Opus; nothing on Sonnet. Every lane reports its tool-call count.

## Commands

```bash
hermes harness serve                                            # the runtime the launcher spawns
python scripts/refactor_census.py <files.txt> <out.json>        # code-line counter + dead/duplicate census
```

Upstream's area guides (`tests/AGENTS.md`, `agent/AGENTS.md`, …) are upstream's, not this fork's;
the fork's test guide is `tests/CLAUDE.md`, and `tests/AGENTS.md` is not read (owner 2026-10-16).

**Before you run any test, gate or suite — or brief a lane that will — read
`Harness_Brain/50 — Agent Handoffs/Running the tests.md`.** It owns the commands, the landing
gate, what a lane runs, how a red is proven pre-existing, and the heavy-command habits. The one
rule that cannot wait for the page: never run bare `pytest` over a directory (it detached 11
unpushed commits on 2026-08-01); the landing gate, `scripts/run_tests_bundled.sh tests`, runs once per
batch at its landing, never per lane.

## Git discipline

- There is no pre-push hook; nothing gates a push (the checks are tests someone runs —
  `Running the tests.md`).
- **Every push to `main` is a landing, whoever makes it** — a wave landing, a lane, or a direct
  push by any agent or person. Before pushing, the pusher runs `bash scripts/prepush.sh
  <tests that reference a shared symbol they changed>` (found with `grep -rl <name> tests/`): it
  prints its plan, then runs the queue gates, the cheap whole-tree text gates and every test file
  the branch touched, and exits non-zero on any red. Each step declares a budget and a deadline:
  past budget it heartbeats and raises a desktop notification, at the deadline (a hang guard) it is
  killed and named UNFINISHED and owed, not a red (owner 2026-10-30, `FH-PREPUSH-PROGRESS-BUDGET`;
  2026-11-15 call (iii), `FH-PREPUSH-STEPS-REPORT-WORK-NOT-TIME`); a step is red when its WORK (gate
  files run, checks made) is over its shrink-only work ceiling, never for its wall; one whole-run cap
  bounds the run (its killed and unstarted steps are owed too: exit 0 with an OWED line, which goes
  in the landing note) and every overrun is a line in `_lane_logs/prepush_overruns.jsonl`
  (owner 2026-11-08, `FH-PREPUSH-CAP-TIGHT`, `FH-PREPUSH-OVERRUN-LEDGER`; the numbers:
  `Running the tests.md` § prepush). Any red is fixed before the push (owner
  2026-10-29, adopting the launcher's 2026-10-27 rule). It is a command, not a hook.
- Where a prepush step's overrun goes is stated once, in Eternia `docs/agent_context/PRE_PUSH_LANES.md`'s
  first rule (owner 2026-11-22, `FH-A-PUSH-CHECK-THAT-RUNS-LONG-ON-A-BUSY-BOX-ASKS-FOR-NO-QUEUE-ROW`): a step
  that only runs long on a busy box asks for no queue row — its ledger line and the landing note hold it; the
  overrun line `scripts/prepush.sh` prints says which case it is.
- While the operator is testing a live serve, commit from a worktree and push `HEAD:main`,
  never in the primary checkout: a commit there moves the code tree the serve is built from
  and the Launcher restarts it (three queue-only commits did, 2026-10-05; vault-only paths stop
  counting once `Harness_Brain/` is in `NON_RUNTIME_PREFIXES`, landing h-turn1).
- Concurrent sessions share ONE git index: stage and commit in one breath, by pathspec.
- Push every branch that holds unmerged work to `origin` (`git push origin HEAD:<branch>`) as
  soon as its lane is marked done, so any machine can continue it (owner 2026-11-01: "branches with unmerged work should be pushed to remote after every lane is marked done so any machine can continue it").
  The worktree may stay; the branch must be on the remote. Never force-push to do it.
- Cut worktrees from a NEUTRAL cwd (the directory beside the clone, never inside the checkout):
  `git -C <clone> worktree add <beside the clone>/.worktrees/<lane> -b <branch> origin/main`. The
  clone's location differs per workstation; read it off `git worktree list`, never from this file.
  The parent is named `.worktrees` because pm reclaims a removed worktree's install state only under
  such a parent (`pm/install_states.py::_provably_deleted`); the old `worktrees/` parent leaked 335
  install states, 278 GB (owner ruling 2026-10-18).
  A `fetch` + `worktree add` run inside the primary checkout yanked `main` back to its
  pre-merge tip once (2026-08-31) and both usual tells lied.
- Never `git stash`. The stash stack and the rerere cache are shared by every worktree of
  the clone: on 2026-09-29 one lane's `stash pop` applied another lane's entry and its own
  was lost. Park work as a WIP commit on your branch, or `git diff > file` / `git apply`;
  check any conflict rerere resolves for you by hand.
- Never `git checkout`/`switch` in the primary; never amend; never force-push; a lane never
  pushes `main`. Push after every commit. Never remove a worktree a lane could resume in.
- Never develop for legacy stuff (owner 2026-11-23): a retired way of doing something just stops working and the user redoes it; no store migrations, compatibility paths or legacy wording — decode an old value as none (fail closed). Reviews count planned legacy handling as churn.
- MOVE and CHANGE never share a commit. One MOVE and one CHANGE per lane. Commit messages
  end with `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.
- Upstream files (present in `upstream/main`) are edited additively or not at all; refactor
  lanes never touch one. Upstream is integrated by a weekly history-preserving merge in a
  worktree, never a rebase, never per-file copies (`Harness_Brain/30 — Decisions/0006`).
- The history was reconstructed on 2026-09-15 (`ed9ac406be`); a SHA from before it is not
  in `main` and is not a `git show` target.

## Weakness escalation, per domain (owner ruling 2026-09-24, mirrored from the launcher's CLAUDE.md)

Whenever work in an area — a fix, a feature, a review, a lane report — reveals architecture that
is weak by the fork's bar (`docs/agent-runtime-harness/archive/god-file-program-2026-09-24.md`
§2: routing as tables, one write path per state, typed reasons, one owner per helper, a module
map, the legibility floor), do NOT just patch the symptom and move on: **fix the immediate defect
narrowly, then RECORD the structural weakness as a row in the domain queue, in the same commit
as the work that revealed it** (for a lane working a task it is filed under the task's follow-up
task or a standing task that fits, like every other follow-up; it differs only in landing in the
commit that revealed it). A finding that lives only in a report, a chat message or a
session's head is one context window from being lost; the report is EVIDENCE, never a backlog.

- **Signals:** a ladder of `if x == "…"` on an op, kind, mode or step; a `str` reason where an
  Enum should be; the same state written from two sites; a helper with the same name in two
  modules; a closure reading more than three enclosing locals; a function over 150 lines; a fork
  module importing a `_private` upstream name; a gate that only proves a spelling.
- **The row is one line and a pointer** (`**what** · domain · evidence · lane`); the measurement
  and the argument live in the note the row points at. Where a row and its evidence disagree,
  the evidence wins.
- **Recurrence is itself the finding.** The third instance of one class files the CLASS, with the
  structural answer, not a third row that reads like the first two.
- **A gate proves a POSITIVE guarantee at runtime or through the AST/import graph** (build the
  thing and read it; walk resolved imports); **a source walk proves only a NEGATIVE** ("this is
  never written"), where over-approximation is the safe direction. A gate lands with its killing
  mutation NAMED and its red RECORDED in the commit body — an unrecorded red is a belief.
- **If you cannot write the queue** (you stand in another repo, or a worktree that should not
  fight a shared checkout for a docs file), put the row you would have written in your report
  VERBATIM and name the queue; the parent files it.

**The domains are the fork's queues** (`Harness_Brain/TODO.md` is the pointer list; it holds no rows):

| the weakness is in | queue | section |
|---|---|---|
| fork-owned runtime code (`agent_runtime/`, `hermes_cli/harness*`, `plugins/eternia-harness/`) | `Harness_Brain/20 — Active Initiatives/runtime-queue.md` | § Fork-owned |
| a fork edit inside an upstream file, or a reach into upstream internals that wants a door | `runtime-queue.md` | § Seams (additive only; a widening is a held PR row in `docs/agent-runtime-harness/planned/upstream-footprint-ledger.md`) |
| upstream code the fork does not touch | `runtime-queue.md` | § Upstream-owned (a marker, a caller-side memo, or an upstream issue — never an edit) |
| the repository as a fork: sync, CI, the suite and its gates, the mutation gate, docs gates, the refactor's lanes, this vault | `Harness_Brain/20 — Active Initiatives/fork-hygiene-queue.md` | the dated "Filed on arrival" heading for your lane |
| a symbol nothing calls, a test-only production function, a kept-with-reason verdict | `Harness_Brain/20 — Active Initiatives/dead-code-burn-down-queue.md` | the current instalment; deletions land under its "Working a slice" |

The launcher half of a Mission Control finding goes to the launcher's `mission-control-queue.md`;
a finding that needs both sides is filed on the side that must move first and names the other.

## Repo facts a session must not re-learn

- `HERMES_HOME` is resolved at CALL time, never at module scope. Launcher passes its
  selected profile explicitly; read the serve receipt rather than assuming a home.
- Operator chat, independent native conversations and discussions share the runtime,
  not a session. Profile declaration is the sole MCP admission authority. Every
  write verb is an RPC method; argv is a fallback marked for delete.
- Observability lands as log receipts, never as new keys on the parity envelope.
- The 800-code-line ceiling is flat; cite code by symbol and file, never line number.
- Run the thing before fixing it: a filed row is often right that something is wrong and
  wrong about why.
