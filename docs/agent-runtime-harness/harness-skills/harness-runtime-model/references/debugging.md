# Debugging: what the screen shows and what the harness holds, payload gaps

## UI ⟷ harness divergence

Ask the harness for the one fact and compare it with the screen: `harness_query` `question=roster` (who
exists), `instance` (one agent and its MCP), `sessions` (its chats, busy or cold), `hermes harness office
show --workspace <id> --full --json` (who stands where). Every `query` answer names its `observer`:
another `store_root` than the app's is a store fault, not a missing row.

Divergence classes that have actually bitten:

- **Identity mismatch** — an id that reaches a store in another spelling orphans rows silently. The one
  derivation for a persona instance id is `canonical_persona_instance_id`
  (`agent_runtime/vocabulary/persona_identity.py`), for a chat row's persona
  `canonical_chat_persona_id` (`agent_runtime/chat_history/read_words.py`). Never write a second one.
- **Displayed chat switched with no operator action** — bug by contract: every change of the console's
  selection goes through the Launcher's `MissionSelectionStore.write` with a typed reason, logged as
  `[MissionSelection] <reason>` in debug builds. A silent switch means a write path bypassed the
  chokepoint; fix the chokepoint, don't patch the symptom.
- **Duplicate agent cards / rows (or a card that vanished)** — NEVER add a dedup heuristic. The
  Launcher's roster is Hermes's rows plus its own creates still waiting for them, joined in ONE place,
  `MissionAgentRosterPolicy`; each waiting row it drops is logged with its reason and the kept id
  (`[MissionRoster]`, debug builds).
- **Agent graph looks wrong** — the graph is a stored document, not inferred state. Read
  `hermes harness flow list --json` / `flow show <graph_id> --json` and the instances'
  `steered_by` fields. `flow set` reconciles steering for the instances a document
  references and never creates instances; if a node is missing, the instance is missing.
- **An agent that keeps coming back after a delete is a client bug, not a store bug.** The serve refuses
  the re-add with `actor_archived`, and the client must drop its row; a client that retries re-pushes
  forever. Conversely a desk still on the canvas after a delete is cured by repeating the delete. Both:
  `operations.md`, "What a delete does".

## Mission Control/UI debugging checklist

Start from the questions above, then verify the bridge and UI with both code and
runtime proof:

- The UI action maps to a method or command that still exists. Check
  (`hermes harness <verb> --help`) before believing a "backend bug".
- UI feedback is truthful for success, failure, and Harness-side refusal: a typed refusal surfaces as
  itself, not as a generic error.
- State refreshes after mutations.
- Deleted instances and archived chats stay readable: archive-never-delete is the contract.
- Chat transcript and trace render for every chat-mode instance in the roster, whatever
  its role. Roles are data; a role name is never a rendering condition.
- Thinking summaries shown in UI must be redaction-safe summaries, not hidden provider
  chain-of-thought.
- Operator chat renders the conversational reply (not raw decision JSON); the operator's
  own message survives a refresh.

## Payload and field gaps

Treat repeated malformed payloads, dropped fields, or missing cross-turn visibility as
Harness protocol bugs, not just agent mistakes. An agent must cite the concrete receipt (tool trace
row, artifact path, `client_message_id`/`turn_id`) rather than describing it.

When a reply claims something the transcript cannot show, or a persona invented a field:
read what the turn was given (Context Inspector) before blaming the persona; check whether
the field exists in what Hermes sends and in what Eternia draws;
prefer a first-class field or a visibility rule over a
prompt-only wording change; preserve raw + normalized evidence; and update the
affected shared skills (`harness-runtime-model`, `harness-dev-delivery`,
`harness-qa-verdict`) in the same change that alters the contract.
A skill describing a retired contract makes agents behave wrong even when the code is right.
