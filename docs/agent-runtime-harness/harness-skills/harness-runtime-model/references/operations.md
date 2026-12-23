# Operating the Mission Control Harness

The operating loop for Tony's Hermes Agent Runtime Harness and Launcher Mission Control.
The goal is not "make a patch"; the goal is to make Mission Control behave like a competent
multi-agent runtime you can actually operate — where a turn you send lands, does real work
with real tools, and answers with evidence you can check.

The model this stands on — the removed-verb list, the two messaging paths, the
persona/instance/session vocabulary, the graph-is-a-picture and board-is-planning-state
rules, the non-negotiables, and the base View/Operate tables — is in this package's
`SKILL.md` (required preload). This file does not restate it; it carries the rows and
recipes that file leaves out. Siblings: `persona-chat.md` (operator channel, relay),
`proof.md` (proof commands and Stage C hazards), `debugging.md` (parity, UI divergence).

Every one-off request — verification, MCP use, investigation, agent coordination — is chat
work: select a persona instance, open or continue a chat root, message it. Do not
manufacture a heavier route; there isn't one.

Two standing facts:

- **The roster is data — read it, never quote a count.** 19 persona-instance rows live
  2026-08-24; it was 15 on 2026-07-30. The authority is `harness query roster --json`
  (in-turn: the `harness_query` tool), not this file.
- **Realms and workspaces survive** as the scoping/publishing substrate, and their list
  verbs answer under `.items` (see the table below).

In-flight architecture — check these brain notes before bridge/perf work
(`Launcher_Brain/20 — Active Initiatives/`):

- `mission-control-harness-serve.md` — the serve bridge (`harness serve --ndjson`),
  SHIPPED and live-verified 2026-07-08, plus the read-model cache slice and measured
  latency numbers. Read it before re-diagnosing chat/poll latency.
- `mission-control-parity-audit.md` — dated defect/closeout log; check it before
  re-diagnosing a known divergence.
- `mcp-lane-cold-root-cause-2026-08-26.md` — why the MCP lane read cold for weeks and what
  the real discriminator is. Read it before re-diagnosing an admission that looks dead.

## Roots

- Harness repo: `X:\Eternia\hermes-agent`
- Runtime root: `X:\Eternia\.hermes\agent-runtime` — the harness **store**: persona
  instances, offices, boards, flow graphs, event log. It is shared, and it is what
  `persona list` reads.
- Operator-CLI profile home: `HERMES_HOME=X:\Eternia\.hermes\profiles\alice`. Use it for
  CLI inspection only. It does NOT decide a chat's turn: the serve runs that under its own home.

**`base` vs `alice`: which home answers which question (measured 2026-08-28).**
The launcher-spawned serve child does **not** run under alice. Mission Control spawns
`hermes harness serve --ndjson` with `HERMES_HOME=<root>\profiles\<hermesProfile>`, and
that setting defaults to **`base`** (`hermes_process_identity.dart`, `hermesProfile = 'base'`
→ `'HERMES_HOME': '$root\profiles\$resolvedProfile'`). A persona's own `hermes_profile`
binding then redirects `HERMES_HOME` **in-process for the duration of its turn**, so one
serve process serves N personas under N homes; there is no single home that is "the
runtime's".

What the home does **not** change: the store. Every `harness query` answer names both in its
`observer` (`store_root`, `hermes_home`).

What the home **does** change: everything read out of that
profile's `config.yaml` — the `mcp_servers:` declarations, provider/model bindings, auth.
That is exactly the layer that governs whether a chat turn admits MCP and which model it
runs. So: **roster/office/board/graph questions are home-independent; admission, model,
and profile questions are not** — and inspecting those from a CLI under alice measures a
different profile than the launcher-spawned serve turn you are trying to explain. Say
which home produced any receipt you report.

