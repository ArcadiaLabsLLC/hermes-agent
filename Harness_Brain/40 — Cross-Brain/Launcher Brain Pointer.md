---
type: cross-brain
target: Launcher_Brain
tags: [cross-brain, sibling, launcher]
---

# Launcher Brain Pointer → Launcher_Brain

Eternia's brain, in its own repository: `EterniaLauncher/Launcher_Brain/Brain Index.md`. It owns the surface (the app, its
tests, driving a QA copy) and the Eternia half of the Mission Control queue; the hermes half is [[runtime-queue]].

## Read there

- Before work on the AI part: `EterniaLauncher/Launcher_Brain/10 — Programs/Mission Control.md`, then
  `EterniaLauncher/docs/mission_control/00-index.md`; for paired computers and phones
  `EterniaLauncher/docs/mission_control/10-multi-device-architecture.md`.
- How lanes are run, briefed and landed: `EterniaLauncher/docs/agent_context/ORCHESTRATION.md`,
  `EterniaLauncher/docs/agent_context/BRIEFING_SUBAGENTS.md`, `EterniaLauncher/docs/agent_context/LANDING.md`.
- How to drive Eternia for a look: `EterniaLauncher/docs/agent_context/STAGEC_QA.md`.
- Its heavy commands (Flutter tests, analyze, builds): `EterniaLauncher/docs/agent_context/HEAVY_COMMANDS.md`.

## Write here or there

| here | there |
|---|---|
| a row whose fix is in this repository | a row whose fix is in Eternia: `EterniaLauncher/Launcher_Brain/20 — Active Initiatives/mission-control-queue.md` |
| how this repository is worked: the fork boundary, upstream merges, its tests | the surface, the brain network and how work is tracked |

A finding that needs both is filed once, on the side that must move first, and names the other. A question for Eternia is a
`DECISION` row in the queue it blocks.
