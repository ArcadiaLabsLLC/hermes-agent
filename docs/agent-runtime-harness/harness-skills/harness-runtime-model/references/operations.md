# Operating the Mission Control Harness

The model this stands on, the non-negotiables, the base View/Operate tables and the removed-verb
list are in this package's `SKILL.md`. This page carries the rows and recipes it leaves out.
Siblings: `persona-chat.md` (a person's chat, agent requests), `proof.md` (Backend/Launcher proof,
Stage C), `debugging.md` (screen against harness).

Every one-off request — verification, MCP use, investigation, agent coordination — is chat
work: select a persona instance, open or continue a chat root, message it. Do not
manufacture a heavier route; there isn't one.

**The roster is data — read it, never quote a count**: `harness_query` `question=roster`.

## Stores and homes

- **The store** (runtime root) holds persona instances and their default-chat pointers, offices, flow
  graphs and the event log. Every agent profile shares it.
- **The home** is one profile's folder. Its `config.yaml` holds the `mcp_servers:` declarations and
  the model/provider bindings.

So roster, office, workspace and graph answers do not depend on the home; admission, model and
profile answers do. A turn runs on its chat's session owner under its agent's own profile. Eternia's
serve itself runs under `profiles/base` unless another profile is selected in Eternia.

**In a turn, set neither.** Your terminal already carries your own profile's home, the runtime root,
and the `hermes` of the code that serves you. Pointing `HERMES_HOME` elsewhere changes which
`config.yaml` answers, or the whole store.

**From a person's own shell** `hermes` reads the install's base root, or the signed-in account's
namespace when Eternia's "Allow agent use outside the launcher" is on. Each account and the QA copy
have a store of their own, so the same command can show another roster there. Read
`observer.store_root` first; naming another namespace is refused (`namespace_refused`).

## Reading the runtime

| See | Command |
|---|---|
| what tools YOU have this turn | `SKILL.md`, "In-turn tools" (descriptions: `references/tool-inventory.md`). `persona tool-diff` is the operator's view of the same set |
| one instance | `harness_query` `question=instance`: its `steered_by`, `mcp`, and `next_models` — `default_chat` is what its current chat runs next, `new_dispatch` what a fresh request of yours runs on |
| an instance's chats | `question=sessions`: `runtime_state` is `busy` (a turn runs), `cold`, or `unknown` (the session owner did not answer). A chat of another account is left out |
| is there a live QA session | `question=live_qa`: `live` = a turn runs in it now, `resumable` = open and not running; quote the `session_id` you mean to use |
| who answered a CLI query | `answered_by`: `serve`, or `direct_read` with the reason |
| an instance's tools with the MCP lane | `hermes harness persona-instance detail <instance_id> --json` · `hermes harness persona tool-diff <persona_id> --explain-mcp --json` (the persona id is positional and required) |
| realms / workspaces | `hermes harness realm list --json` · `hermes harness workspace list --json` — both answer under `.items`. A workspace's `live_scoped_agent_ids` are the instances placed in it, `roster_agent_ids` the agents defined for it |
| who stands where in an office | `hermes harness office show --workspace <ws_id> --full --json` |

## Repo slots live on the workspace

A workspace's repo slots (backend / hermes / launcher checkouts, their environment and setup
recipe) are declared on the workspace's own slot document. Start from
`harness workspace slots show <workspace_id> --json`: `document` is the declaration, `here` this
machine's fill. Then:

| Do | Command |
|---|---|
| declare (REPLACE) its slot set | `harness workspace slots declare <workspace_id> --slots-file <slots.json> --json` — a JSON list of `{name, repo: {clone_url}, toolchain, context}`; a name left out is tombstoned |
| bind a slot to a checkout on this machine | `harness workspace slots bind <workspace_id> <slot> <abs path> --json` |
| clone a slot here, then bind it (waits) | `harness workspace slots clone <workspace_id> <slot> <dest path> --json` |
| this machine's environment fill | `harness workspace slots env-set <workspace_id> <slot> --env K=V --tool-path T=P --dotenv .env --json` |

