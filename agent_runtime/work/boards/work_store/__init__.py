"""Work on the workspace todo boards — the brain queue notes of every repo the workspace binds.

Plan ``docs/agent-runtime-harness/archive/work-on-markdown-2026-10-18.md`` (§2 model, §6.1 W1).
A row in the ADR 0011 grammar IS a task; nothing is copied into a second store.

- ``reasons``: every Work refusal (one ``Reason`` enum) and ``WorkRefused``.
- ``models``: the value types the lower layers share (``Verdict``, ``Brief``, ``Domain``, ``Claimant``).
- ``grammar/``: the Python twin of Eternia's ``WorkQueueRowParser``: row words, ``waits:`` entries, row defects,
  parsed notes, and the pure one-line row edit.
- ``tasks``: task rules and status transitions.
- ``waits``: reads a row's ``waits:`` field and lists the deferred or blocked rows whose field names a closed row.
- ``wake``: puts the rows of this brain blocked on a closed row back to ready, with an ``unblocked`` segment.
- ``close_step``: what one close does to a brain: the row archived, the rows waiting on it woken, and its task
  stepped.
- ``sibling_queues``: sibling checkout discovery, queue reads and commit checks.
- ``queue_notes``: the shared live and archive note layout on disk and in a Git tree.
- ``board``: a workspace's boards (one per live slot) and the rows read from them.
- ``commit_times``: remembers each note's last commit time per worktree and tip, advancing it from new commits.
- ``note_history``: works out the notes' last commit times cold from Git's path history, merges included.
- ``activity``: keeps a workspace's running and needs-you task counts and last activity in a sidecar the
  snapshot reads.
- ``default_brain``: the brain a workspace with no repo brain gets.
- ``brain_skeleton``: the local brain on disk (skeleton, commit identity pairs, binding).
- ``brain_naming``: the brain repository's name.
- ``brain_promotion``: promotion to a remote, when asked.
- ``git_host_account``: the GitHub door the default brain's promotion uses: the connected account and its repos.
- ``brain_remote``: what the remote looks like from here.
- ``brain_paths``: the brain-path list Eternia reads (one file naming every brain here), rewritten on every brain
  or workspace write.
- ``checkout_remote``: the brains' remote check (a fetch when the Work view reads, at most one a minute per
  checkout) and a checkout's pull and first push.
- ``worktrees``: hermes's own worktree of a board's checkout: found, cut sparse, fetched, reset to the tip and
  admitted one writer at a time.
- ``checked_out``: moves a local board's branch through the worktree that has it checked out, so the user's
  checkout never drifts.
- ``writer``: the one write path (§5) — a row op per commit in hermes's own worktree, pushed fast-forward.
- ``links``: the stored set of boards a workspace links, changed by compare-and-swap with a replay receipt in one
  transaction.
- ``source``: the SOURCE contract (dispatcher plan §2.1) — rows from the boards, the batching ``Domain``.
- ``executor``: the EXECUTOR contract (dispatcher plan §2.2) — who runs a claimed row.
- ``scheduler``: the SCHEDULER contract (dispatcher plan §2.3) and ``ManualScheduler``, the default.
- ``schedule_clock``: our own EVERY / CRON maths, the same on every platform (no upstream cron).
- ``schedule_store``: armed schedules on disk, ``store/schedules/<key>.json`` (B4).
- ``serve_scheduler``: ``ServeTickScheduler`` — the serve's scheduler and its ticker thread (B4).
- ``schedule_ops``: the ``arm | disarm | list | pause | resume`` verbs ``runtime.schedule.*`` and the tool
  share (B4).
- ``schedule_tool``: ``schedule_manage``, the opt-in ``schedule`` toolset's one tool (B4).
- ``persona_turn``: ``PersonaTurnExecutor`` — a claimed row as one queued chat turn of the claiming instance.
- ``until_done``: a claim's kept ``goal_mode``, and what "done" is judged against (the task's text and tests).
- ``goal_turns``: an until-done Work run arming its chat's standing goal and judging each finished turn as done,
  blocked or stopped.
- ``engine``: row turns — a claimed row's turn starts (``start_row_turn``, ``fire_row``) and the live runs read
  from the chat queues; no records, no tick, no write-back.
"""

__layer__ = "models"
__all__: list[str] = []
