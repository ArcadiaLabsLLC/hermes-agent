# Briefing a subagent and running lanes

Eternia's `EterniaLauncher/docs/agent_context/BRIEFING_SUBAGENTS.md` (the brief template, Opus at effort
medium on every lane, owner 2026-12-05) and `EterniaLauncher/docs/agent_context/ORCHESTRATION.md` (one
lane per task with helper agents, owner 2026-12-09; heavy-lane caps; review batches) hold here as
written. What differs here:

- **The one page a lane reads** is a handoff under `Harness_Brain/50 — Agent Handoffs/` or the plan it
  builds under `docs/agent-runtime-harness/planned/`; the brief names it and never pastes it.
- **A lane that files a row works out its modules first**, with `scripts/row_modules.py`
  (`docs/agent_context/WORK_TRACKING.md`).
- **How a hermes lane is dispatched and landed:** `Harness_Brain/50 — Agent Handoffs/Dispatching a lane.md`.