- Backend repo: `X:\Unreal Engine\Engine\EterniaBackend\eternia-backend`
- Launcher repo: `X:\Unreal Engine\Engine\Launcher\EterniaLauncher`
- Launcher brain: `X:\Unreal Engine\Engine\Launcher\EterniaLauncher\Launcher_Brain`
- Shared brain: `X:\Unreal Engine\Engine\ArcadiaLabs_Brain`

## Start Checklist

Run these first when relevant:

```powershell
$env:HERMES_HOME = 'X:\Eternia\.hermes\profiles\alice'
git -C "X:\Eternia\hermes-agent" status --short
git -C "X:\Unreal Engine\Engine\Launcher\EterniaLauncher" status --short
python -m hermes_cli.main harness status --json
python -m hermes_cli.main harness query roster --json
```

`alice` here is the operator-CLI profile home, not the runtime's. The store these commands
read is shared, so the roster/office/board answers are the same either way; but the
launcher's serve child runs under `profiles\base` (or the persona's own bound profile), so
a profile-scoped answer — MCP declarations, model/provider bindings —
is NOT the answer that serve turn saw. Re-run under `profiles\base` when the question is
about a launcher-spawned turn. See "base vs alice" under Roots.

Use `workdir="X:\Eternia\hermes-agent"` for Harness CLI commands. The `hermes` entry point
(e.g. `hermes harness status --json`) is equivalent to `python -m hermes_cli.main`.
Always pass `--json`.

If Launcher/Stage C proof will be captured, check for stale processes first:

```powershell
Get-Process | Where-Object { $_.ProcessName -like '*eternia_launcher*' -or $_.ProcessName -like '*stagec_qa_mcp_server*' } | Select-Object Id,ProcessName,Path
```

Stop only stale proof processes that block rebuild/capture. Do not use stale-process cleanup
as an excuse for unrelated test failures.

## Inspecting the runtime

The base View table — status/health, persona tool-diff, flow, realm/workspace, skills, and the two Stage C probes — is in this
package's `SKILL.md`, including its ruling that `status.agents` / `agent list` show
configured agents and **never** which instances are placed on a level. These are the rows
that table does not carry, plus the payload-shape gotchas that have actually cost time:

| See | Command |
|---|---|
| what tools YOU have this turn | the `## In-turn tools` table in this package's `SKILL.md` (full table with descriptions: `references/tool-inventory.md`). `persona tool-diff` is the OPERATOR's view of the same set — you do not need a subprocess to learn your own hands |
| the live roster (durable persona instances) | `harness query roster --json` (in-turn: `harness_query`) — the loop below starts here every time |
| an instance's chat sessions and their `busy`/`cold` state | `harness query sessions <instance> --json` — answered by the running serve when one is up; `answered_by` and `observer` say who answered |
| is there a live QA session | `harness query live_qa --json` — `live` = resident in the serve now, `resumable` = exists but not resident; quote the `session_id` you mean to use |
| an instance's resolved/blocked tools, with the MCP lane | `harness persona-instance detail <instance_id> --json` · `harness persona tool-diff <persona_id> --explain-mcp --json` (the persona id is POSITIONAL and required; the text mode also prints which profile declared the toolsets) |
| realms / workspaces | `harness realm list --json` · `harness workspace list --json` — **both answer under `.items`**, not `.realms`/`.workspaces` (verified live 2026-08-24) |
| offices and the actors an operator actually sees | `harness office show --workspace <ws_id> --full --json` |

## Repo slots live on the workspace

A workspace's repo slots (backend / hermes / launcher checkouts, their environment and setup
recipe) are declared on the workspace's own slot document. Start from
`harness workspace slots show <workspace_id> --json`: the document and this machine's fill per slot.
Then:

| Do | Command |
|---|---|
| declare (REPLACE) its slot set | `harness workspace slots declare <workspace_id> --slots-file <slots.json> --json` — a JSON list of `{name, repo: {clone_url}, toolchain, context}`; a name left out is tombstoned |
| bind a slot to a checkout on this machine | `harness workspace slots bind <workspace_id> <slot> <abs path> --json` |
| clone a slot here, then bind it (waits) | `harness workspace slots clone <workspace_id> <slot> <dest path> --json` |
| this machine's environment fill | `harness workspace slots env-set <workspace_id> <slot> --env K=V --tool-path T=P --dotenv .env --json` |

