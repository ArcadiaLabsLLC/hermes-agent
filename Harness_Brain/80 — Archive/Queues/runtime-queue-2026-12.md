---
type: queue-archive
queue: runtime-queue.md
program: mission-control
month: 2026-12
---

Closed rows of `runtime-queue.md` for 2026-12; appended by the close commits, never edited.

- **`RT-FU-ETERNIA-READS-THE-RUNTIMES-DEFAULT-MODEL-WITH-ONE-CALL` — Eternia reads the runtime's default model with one call instead of the whole snapshot** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` · serves Eternia `CORE-FU-WHICH-MODEL-AND-EFFORT-A-CHAT-RUNS-IS-ONE-SERVICE-WITH-A-VERSION-PER-SCOPE` (its runtime-default version reads only the snapshot envelope today) · read in code 2026-12-03 (lane w1127m-hmdefault, coordinator brief): `runtime.default_model.set` exists (`agent_runtime/serve_rpc/default_model.py`) with no read twin; the only read is the snapshot frame's `runtime_default` block (`snapshot/sections.py::frame`) and `runtime_config.default_model` · architecture: fork-owned; a read RPC `runtime.default_model.get` in the same family module, tier read, answering the same block the frame carries from ONE builder both call, under the serve profile like `set` · done when: `runtime.default_model.get` is in the serve manifest and answers the frame's `runtime_default` block plus `contract`, `ok` and `profile` · size: S · filed 2026-12-03 by lane w1127m-hmdefault on the coordinator's brief · DONE 2026-12-03 c680af6cd0 · result: runtime.default_model.get (tier read, no params) answers {contract:1, ok, profile, model, provider, api_mode, model_source, provider_source}: the frame's runtime_default block from one shared builder; in the serve manifest. Logic-only, pinned by tests; no live read
