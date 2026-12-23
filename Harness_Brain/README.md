# Harness_Brain

The brain of the **Hermes Agent fork**: a thin layer that shows the way, keeps why a ruling was made, and tells an agent what
to know before it touches something. Start at [Brain Index](Brain%20Index.md).

It never says how the runtime works: that is `docs/agent-runtime-harness/`. The fork's contract is
`docs/downstream-development.md`, upstream's own guide `AGENTS.md`, the session rules `CLAUDE.md`.

## Folders

- `00 — Maps/`: whose file is it, where does it live, what must not be broken, what a word means.
- `10 — Programs/`: one short note per program with where its truth and state are read.
- `20 — Active Initiatives/`: the queues.
- `30 — Decisions/`: rulings and why. A ruling's words and date are not rewritten.
- `40 — Cross-Brain/`: the brains of Eternia, the backend and the parent.
- `50 — Agent Handoffs/`: one page per kind of task.
- `60 — Operations/`: commands and known traps.
- `80 — Archive/`: closed rows by month.

## Conventions

- Frontmatter has a `type:`. The Work board reads the `type: queue` notes
  (`agent_runtime/work/boards/work_store/board.py`).
- `[[Note]]` for a note of this brain, a relative link into this repository's `docs/`, and for another repository its path with the
  repository's name in backticks (`EterniaLauncher/...`), never a link. The repository is public: no names of people or machines,
  no paths of one computer.
- Cite code by symbol and file, never by line number. A statement about the code is looked up in the code before it is written.
- No history: what is, not what was. Aim at 80 lines; detail belongs in `docs/`.