A write into a workspace held by a server-bound realm answers `realm_publish_denied` from argv (the
credential is the launcher's); say so to the operator rather than retrying.

## Operating the live chat lane

1. **Find the target.** `harness query roster --json` → the chat-mode
   `personainst_<role>_agent_<hash>` rows. Cross-check against the Stage C
   `mission_control.agent` buttons if the ask is about what the operator can see.
2. **New task ⇒ NEW session (operator ruling, 2026-08-09).** Do not default to the
   instance's `default_chat_session_id` for a fresh unit of work — a long-lived root
   bloats every subsequent turn with stale context (a reused 08-04 root was hauling
   ~200k input tokens per turn by 08-09) and buries each task's receipts in an
   unrelated transcript. `agent_chat_send` without a
   `session_id` opens a fresh one; `title` names it after the task.

   The reply names its `session_id` — keep it, and pass it back only for follow-ups on the
   SAME task, corrections, or an answer to the agent's question.

   **QA tasks go further: fresh INSTANCE per task (operator ruling, 2026-08-09).**
   Reusing the Launcher WINDOW is not reusing a QA session: a fresh QA instance needs
   no second Launcher process, and "I'll reuse the QA session" is only true of a root
   `harness query live_qa` named for THIS task.
   A new session on a shared QA instance still collides with concurrent QA work
   (chat-root leases, operator UI threads on the same instance). Place a NEW QA
   agent on the level instead — verified live end to end 2026-08-09:

```powershell
# 1. Create + place (placement id mints the instance id: personainst_<placement_id>)
python -m hermes_cli.main harness persona instance create `
  --persona qa --add-instance --placement-id qa_agent_<8-hex> `
  --workspace-id <ws_id> --realm-id <realm_id> `
  --display-name "QA - <task>" --title "<task>" --json
# 2. In your turn: agent_chat_send(target="@personainst_<placement_id>", message="<the QA request>", title="<task>")
# 3. Delete on task close — archives the row, chat history preserved
python -m hermes_cli.main harness persona instance delete personainst_<placement_id> `
  --reason "<task> complete" --json
```

   The instance appears on the workspace roster within a frame and disappears on
   delete (archive lands under `agent-runtime/persona_instances_archive/`). Never
   skip step 3 for throwaway QA instances — an accumulating roster is its own
   collision surface.

   **The delete lane (2026-08-27) — three facts that change how you drive and read it:**

   - **`delete` is the operator's verb; `retire` is the same door.** `harness persona
     instance delete` is a full alias of `retire` (`hermes_cli/harness_parts/parser/` —
     `add_parser("retire", aliases=["delete"])`), same flags, same behaviour. The rename
     is deliberate and stops at the surface: the RPC method, the capability id
     `persona.instance.retire`, the event types, and every internal symbol keep `retire`,
     because renaming those would break launcher builds in the field to change a noun.
     **Say "delete" to an operator, expect `retire` on the wire.**
   - **The replay SWEEPS.** Deleting an already-deleted id is idempotent but **not inert**:
     the replay archives live actors still bound to the retired instance and reports
     per-actor failures, then answers with the same keys plus `already_retired: true`
     (`agent_runtime/agent_lifecycle/agent_retire.py`, `_sweep_live_placements`). So if a desk is still on
     the canvas after a delete, **asking again is the correct move** — it is the gesture
     that cleans it up, not a no-op.
   - **Archived actors refuse re-upsert, and the client must drop the row.** An
     `office actor-upsert` against a deleted key answers JSON-RPC **4090** with
     `data.reason = "actor_archived"` (`agent_runtime/rpc_methods/office_actor_writes.py::_upsert_actor_archived`). It is
     **terminal**: not refetch-and-rebase, not retry. Re-placing that agent is a NEW create
     with a freshly minted id, never a re-add of the key. The deliberate re-add doors are
     `harness office actor-restore` and `harness office actor-upsert --resurrect`
     (`hermes_cli/harness_parts/parser/`) — both operator gestures, and there is deliberately no
     equivalent parameter on the RPC lane, because a wire parameter is not consent. A
     client that retries this spins forever; that was a live incident.
3. **What the CLI still does here:** `persona instance return-summary`, `persona instance steer` /
   `flow set` (re-wire the picture, never the work — neither creates instances or dispatches
   anything). It sends, steers and opens no chat: that is `agent_chat_send` in your turn, and
   Eternia's chat for a person.

## CLI verbs with no tool

Moved out of the preloaded `SKILL.md` Operate table on 2026-11-20 (hermes row
`RT-FU-TWO-SHARED-SKILLS-RUN-OVER-THEIR-PER-TURN-SIZE-LIMIT`): these verbs have no in-turn tool,
so the CLI is the answer. Where a row names a tool in `SKILL.md`'s Operate table, the tool wins.

| Do | CLI |
|---|---|
| find the on-level chat instances an OPERATOR can message | `hermes harness persona list --json` → chat-mode `personainst_<role>_agent_<hash>` rows (cross-check Stage C `mission_control.agent` buttons) |
| re-route a steering edge in the agent graph | `hermes harness persona instance steer …` (supports multi-parent fan-in) |
| replace a whole agent-graph document | `hermes harness flow set …` (reconciles `steered_by` for the instances it references; never creates instances) |
| return a child's bounded summary to a parent chat | `hermes harness persona instance return-summary …` |

## Diagnosing a stalled or failed chat turn

Work the receipts, in this order. Do not code-spelunk first.

1. **Read what came back.** A finished request arrives as its own message: `Status`, the reply or
   an `Error` text, and the thread to read (`agent_chat_open` with its `session_id`);
   `agent_chat_dispatches` shows what still runs. A prose claim with no tool row behind it is
   fabrication, not a slow turn.
2. **It may have run** (`chat_turn_may_have_run`, or a request whose state is `unknown`) — check what
   its last tool left behind, then ask again as a new message. There is nothing to dismiss.
3. **The chat is not found** — do not keep retrying that `session_id`; send without one, and a new
   chat opens.
4. **The provider refused it** — it never ran: a used-up limit, a rejected credential, a model the
   account cannot reach. Wait for the reset or have the credential fixed, then ask again. A 5xx, a
   timeout or a dropped stream is NOT this: that one may have run.
5. **The time budget ran out** — the turn spent its `max_seconds` (30 minutes for a request unless
   you pass another). Raise it deliberately or split the ask.
6. **Wrong root, or the right root and the wrong profile — two different faults.** An
   EMPTY or unfamiliar roster is a ROOT fault: check `observer.store_root` (a
   `%LOCALAPPDATA%` shadow root is the classic). A roster that looks right while the turn
   behaves wrong — no MCP, unexpected model — is a PROFILE fault: check `observer.hermes_home`
   and remember the launcher's serve child runs under `profiles\base` or the persona's own
   bound profile, not your CLI's `alice`. Switching `HERMES_HOME` will not change the
   roster (measured 2026-08-28); it changes which `config.yaml` answered.
7. **Relay refusals** are typed and carry lineage: `relay_depth_limit`, `relay_cycle`,
   `relay_budget_exhausted`. Read the `relay_chain` on the refusal rather than guessing.
8. **Transcript truth** is the stored chat: `agent_chat_open` (tail, `before=`, `query=`).
9. **Duplicate or vanished agent rows** — never add a dedup heuristic. Compare `harness query roster`
   with what the screen shows and name both.

Treat a stall as a Harness gap and name it: which command, which typed error, which
receipt was missing. "It hung" is not a report.

## Placing and operating a QA agent (verified live 2026-08-24)

The fresh-instance-per-QA-task ruling above works; these are the details it omits,
each re-verified live because the surrounding text had already drifted.

1. **Get the ids first — they are not guessable, and the payload key is `items`.**

```powershell
$env:HERMES_HOME = 'X:\Eternia\.hermes\profiles\alice'
hermes harness realm list --json      # .items[].id  → realm_codex-test-realm_cad6d4
hermes harness workspace list --json  # .items[].id  → ws_codex-test-workspace_28d285
```

   Either home answers these identically — realms, workspaces and the roster live in the
   shared store, not the profile (measured 2026-08-28; see "base vs alice" under Roots).
   The home matters from step 4 on, where the turn's profile decides MCP admission and
   model: it runs in the live serve (under `profiles\base` or the persona's own bound
   profile), not under this shell's alice home, so quote the home with the receipt.

   A workspace row also carries `agent_ids` / `live_scoped_agent_ids` — that is how you
   check an instance is actually ON the level rather than merely existing.

2. **Create + place in one call. The answer names the instance to message.**

```powershell
hermes harness persona instance create `
  --persona qa --add-instance --placement-id qa_agent_<8-hex> `
  --workspace-id <ws_id> --realm-id <realm_id> `
  --display-name "QA - <task>" --title "<task>" --json
# → ok, persona_instance_id = personainst_qa_agent_<8-hex>
#   session_id = persona_chat_personainst_qa_agent_<8-hex>_<12-hex>   ← message THIS
```

   `--placement-id` mints the instance id (`personainst_<placement_id>`), so the 8-hex
   suffix is yours to choose and must be unique.

3. **It stands on the office level already.** `--add-instance` seats it, like the
   `agent_add_instance` tool. To see who stands where:
   `hermes harness office show --workspace <ws_id> --full --json`. To move a prop:
   `office actor-upsert --workspace <ws_id> --actor-json <path-or-inline>`. **One escape hatch:**
   `--resurrect` raises a DELETED key; the sanctioned verb is `harness office actor-restore`.
   Others: `actor-remove` / `actor-restore` (archive-never-delete), `set-folders`, `resolve-conflict`.

   **`--expect-revision` is per-ACTOR, not per-surface.** Passing the surface revision for
   a NEW actor fails `stale_revision: expected 10, have None`. Omit it when creating.

   **Adding an actor does not bump the surface's `revision`/`updated_at`** (one file per
   actor). A UI that re-renders on surface revision will not notice a CLI-placed actor;
   expect to refresh, and suspect this first when a placement "did not work".

   **A persona instance on the roster and the agent the operator sees are not the same
   thing.** On 2026-08-24 the roster held three `qa` instances while the office rendered
   exactly one — a different one from the instance a chat turn had been sent to.

