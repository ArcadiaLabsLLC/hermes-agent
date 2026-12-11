# The brain network and brain-first work

`Harness_Brain/` is the fork's brain: navigation, decision rationale, handoff primers and gotchas. It
never duplicates the canon: runtime and fork truth belongs in `docs/`, and the brain cites it and keeps
the why. Start at `Harness_Brain/Brain Index.md`.

**The network**, named by repository because the folder layout differs per machine:

- Eternia: `EterniaLauncher/Launcher_Brain/` (the Mission Control surface and its queue).
- Backend: `eternia-backend/EterniaBackend_brain/` (lowercase `b`, the folder's real name).
- Parent: `ArcadiaLabs_Brain/`, present only on boxes that have the vault.

**Rules:**

- A queue row lives in the repository where its fix lives (`Harness_Brain/30 — Decisions/0012`). The
  queues and what goes in each: `docs/agent_context/WEAKNESS_ESCALATION.md`, "The domains". A
  cross-repo finding is filed on the side that must move first and names the other.
- Cite a file in another repo with its repo prefix in backticks, never as a link or a `../` path.
- `.obsidian/` is vault configuration; read it only for Obsidian setup.

**When starting non-trivial work:** read the Brain Index, follow its links to the program note, the
canon doc and the plan under `docs/agent-runtime-harness/planned/`, and for cross-repo work the sibling
brain's note it names. Durable knowledge goes into the note or canon doc that owns it, not only into chat.