Declaring in a workspace held by a server-bound realm answers `realm_publish_denied` from argv (the
credential is the launcher's); say so to the operator rather than retrying.

## Operating the live chat lane

**New task ⇒ NEW session (operator ruling).** Do not default to the instance's
`default_chat_session_id` for a fresh unit of work: a long-lived root loads every later turn with
stale context and buries each task's receipts. `agent_chat_send` without a `session_id` opens a
fresh one; `title` names it after the task. Its answer names the `session_id` (a paired machine's
arrives with the reply): pass it back only for follow-ups on the SAME task, corrections, or an answer
to the agent's question.

**QA tasks go further: a fresh INSTANCE per task (operator ruling).** Reusing the Launcher WINDOW is
not reusing a QA session: a fresh QA instance needs no second Launcher process, and "I'll reuse the
QA session" is only true of a root `live_qa` named for THIS task. A new session on a shared QA
instance still collides with concurrent QA work.

1. **Get the ids** from `realm list` / `workspace list` (`.items[].id`), and the QA agent's persona
   id from `hermes harness agent list --json`.
2. **Create and place** in one call:

   ```bash
   hermes harness persona instance create --persona qa --add-instance \
     --workspace-id <ws_id> --realm-id <realm_id> \
     --display-name "QA - <task>" --title "<task>" --json
   ```

   The answer's `persona_instance_id` is the one to message; it already stands in the office.
   `--title` is required. `--placement-id <name>_agent_<8-hex>` chooses the id yourself
   (`personainst_<placement_id>`); without it one is minted.
3. **Message it** in your turn:
   `agent_chat_send(target="@<persona_instance_id>", message="<the QA request>", title="<task>")`.
4. **Delete it on task close**:
   `hermes harness persona instance delete <persona_instance_id> --reason "<task> complete" --json`.
   Never skip this for throwaway QA instances — an accumulating roster is its own collision surface.

`agent_add_instance` is no substitute here: it hands back an idle instance first.

Refusals of the create: `review_required` with `warning: shipped_update_reset` — a name of your own
on a bundled agent; leave `--display-name` out. `role_insufficient` — this account may only read the
realm; tell the operator. `scope_denied` (create and delete) — from an agent's terminal both run
through the live serve as whoever started your turn, and no serve, or a caller without the right, is
refused; report it.

**What a delete does:**

- `delete` is an alias of `retire`; the wire, the events and the answer (`persona_instance_retired`)
  keep `retire`. **Say "delete" to an operator.** The row moves to `persona_instances_archive/` under
  the runtime root and the chat history stays.
- `instance_active` — a turn runs in it: stop the turn or wait for its end first.
- **Asking again SWEEPS.** Deleting an already-deleted id answers `already_retired: true`, archives
  office actors still bound to it, and lists what it could not archive in `office_archive_failures`.
  If a desk is still on the canvas after a delete, asking again is the correct move.
- **A deleted actor key refuses a re-add** with `actor_archived` (JSON-RPC 4090). It is terminal: the
  client drops its row, and placing the agent again is a NEW create with a new id. The deliberate
  re-add doors are `hermes harness office actor-restore` and `office actor-upsert --resurrect`; the RPC
  has none, because a wire parameter is not consent.

**The office by hand**: `office actor-upsert --workspace <ws_id> --actor-json <path-or-inline>` moves a
prop; also `actor-remove`, `actor-restore`, `set-folders`, `resolve-conflict`. `--expect-revision` is
per ACTOR, not per surface: omit it for a new one (`stale_revision: expected 10, have None`). An added
actor does not bump the surface's `revision`.

## CLI verbs with no tool

| Do | CLI |
|---|---|
| re-route a steering edge in the agent graph | `hermes harness persona instance steer <instance_id>` with ONE of `--add-parent <id>`, `--remove-parent <id>`, `--set-parents <id> …`, `--detach` |
| replace a whole agent-graph document | `hermes harness flow set --graph-file <graph.json>` or `--graph '<json>'` (reconciles `steered_by` for the instances it references; never creates instances) |
| return a child's bounded summary to a parent chat | `hermes harness persona instance return-summary` — see "Delegation" |

Steering re-wires the picture, never the work.

## Diagnosing a stalled or failed chat turn

Work the receipts, in this order. Do not code-spelunk first.

1. **Read what came back.** A finished request arrives as its own message: `Status`
   (`completed`, `cancelled`, `error` or `unknown`), the reply or an error text, `Their thread` (read it
   with `agent_chat_open` and that `session_id`), a question with the id to answer it by, and
   background work still running. `agent_chat_dispatches` lists only what still waits or runs. A prose
   claim with no tool row behind it is fabrication, not a slow turn.
2. **It may have run** (`Status: unknown`; from a paired machine `chat_turn_may_have_run`) — the
   process ended before the reply, and nothing sends it again. Read the thread for what its last tool
   left behind, then ask again as a new message.
3. **It failed** — the text says why and, where known, whether asking again can help. A provider's
   refusal (a used-up limit, a rejected credential, a model the account cannot reach) fails the same
   way until the limit resets or the credential is fixed. A timeout or a dropped stream may work again.
4. **The chat is not found, or is no thread of yours with that agent** (`foreign_session`) — do not
   retry that `session_id`; send without one, and a new chat opens.
5. **The time budget ran out** — a request has 30 minutes from the start of its turn unless you pass
   `max_seconds`. Raise it deliberately or split the ask. "Reached its limit of steps" is another
   limit: the reply is partial.
6. **Wrong store, or the right store and the wrong profile — two different faults.** An EMPTY or
   unfamiliar roster is a STORE fault: check `observer.store_root`. A roster that looks right while the
   turn behaves wrong — no MCP, unexpected model — is a PROFILE fault: check `observer.hermes_home`.
7. **A send refused at once** names its reason (`error_kind`): `persona-chat.md`, "Refusals".
8. **Duplicate or vanished agent rows** — never add a dedup heuristic. Compare the roster with what the
   screen shows and name both.

Treat a stall as a Harness gap and name it: which command, which typed error, which
receipt was missing. "It hung" is not a report.

## MCP admission: read the receipt, never the agent's prose

Three levels, never conflated: **configured** (declared in the profile's `mcp_servers:`),
**admitted** (`harness_query` `question=instance` → `mcp.admitted`, resolved now under
`observer.hermes_home` — a current resolution, not history), **exercised** (the `mcp__*`
call's trace row). Zero calls does not disprove admission, and admission does not prove a call. A
claim of MCP access names the level and its id. An agent can say "admitted" while it holds no
`mcp__*` tool: believe the receipt. In your own turn, the `- MCP tools:` line of your context names
what you were admitted to and what you did not get.

The profile's declaration is the only authority over which servers an agent may have; a role never
is. `mcp.denied` and that line carry the codes:

| Code | Means |
|---|---|
| `mcp_admission_disabled` | `agent_runtime.mcp_admission.enabled` is off in the ROOT config (its default) |
| `mcp_server_not_configured` | declared, but the profile has no entry to start |
| `mcp_read_only_subset_unknown` | the chat is `read_only` and Hermes does not know which of the server's tools only read. For `launcher_qa` it does: state reads stay, launching, clicking and screenshots go |
| `mcp_admission_lane_busy` | another registration was in flight for the whole budget |
| `mcp_admission_timeout` | still connecting; it may be there for a LATER turn |
| `mcp_sdk_unavailable` | this runtime has no MCP client: the optional `mcp` pip extra is missing. `mcp.sdk` in the `instance` answer says the same before a turn. Cure: `pip install "hermes-agent[mcp]"` into the runtime's environment, then a runtime restart |
| `mcp_not_registered_on_lane` | the registrar returned but the server is not in the registry; also what an MCP client that fails to import can look like, so check `mcp.sdk` before you re-audit config |

**There is no fallback lane behind any of these**: a denial is terminal for the turn. Say what you
could not verify and finish.

## Preserving runtime evidence

- **What re-reads evidence:** the stored chat (`agent_chat_open`, `session_search`); the event log and
  its rotated slices under the runtime root (`events.jsonl`, `events_archive/`); and
  `persona_instances_archive/` for deleted instances.
- **"What does the turn actually see?"** is answered by the Context Inspector in Eternia, not by
  re-reading the transcript. Reach for it when a reply cites a field or skill the transcript cannot
  account for — before blaming the persona.
- Keep the raw artifacts: tool traces, screenshot paths, generated backend `qa_artifacts` logs. A
  summary that discards the receipt is worth less than the receipt.

## Final report shape

Keep the closeout blunt and evidence-based:

- the persona instance and chat root you used, and the `client_message_id` / `turn_id`;
- the admitted servers and the `mcp__*` trace rows, when MCP was involved;
- commands run and their actual results;
- artifact and screenshot paths — a screenshot reaches the operator as a `MEDIA:<absolute image path>`
  line on a line of its own, copied through VERBATIM (`SKILL.md`, "Non-negotiables");
- commits created, if any;
- what worked, what needed manual recovery, and remaining Harness gaps, named precisely.

Never say "works end to end" unless you ran it and read the output. If a step was blocked,
report the exact blocker and what you did verify — a partial result honestly bounded is
worth more than a confident summary that nobody can check.

## Delegation — send an agent request and get a summary back

Use this when a chat turn needs another agent, a deep investigation, or a
narrow side quest that should not bloat the parent context.

1. Send exactly one agent request at a time — `agent_chat_send` from inside a turn. The message is the
   whole handoff.
2. Give the target a narrow objective, an explicit stop condition, and the
   parent session id or return target.
3. Let the target work in its own context. Do not copy the parent transcript
   into the target unless a short excerpt is required.
4. Judge progress by what the target returns and the artifacts it names. Never read or paste its
   full transcript into the parent.
5. When the target is done, return only: one short summary paragraph; concrete artifact refs; any
   blocker or next action. Resume the parent from that.

Intervene only on a stall, an explicit block, or scope drift, by another message on the same chat
root so the target keeps its context and prompt cache. That message waits for a running turn to end;
to redirect it now, cancel the request first (`agent_chat_dispatches`, `cancel=<dispatch_id>`). When
the person stops YOUR turn, the requests it sent are stopped too.

When the result must appear in the parent chat:

```text
hermes harness persona instance return-summary <persona_instance_id> \
  --parent-session-id <session_id> \
  --summary "<bounded summary>" \
  --artifact-ref <artifact_ref> \
  --json
```

It posts one assistant message into the parent session, records `returned_to` on the child, and emits
`steer.returned`. The summary is cut at 1,200 characters and at most 8 refs are kept (`--artifact-ref`
repeats; `--proof-id` takes further refs) — send pointers, not payload.