4. **Send the real ask** (`agent_chat_send` to that instance), then **delete** on close (step 3 of the
   ruling above, and read the delete-lane notes there) — an accumulating roster is its own
   collision surface. The delete archives the instance AND sweeps its
   office actor, so the operator's canvas clears with it.

## MCP admission: read the receipt, never the agent's prose

Three levels, never conflated: **configured** (declared in the profile's `mcp_servers:`),
**admitted** (`harness query instance <id> --json` → `mcp.admitted`, resolved now under
`observer.hermes_home` — a current resolution, not history), **exercised** (the `mcp__*`
call's trace row). Zero calls does not disprove admission,
and admission does not prove a call. A claim of MCP access names the level and its id.

Typed refusals (`agent_runtime/mcp/admission/`): `mcp_admission_lane_busy` (another
admission in flight; registration is process-global and serialized), `mcp_admission_timeout`
(registrar still running, may land for a LATER turn), `mcp_sdk_unavailable` (**this runtime has
no MCP client** — the optional `mcp` pip extra is not in the venv; the hint names
`pip install "hermes-agent[mcp]"` and the required runtime restart), `mcp_not_registered_on_lane`
(the registrar returned but the server is not in the registry). Since 2026-09-02 those last two
are separate codes: the SDK-absent case used to wear the server's code and its hint, which is the
misdirection the scope note below records. **There is no fallback
lane behind any of these** — the old `qa.request_screenshot` contract went with the
mission lane, so a denial is terminal for that route.

**An agent can report "admitted" while holding no MCP tools.** Verified live 2026-08-24:
one turn's reply said all three servers were admitted while `mcp_admitted_servers` was
`0` and no `mcp__*` tool existed in its callable schema. Believe the receipt.

**Scope note (2026-08-26) — the "chat lane admits nothing" gap is CLOSED.** Through
2026-08-25 this skill carried a standing gap saying a chat turn always got
`mcp_admitted_servers: 0`, that launching the Launcher did not fix it, and that Stage C
visual proof therefore could not be driven from a Mission Control chat turn. **That
premise was false and must not be planned against.** Root cause: hermes declares the MCP
client SDK as an *optional* pip extra (`mcp = ["mcp==1.26.0", …]`) and no provisioning
path installed it, so `tools/mcp_tool` set `_MCP_AVAILABLE = False` and
`register_mcp_servers()` returned `[]` in 0.00 ms — the runtime had no MCP client at all.
Admission, declaration, resolution and policy were all healthy the whole time. The live
venv was repaired and the launcher installer now passes the `mcp` extra
(`mission_control_hermes_installer.dart`). The lane works; drive Stage C from a chat turn.
Full evidence: `Launcher_Brain/20 — Active Initiatives/mcp-lane-cold-root-cause-2026-08-26.md`.

**The one diagnostic worth keeping from it.** If `mcp_admitted_servers: 0` with
`mcp_not_registered_on_lane` ever reappears, **check that the venv can import the SDK
first** — before re-auditing config, declarations, or roots:

```powershell
X:\Eternia\.hermes\venvs\hermes-agent\Scripts\python.exe -c "import mcp; print(mcp.__version__)"
```

That failure mode WAS invisible by design: `mcp_not_registered_on_lane` says "check the
server is running and its command resolves", which sends you to the two things that are
already fine. Since 2026-09-02 that turn reports `mcp_sdk_unavailable` instead and names the
extra and the restart — the check above stays because a receipt from an older runtime, or an
import that fails for some other reason, still lands on the old code. The installer's own
verify step (`from tools.mcp_tool import
_build_safe_env`) succeeds with the SDK entirely absent. Two further notes: the fix does
not reach a running process — `_MCP_AVAILABLE` is a module-level constant read at import,
so **restart the Hermes runtime from Mission Control** after any SDK install; and a
`mcp_servers:` block in `config.yaml` is still only a DECLARATION and proves nothing about
the live lane. The turn's receipt remains the authority.

## Stage C visual proof

There is exactly **one** sanctioned visual-proof path: the Stage C MCP server
(`EterniaLauncher/tool/stagec_qa_mcp_server`) driven through the
`launcher-mcp-operations` skill (renamed from `launcher-stagec-mcp-screenshot`
2026-08-28). Load that skill and follow it. Do not invent a
Python capture path inside `agent_runtime`, do not shell a PS1 acceptance-matrix script as
an agent, and do not substitute a generic desktop screenshot tool.

- "Screenshot what's on screen now" → message this task's QA instance
  (`agent_chat_send`) and have that turn call `mcp_launcher_qa_screenshot_window`
  directly. It is a pure capture primitive: no launch, no attach, no login, no reap.
  (Which instance to message is the fresh-instance-per-task ruling above, not "whichever
  QA row is already on the level".)
- Driven proof (navigate, click, login, verify state) → the full MCP marionette control
  path in `launcher-mcp-operations`, under the QA `stagec-smoke` profile.
- **Never kill Tony's live Launcher session to take a screenshot.**
- Deliver each capture as a `MEDIA:<absolute path>` line, verbatim, on its own line.

Screenshots must be at least desktop-sized, redaction-clean, nonblank, and tied to the
intended Launcher debug build/profile — otherwise the visual proof is not complete. Known
hazards are listed in `proof.md`.

## Preserving runtime evidence

- Archive-never-delete, **including the verb named `delete`**. `persona instance delete`
  (alias of `retire`) archives and preserves chat history; `office actor-remove`/`actor-restore` does the same for
  placements. There is no hard-delete path you should be reaching for — see the delete-lane
  notes under the QA ruling for what a deleted actor's 4090 `actor_archived` obliges a
  client to do.
- **What preserves and re-reads evidence:** the stored chat (`agent_chat_open`, `session_search`); the
  event log and its rotated slices under the runtime root (`agent-runtime/events.jsonl`,
  `events_archive/`, `events_manifest.json`); and `persona_instances_archive/` for retired rows.
- **"What does the turn actually see?"** is answered by the agent's prompt details in Eternia (Context
  Inspector), not by re-reading the transcript. Reach for it when a reply cites a field or skill the
  transcript cannot account for — before blaming the persona.
- Keep the raw artifacts: chat payloads, tool traces, screenshot paths, generated backend
  `qa_artifacts` logs. A summary that discards the receipt is worth less than the receipt.

## Final report shape

Keep the closeout blunt and evidence-based:

- the persona instance and chat root you used, and the `client-message-id` / `turn_id`;
- `run_ids: []` (the chat lane creates no runs — say so rather than omitting it);
- MCP admission / tool-count receipt and the `mcp__*` trace rows, when MCP was involved;
- commands run and their actual results;
- artifact and screenshot paths;
  - Screenshot paths reach the operator as a MEDIA:<absolute image path> line on a line of
    its own, copied through VERBATIM — see the image-line rule in `SKILL.md`
    "Non-negotiables". It binds the closeout and every relay alike.
- commits created, if any;
- what worked smoothly;
- what required manual recovery;
- remaining Harness gaps, if any, named precisely.

Never say "works end to end" unless you ran it and read the output. If a step was blocked,
report the exact blocker and what you did verify — a partial result honestly bounded is
worth more than a confident summary that nobody can check.

## Delegation — send an agent request and get a summary back

*(Absorbed from `harness-continuity` 2026-08-28. The SKILL.md carries the
four rules; this is the full recipe.)*

Use this when a chat turn needs another agent, a deep investigation, or a
narrow side quest that should not bloat the parent context.

1. Send exactly one agent request at a time — `agent_chat_send` from inside a
   turn. There is no assignment or dispatch surface; a message is the whole handoff.
2. Give the target a narrow objective, an explicit stop condition, and the
   parent session id or return target.
3. Let the target work in its own context. Do not copy the parent transcript
   into the target unless a short excerpt is required.
4. Sample progress from what the target actually returns and from artifact
   refs. Never read or paste the target's full transcript into the parent.
5. When the target is done, return only: one short summary paragraph;
   concrete artifact refs or Stage C proof ids; any blocker or next action.
6. Resume the parent from that summary and refs.

The first-class return primitive, when the target's result must appear in the
parent chat:

```text
hermes harness persona instance return-summary <persona_instance_id> \
  --parent-session-id <session_id> \
  --summary "<bounded summary>" \
  --proof-id <stage_c_proof_id> \
  --artifact-ref <artifact_ref> \
  --json
```

The return is bounded by design. It posts a redaction-safe assistant message
into the parent session, records lineage via `returned_to`, and emits
`steer.returned` with refs. The summary is truncated to a hard limit and refs
are capped — send pointers, not payload.

There is no daemon, run row, or topology `progress_peek` field to poll —
removed 2026-07-30. Progress is what the target says in chat plus the
artifacts it names. Intervene only on a stall, an explicit block, or scope
drift, and intervene by sending the target another message on the same chat
root so it keeps its context and prompt cache.
