# Work tracking in the fork

Eternia's `EterniaLauncher/docs/agent_context/WORK_TRACKING.md` holds here as written, read by heading:
claiming, any lane working any READY row (owner 2026-11-01), plain-English titles (2026-11-09), every row
in a task (2026-11-09), filing what was seen and marking what is guessed (2026-11-12), finishing and
closing a task and its follow-ups task (2026-11-12, 2026-11-15), the builder's own live check
(2026-11-12), and rows found mid-task waiting for one churn review (2026-12-10). Review batches and
one lane per task: `EterniaLauncher/docs/agent_context/ORCHESTRATION.md`. This file holds only what
differs here.

- **The tool is `scripts/work_row.py`** (`append`, `claim`, `close --done <sha>`, `handoff`, `release`,
  `set-status`); it commits and pushes each op, and refuses a push that would carry unlanded commits
  (`--no-push`, then push the row with the landing). Never edit a claim or a close by hand.
- **A new row says which modules it touches** (owner 2026-12-25: "add a rule that lanes have to calculate what
  modules a row it creates will touch"): `python scripts/row_modules.py <file> ...`, with every file the work would
  change, prints the owning module, the modules that read it and their open rows. The row carries
  `feature: <module>` (the one that owns the fact) and `touches: <module>, <module>`, named as in
  `docs/agent-runtime-harness/reference/fork-features.yaml` (`none (<why>)` for tools and docs); `append` refuses
  one without. An open row of that module that fits is widened first; a new one beside it says why in
  ` · beside: <ID> (<why>)`.
- **The row grammar** is `Harness_Brain/30 — Decisions/0011` § Row grammar, enforced by
  `tests/tooling/test_work_queue_row_grammar.py`. A closed row is archived, never deleted.
- **The queues** are under `Harness_Brain/20 — Active Initiatives/`; `Harness_Brain/TODO.md` points at
  them and holds no rows. Which queue takes what: `docs/agent_context/WEAKNESS_ESCALATION.md`,
  "The domains". The domain follow-ups task here is `TASK-RUNTIME-FOLLOWUPS`.
- **A hermes lane takes a row filed this wave only once it carries ` · reviewed <date> <wave>.<n>`**
  (owner 2026-11-13/14); a defect in a lane's own just-built work is fixed at once, unreviewed.
- **The live read:** a hermes change that shows in Eternia is read in a QA copy of Eternia served from
  the lane's own worktree (`launch_or_attach`'s `hermes_checkout`, through `launcher_qa`;
  `EterniaLauncher/docs/agent_context/STAGEC_QA.md`). The primary checkout is never moved for it.
