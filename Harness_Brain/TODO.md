---
type: moc
tags: [moc, todo]
---

# TODO: where the work is listed

**This page holds no work, only pointers to the queues that do**
([[0011 — One brain per repo, one Mission Control queue in the launcher]],
[[0012 — The hermes half of Mission Control is queued here, split by ownership]]).

- **Starting work:** open the queue, then claim the row before you touch anything:
  `python scripts/work_row.py claim <ID> --who <lane>`. A row marked `TAKEN` is not yours.
- **Found something:** file it as a row at once; a report is evidence, never a list of work.
- **Finished:** `python scripts/work_row.py close <ID> --who <lane> --done <sha>`; the row moves to `80 — Archive/Queues/`.

Work is filed by the repository its fix is in and the surface it serves, not by who found it:

- [[runtime-queue]]: the runtime (the serve, chats, agents, realms, the agent map, devices, the command line).
- [[fork-hygiene-queue]]: the repository as a fork (upstream merges, CI, the tests and their checks, docs, this vault).
- [[dead-code-burn-down-queue]]: symbols nothing calls, one row each.
- Eternia's half: `EterniaLauncher/Launcher_Brain/20 — Active Initiatives/mission-control-queue.md`, and for the tools that drive
  a QA copy `EterniaLauncher/Launcher_Brain/20 — Active Initiatives/qa-tooling-queue.md`. A finding that needs both sides is
  filed on the side that must move first and names the other.

The grammar of a row is in [[0011 — One brain per repo, one Mission Control queue in the launcher]], "Row grammar". A question for the
owner is a `DECISION` row. How work is claimed and closed: `docs/agent_context/WORK_TRACKING.md`.
