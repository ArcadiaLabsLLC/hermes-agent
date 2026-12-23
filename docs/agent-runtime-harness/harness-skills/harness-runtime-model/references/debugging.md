# Debugging: what the screen shows and what the harness holds, payload gaps

## UI ⟷ harness divergence

The aggregate `snapshot` and its `.parity` envelope are gone. Ask the harness for the one fact and
compare it with the screen: `hermes harness query roster --json` (who exists), `query instance <id>`
(one agent and its MCP), `query sessions <id>` (its chats, busy or cold), `office show --workspace <id>
--full --json` (who stands where). Every `query` answer names its `observer`: another `store_root`
than the app's is a root fault, not a missing row.

Divergence classes that have actually bitten (history + closeouts in
`Launcher_Brain/20 — Active Initiatives/mission-control-parity-audit.md`):

- **Identity mismatch** — canonicalize persona identity with `persona_chat_history.vocabulary.canonical_chat_persona_id`
  (preserves `profile:alice`), NEVER `safe_assignment_token` (mangles →
  `profile_alice`). Mismatched keys silently orphan trace/history rows.
- **Displayed chat switched with no operator action** — bug by contract: every implicit
  console-selection transition flows through pure `MissionAgentSelectionPolicy` with
  typed, debug-logged reasons (`[MissionSelection] <reason>`). A silent switch means a
  write path bypassed the chokepoint; fix the chokepoint, don't patch the symptom.
- **Duplicate agent cards / rows (or a card that vanished)** — retired class
  (2026-07-10, launcher `11a151a6f` + hermes `77410af53`). NEVER add a dedup
  heuristic. Read the
  launcher `[MissionRoster]` debug log — every removed roster row is a
  typed `MissionRosterDrop` with reason + kept id. Identity authorities:
  hermes `canonical_persona_instance_id()` (persona_assignments.py) and
  launcher `MissionAgentRosterPolicy` / `canonicalMissionInstanceId`
  (data/mission_agent_roster_policy.dart, mission_agent_identity.dart) —
  the ONLY places instance identity/dedup may be derived.
- **Agent graph looks wrong** — the graph is a stored document, not inferred state. Read
  `hermes harness flow list --json` / `flow show <graph_id> --json` and the instances'
  `steered_by` fields. `flow set` reconciles steering for the instances a document
  references and never creates instances; if a node is missing, the instance is missing.

## Mission Control/UI Debugging checklist

Start from the questions above, then verify the bridge and UI with both code and
runtime proof:

- The CLI bridge maps the requested UI action to the correct Harness CLI command — and to
  a verb that still exists. A UI control wired to a removed verb fails silently-ish; check
  the parser (`harness <verb> --help`) before believing a "backend bug".
- UI feedback is truthful for success, failure, and Harness-side refusal (typed refusals
  like `unknown_chat_session`, `relay_cycle`, `budget_exhausted` must surface as
  themselves, not as a generic error).
- State refreshes after mutations.
- Archived instances and chats remain visible in archive/history —
  archive-never-delete is the contract, and the operator-facing `persona instance delete`
  verb (alias of `retire`, 2026-08-27) does not change it.
- **An agent that keeps coming back after a delete is a client bug, not a store bug.**
  The serve refuses an `office actor-upsert` against a deleted key with JSON-RPC `4090`
  / `data.reason = "actor_archived"` (`agent_runtime/rpc_methods/office_actor_writes.py::_upsert_actor_archived`), which is
  terminal: the client must DROP its local row, and re-placing is a new create with a new
  id. A client that treats it as retryable re-pushes forever — the live incident was a
  launcher re-pushing archived actors nineteen seconds after boot. Conversely a desk still
  on the canvas after a delete is cured by **repeating the delete**: the replay sweeps live
  actors bound to a retired instance (`agent_runtime/agents/create/agent_retire.py`,
  `_sweep_live_placements`) and still answers `already_retired: true`.
- Chat transcript and trace render for every chat-mode instance in the roster, whatever
  its role. Roles are data; a role name is never a rendering condition.
- Thinking summaries shown in UI must be redaction-safe summaries, not hidden provider
  chain-of-thought.
- Operator chat renders the conversational reply (not raw decision JSON); the operator's
  own message survives a refresh.
- The Agent Console `Inspect ▾` menu is Context Inspector · Turn tool context ·
  Permissions · Skills Context. `Run detail` and `Assign Work` were removed with the
  mission lane — their absence is correct, not a regression.

## Payload and field gaps

Treat repeated malformed payloads, dropped fields, or missing cross-turn visibility as
Harness protocol bugs, not just agent mistakes. Chat turn payloads are first-class
communication: an agent must cite the concrete receipt (tool trace row, artifact path,
`client_message_id`/`turn_id`) rather than describing it.

When a reply claims something the transcript cannot show, or a persona invented a field:
inspect the preserved event and context records before blaming the persona; check whether
the field exists in the decision contract, the context projection, and the Mission Control
renderer; prefer a first-class field / visibility rule / repair-feedback fix over a
prompt-only wording change; preserve raw + normalized evidence; add tests
(unsupported-field normalization, stale ordering, cross-turn carry); and update the
affected shared skills (`harness-runtime-model`, `harness-dev-delivery`,
`harness-qa-verdict`) in the same change that alters the contract.
A skill describing a retired contract makes agents behave wrong even when the code is right.
