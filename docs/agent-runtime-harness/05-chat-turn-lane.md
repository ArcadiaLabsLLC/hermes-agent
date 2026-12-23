# 05 — The chat turn lane: one turn, end to end

Every chat's turn runs on upstream's session owner, one per profile home. Hermes adds its own rules to it at one
seam: `gateway/run_turn_runner.py` enters `agent_runtime/chat_turn/engine/authority_policy.py::authority_turn`, which
binds the persona's tools, MCP servers, approvals, prompt, folders and limits, or refuses the turn before a model call.
What a turn leaves beside its history rows is one line of facts, `agent_runtime/chat_turn/engine/authority_turn_facts.py`.
Phases, traces, a turn journal and a timing block are gone with the engine that wrote them.
Anything the code could not be made to say sits under `## Open rows` or is gone.

## Message-local skill selection

`runtime.chat.message.skills` carries a list
of explicit preload names, lowered to repeatable `mission-chat message --skill`.
It remains part of that message through the existing journal/replay path and
joins the existing preload resolver, rather than writing the session's
next-turn queue. Invalid selection refuses before queue consumption.
Implementation and validation: [message-bound skills](../downstream/message-bound-skills-2026-10-31.md).

## Native result delivery

`agent_runtime/chats/sessions/persona_chat_continuity/wire.py::native_wire_row` redacts native
history without applying a second size ceiling to tool results, assistant/system
content or tool-call arguments. Upstream sizes results through its own three
layers (tool caps, spillover, aggregate budgets) and owns context compression. The
fork's composed-envelope limits remain in
`agent_runtime/chats/sessions/persona_chat_continuity/bounds.py::bound_composed_user_content`;
the admitted operator message is preserved in full, with the remaining space
shared by the runtime HUD and skill preload.

`agent_runtime/chats/sessions/native_persistence.py::project_native_message` feeds the live
message and the SQLite row, so both must preserve the upstream-selected result
and canonical arguments. Spill paths retain upstream's cache lifecycle; they are
not a durable recovery promise. The real flush/replay, spill, redaction and
receipt controls live in `tests/agent_runtime/test_native_result_policy_downstream.py`.
Launcher owns its generated reply-page target independently of these policies.

Native projection preserves upstream message fields, durable identities and all
valid tool calls. `persona_chat_continuity/content.py` redacts readable content
without flattening native blocks or scanning opaque media/signatures as text.
SQLite still uses upstream's durable multimodal projection; preserving a live
image does not promise that its bytes survive a restart. The native history
loader requests upstream's replay repair so compression markers survive cold
reads. These guarantees are exercised through the actual loader and SQLite flush
in `tests/agent_runtime/test_native_representation_downstream.py`.

## Operator text and full transcript reads

### Mid-turn input

The steer buffer keeps the provenance of a `TimelineNotification` (`agent_runtime/upstream_doors/steering.py`), so a
machine notice never gets the user-steer wrapper and never sets the user-intervention flag.

An agent's waiting question (an open clarify ticket) is settled by the next turn
in its chat. Controls are in `tests/agent_runtime/test_agent_list_pushes_waits_and_approvals.py`.

`agent_runtime/chat_turn/engine/operator_message.py::normalize_operator_message` is the admission
policy: nonempty text up to 64,000 Unicode characters, preserving whitespace. Oversize input receives a typed refusal
before dispatch. `agent_runtime/chat_turn/engine/chat_text.py::redact_persona_chat_text` masks secrets and keeps the
whole text.

The existing SQLite flush seam calls
`agent_runtime/chats/sessions/native_persistence.py::project_native_sidecar` after upstream has
assembled `api_content`, including synthesized sidecars. New native writes use
the same redaction policy as live and cold replay; non-native persistence and opaque
reasoning fields remain upstream-owned. This does not rewrite historical rows.

### The session owner's queue table

The owner's queue table (`session_admissions`) keeps each message as it was sent, because a queued one must run as
typed. `agent_runtime/chats/sessions/settled_input_text.py` masks its text once its turn is over, whatever the end, and
at the owner's start whatever the last one left. The digest stays, so a repeated send is still recognised. Left as
sent: a queued, running or unknown message, a group chat's and the HTTP API's. The database file keeps no copy
(`secure_delete`); its `-wal` file can hold one until later writes overwrite it or the owner closes the store.
Control: `tests/agent_runtime/test_settled_input_text.py`.

### Native redaction boundary

`persona_chat_continuity/wire.py::native_wire_row` owns native readable-content
redaction for live messages and cold replay. It redacts `content` (text leaves
and ordinary JSON credential values), `tool_calls[].function.arguments`, and
metadata classified by `persona_chat_continuity/content.py::NATIVE_METADATA_REDACTORS`.
That inventory is the authority for known metadata fields: readable strings
are masked; provider carriers remain byte-exact, including signed thinking text
paired with its signature. The upstream durable reasoning-field inventory is
checked against it, so an upstream addition requires explicit classification.

Unknown top-level extensions and extra tool-call/function metadata still pass
through without a redaction guarantee. They remain live; only upstream's selected
top-level fields and persisted nested structures reach SQLite. Opaque carriers
can include readable text, so this boundary is not a guarantee that every secret
is removed from provider state. Do not recursively scrub signed/encrypted/media
payloads or drop unfamiliar provider keys. A newly introduced carrier needs a
provider-aware review, not an inferred exemption for arbitrary readable text.

The final native sidecar seam deduplicates only after redaction; upstream
non-native writes and distinct API text remain unchanged. Display curation owns
message redaction and preview slicing. The operator history adapter preserves
that text and its content reference without another sanitizer or whitespace
rewrite. Full reads use the same curation; tool reads retain native redaction.
Missing or malformed continuation revisions are invalid requests before storage
is opened; a valid but stale revision remains `content_changed`.

## Discussion participants

A discussion runs in rooms of its own (`agent_runtime/discussions/`), apart from an agent's operator chat. An Intelligence conversation with one agent is that
agent's operator chat (the shared Agent Console); there is no second, profile-scoped
conversation engine — `ConversationService` and `runtime.conversation.*` are retired
(`RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT`, owner 2026-11-21 "yea retire the old
path"); saved profile groups are not kept working (doc 04 § The in-process engine).

## Existing operator conversations

`runtime.operator.conversation.memory` (console tier, `rpc_methods/operator_inspection.py`
→ `operator_session_inspection.inspect_operator_memory`) is the read surface for what a
persona remembers. It passes the same exact-target and owner checks as `.settings` and
`.skills`, then reads inside `persona_profile_context`, so the stores are the persona's
own profile home, never the serve's: `stores[]` (`memory` / `user`: `enabled`,
`entries`, `char_count`, `char_limit`, upstream `load_on_disk_store`) and
`write_approval` (`enabled` from upstream `write_approval_enabled`, `pending[]` as
`id`/`action`/`target`/`summary`/`origin`/`created_at`, never the staged payload).
`on_lane` is `include_profile_memory`: whether this persona's turns load the store at
all. It applies and discards nothing; staging approval is a later write verb.
`test_operator_session_inspection` proves profile isolation, the pending projection, no
file created and the owner refusal.

A child spawned inside a persona turn carries the binding: the child-env builder
(`tools/environments/local.py::_apply_profile_home`) states the bound home as `HERMES_HOME`
and, only when a home was bound, `HERMES_PROFILE_PINNED=1`, so a child `hermes` of a
`default`-bound turn (whose home is the root) keeps it instead of following the sticky
`active_profile` (`hermes_cli/main.py::_apply_profile_override`, receipt `binding_pinned`;
[plan](planned/persona-binding-child-default-profile-2026-10-27.md)).

`runtime.operator.conversation.permissions` uses those same exact-target and
owner checks, then resolves `permission_state` through
`tool_permissions.permission_state_for_chat` inside the owning profile scope.
It reports the selected native chat's effective mode, blocked tools, expiry and
remaining turns. It neither activates the chat nor consumes a bounded grant;
the existing permission writer remains the sole mutation path.
`test_operator_session_permissions` covers two chats on one instance, foreign
owner/install refusals, and unchanged grants, transcript and default pointer.

Restored image turns can carry native image hints and screenshot markers after
their injected envelopes. `persona_chat_history.operator_envelopes` separates
the suffix before applying the strict envelope readers. It uses Hermes's native
image-note reader and the operator upload store's reference shape to project
uploads as the same `MEDIA:` declarations written by the live mirror. The saved
model history keeps its native representation. `test_operator_attachment_history`
covers multiple uploads, canonical media lines and ordinary prose.

## 1. A request from a paired install

`agent_runtime/agent_requests/from_peer.py` submits it to its target's owner. Its admission there
(`dispatch:<install>:<request id>`, sent by that install) is what a repeat, a stop and the answer to a question are
checked against.

## 3. Model selection

Four tiers, highest wins, resolved once in `agent_runtime/chats/sessions/persona_chat_session.py::next_turn_model_selection`:

```
chat-session override  >  instance override  >  persona default  >  config default
```

A DISPATCHED thread (minted fresh per task, `agent_runtime/agent_requests/dispatch_session_policy.py`) with no override
of its own takes the override of the thread it supersedes, walking `_dispatched_from` predecessors
(every mint repoints the default thread, so the console thread the operator chose a model on can sit
several dispatches back) — the model the sticky policy would have continued with — at the chat-session
tier; and, when every tier is still empty, the dispatcher's own chat override (`requested_by_session`)
as the last tier, so a relay never refuses `model_unset` while its sender has a model. Read every turn,
never copied; the turn's model receipt names the tier `dispatch_predecessor` / `dispatcher`
(RT-RELAY-DISPATCH-THREAD-NO-MODEL).

The chat-session override persists under `mission_control_chat_model_override`
(`agent_runtime/chats/sessions/persona_chat_session.py::persist_chat_model_override`), per chat, not per instance.
`api_mode` is not a tier of its own: it belongs to the provider it was chosen with, so
`effective_api_mode` is the agent tier's while the effective provider is the agent tier's, and a chat
override onto another provider derives it from the selected provider by the `persona set-model` rule
(`agent_runtime/providers/api_mode.py::turn_api_mode`). An Anthropic `api_mode` carried onto `openai-codex` POSTed to
`…/codex/v1/messages` and met a Cloudflare 403 (2026-10-19). Chat-lane compaction has its own cap:
`agent_runtime.mission_chat.compaction_threshold_tokens`, default **150,000**
(`agent_runtime/runtime_config/runtime_config.py::MissionChatConfig.compaction_threshold_tokens`), applied so it can only make compaction fire *earlier* than
the compressor's own `ratio × window` derivation.

## 4. Tool access posture — unbounded by default, restriction by exception

The 2026-08-09 ruling inverted this lane. `agent_runtime/chat_tools/tool_permissions.py` answers two questions
that used to be one (`:1-21`). **Standing posture**: `default_permission_mode()` (`:221-251`) reads
`agent_runtime.tool_permissions.default_mode` from the ROOT config, shipping as `unbounded`
(`permission_modes.py:69`). It loads through `load_root_runtime_config` so a sticky-active profile
cannot widen the runtime, and any config fault resolves to the *bounded* fallback
(`permission_modes.py:75`) — the shipped default is wide, but nothing the runtime failed to read
hands out capability. **Did the operator narrow THIS session?**: the `ChatToolPermissionStore`
record (`:79-130`), which survives the ruling **inverted** — once the escalation lane, now the
RESTRICTION lane. A stored `profile_default` is the no-opinion sentinel the expiry writeback has
written for months and is explicitly not read as a pin (`:269-282`); reading it as one would have
frozen every session that ever held a lapsed grant into the old bounded tier. An unrecognised stored
mode clamps to `bounded`, not to the wide default (`:91-103`).

Every consumer reads one answer, from `permission_options_for_chat` (`:285-301`). What unbounded
does on the lane (`agent_runtime/chat_tools/chat_lane_bundle.py`, where the chat-lane scope family lives since lane L5):

- `_blocked_tool_names_for_chat` returns `[]` outright (`:583-586`), so the pre-ruling
  `PERSONA_BLOCKED_TOOLS` set (`agent_runtime/chat_tools/personas.py::persona_blocked_tools`: `delegate_task`, `clarify`,
  `memory`, `send_message`, `cronjob`, plus registry hygiene) does not apply to the default posture. Registry-hygiene names are still
  unioned at agent construction on every lane — hygiene is junk removal, not a permission tier
  (`:594-597`).
- `_enabled_toolsets_for_chat` (`:684`) runs the DECLARATION (§4c) → chat capability augmentation →
  the T3/T6a cost policy → the MCP admission scope, and `unbounded` bypasses the cost policy, never
  the declaration. `file` / `terminal` / `code_execution` / `browser` / `vision` are
  therefore present on a default turn because `harness_core` names them; a *bounded* persona
  restores what the cost policy cut via
  `agent_runtime.personas.<id>.chat_lane_restore_toolsets`.
- The per-persona DEFER (`agent_runtime.personas.<id>.chat_lane_defer_tools`, root config,
  `agent_runtime/chat_tools/chat_lane_defer.py`) is posture-independent: the listed tools leave the eager array
  for the `tool_search` listing on every posture, `unbounded` included, and stay callable through
  `tool_call` (the turn binds the list for the bridge's config reads,
  `agent_runtime/chat_tools/turn_defer.py::scoped_turn_defer`). Deferring is never a grant. Each turn's
  model-input record carries `tool_schema.per_tool_chars` and `prompt_surface` (chars of the wire
  form, by part), and a first turn logs one `prompt_surface …` line.
- The turn's tool form has ONE owner, `agent_runtime/chat_tools/chat_lane_tool_form.py::settle_turn_tool_form`
  (plan `archive/tool-form-one-owner-2026-10-08.md`): at construction (`apply_chat_lane_defer`,
  from the runner's factory, no pin) and in the eternia-harness `pre_llm_call` hook before the
  turn's first request, it assembles the lane's raw definitions plus the constructor's post-build
  extras with the persona's names deferred (upstream's `assemble_tool_defs`), re-deriving the
  `tool_search` bridge from the current catalog. The raw read and the assembly are memoized per
  process on CONTENT — `chat_lane_bundle.registry_content_revision`, `admitted_mcp_tools(agent)`
  (this run's `mcp-*` scope by name, toolset and schema digest), the actor's toolsets, the
  persona's names, the context window, the tool-search config, `config.yaml`'s signature and the
  Launcher link scope — never `registry.generation`, which admission moves twice a turn. The form
  is published only when its bytes moved (the run's block pruned in the same write), and only then
  is the session pin re-written: the pin is the turn's pre-brief `request["tools"]`. One log line
  per turn: `tool_form_receipt turn=… source=<unchanged|memo|rebuilt> publishes= pin_written=
  names= json_bytes= admitted=`. The factory sets `agent._skip_mcp_refresh` on every actor it
  builds, so upstream's between-turns MCP refresh does not run on this lane
  (`adopt_late_connections` still does, ahead of that flag); upstream's turn-1
  `persist_tools=True` write and the rebuilt actor's `restore_agent_tool_prefix` are left as they
  are — the restore folds a rebuilt actor onto the wire form, which the owner then leaves alone.
- `agent_chat`, `board` and `clarify` are unconditional chat capabilities
  (`_CHAT_CAPABILITY_TOOLSETS`, `:902`) regardless of the persona's configured list; `clarify` is
  additionally un-blocked by name on the bounded lane (`:603`), which has a clarify bridge.
- The Launcher's app functions (`launcher_app_functions`, Stage 7) join the augmentation once a
  Launcher has listed them; under `read_only` the same chokepoint blocks every entry the Launcher
  marks `requires_confirmation` (`extra_blocked_tools_for_permission_mode`) beside `READ_ONLY_BLOCKS`.

The Launcher may mark an offered app-function entry `always_loaded: true`. Hermes keeps those
entries visible through tool-search assembly, including a persona's defer extension; this is a
discovery preference, not a grant. The bound connection's cached catalog owns the marks
(`agent_runtime/app_functions/launcher_app_functions.py`), and the definitions memo includes that catalog's
lifetime token and origin. Re-declaration replaces the token even when another connection already
synced identical registry entries. An unlinked turn, a retired catalog, a different connection and
an out-of-reach origin cannot inherit the promotion. Older Launchers omit the mark and retain deferred discovery.

With several Launchers attached, the registry holds the UNION of their catalogs and each turn sees
only its bound link's entries, with that link's schema for a name two Launchers declare differently
(`_offered_to_bound_link`, `_bound_schema`); a switch between them moves no `registry.generation`.
There is no per-connection registry scope: the profile-home scope stays.

One door for a name the session already has (lane bridge-direct, 2026-10-08). A `tool_call`
that names an in-scope eager tool is dispatched by name, not refused: upstream's "directly-listed
tool, not a deferred one" correction cost a full provider round trip for an unambiguous call
(`launcher_generated_list`, turn `agent-chat-send-db7a2d34`). `agent_runtime/chat_tools/bridge_rebinds.py`
rebinds `resolve_underlying_call`, `scoped_deferrable_names` and `dispatch_tool_search` at
`tool_search.py`'s fork seam: the bridge's scope is the session's own definitions, eager or
deferred (one function read by both the dispatcher and the executor's unwrap), an unknown name
keeps upstream's correction, and a search reports the eager tools that answer a query under
`directly_available` beside the unchanged deferred `matches`. The describe `call_rule` says an
eager tool is called by name. Nothing is granted that the session did not already offer.

Launcher also owns the WHEN: an entry may carry a one-line `guidance`, and the
`eternia-harness` tool-guidance prompt section renders it only while that tool is in the
session's list (`agent_runtime.app_functions.launcher_app_functions.app_function_guidance_lines`), so the tool
brief, the prompt line and any skill derive from one host-owned text (lane host-guidance,
2026-10-08). Launcher owns the brief in each promoted entry's first sentence. The existing provider middleware
(`agent_runtime/chat_tools/downstream_schema.py`) sends that brief and the input schema; `tool_describe` retains the
full description, and `launcher.generated.list` returns the full component catalog and examples.
Only `launcher.generated.list` and `launcher.generated.create` currently request this exposure.
New component kinds belong in that catalog rather than growing the always-loaded tool schema.
There is no additional prompt section or per-turn catalog fetch. Intelligence's native worker
retains a typed `SessionBinding` on the gateway's existing session record
(`agent_runtime/chats/sessions/conversations/worker_app_functions.py`) so continued turns and agent replacement
use the same discovery boundary. The worker adds no attributes to the upstream agent. The gateway's
teardown chokepoint releases that record's exact catalog and open app-function requests; closed
records cannot reacquire the link. A failed initial construction releases its binding, while a
failed replacement retains the still-live agent's connection. Discovery and construction hold no
session lock across network or factory work, and a late result cannot revive a closed catalog.
Eager resume, branch creation and compute-host construction use a fork-owned construction scope
until registration attaches the same binding under the session lock, before I/O or publication.
Duplicate resumes and failed registration release the abandoned catalog, including errors after
the transfer; a failed registered record cannot rediscover. Compute-host fallback migrates the
same binding to its minimal record. The scope is context-local and transient,
not a second session registry; no additional discovery request or model-schema change is introduced.

`apply_chat_lane_tool_scope` (`:890`) is the display-parity door: it threads the REAL chat-lane
resolution onto the operator preview, so `persona tool-diff` reports what the turn ships. It sets
`configured_toolsets` from the same declaration on BOTH modes since S0a; the
`all_registered_toolsets()` arm it used to take under `unbounded` is what made every persona's
preview read 32 toolsets / 79 tools. It also carries the typed account of what the scoping removed
(`chat_lane_capability_drops`, `:744`) — survivors alone were never an account of removals.

### 4c. The declared toolset (S0a, 2026-09-03)

The harness lane admits by the persona's BOUND PROFILE `toolsets:` key, read by
`agent_runtime/chat_tools/persona_profiles.py::declared_lane_toolsets` and handed to every caller through
`agent_runtime/chat_tools/persona_profiles.py::effective_toolsets`. A profile that declares nothing — or only the upstream default
`["hermes-cli"]` that `hermes_cli/config_defaults.py` writes for an unset key — resolves
`agent_runtime/chat_tools/personas.py::HARNESS_LANE_DEFAULT_TOOLSETS` = `harness_core`, reported as
`toolset_declaration.source: lane_default`; any other list is honored verbatim as `profile_config`;
an unresolvable profile home resolves the same default as `profile_unresolved`. A YAML fault
resolves narrow, never wide. `harness_core` (`agent_runtime/chat_tools/harness_toolset.py::HARNESS_CORE_INCLUDES`, registered into
upstream's `TOOLSETS` by `ensure_harness_core`) is a composite of 16 member
toolsets — `agent_chat`, `board`, `clarify`, `delegation`, `terminal`, `file`, `web`, `browser`,
`browser-cdp`, `skills`, `memory`, `todo`, `session_search`, `vision`, `code_execution`, `course` (the
course persona tools, `agent_runtime/course/course_tool.py`, since 2026-10-26) — expanded
to those NAMES by `agent_runtime/chat_tools/toolset_names.py::expand_toolset_names` so the cost policy, which drops by name, still
sees them. Measured 2026-09-03 on all four mission personas: **43 callable tools, 0 withheld**
(was 79 / 17). `model_tool_tokens` read 1149 then, a names-only envelope (~12 tokens a tool); since
lane h-prompt-tools (2026-10-05) it is measured from each registered schema as the wire carries it,
chars/4 (`tool_visibility._estimate_model_tool_tokens`): 13,372 for today's 45, every tool eager; 10,183 since lane
h-prompt-brief collapsed every wire description to one line (parameters whole, the full text served by `tool_describe`). The per-persona `AgentPersona.toolsets` list is
LEGACY DISPLAY: it is reported as `persona_toolsets` / `toolset_declaration.persona_list` with
`persona_toolsets_in_force: false` and admits nothing.

### 4a. One visibility resolve per turn (`agent_runtime/chat_tools/chat_lane_bundle.py`)

`chat_lane_bundle` resolves what a chat's turn may use ONCE and memoizes the **composition**, never the probes. The
key is the lane's own identity: persona revision, chat root and a fresh permission fingerprint (mode, source, expiry,
remaining turns, mode blocks), root and active `config.yaml` `(mtime_ns, size)`, runtime root, entry-point lane, and the
**registry content** the composition reads (`chat_lane_bundle.registry_content_revision`: the `(tool, toolset)` pairs,
the toolset aliases, and `tools.registry.check_fn_cache_epoch()`). Content, not `registry.generation`: MCP admission
registers a run's tools and tears them down after it, so the generation moves while the content does not.
Admission-scoped `mcp-*` registrations are left out of the content: they belong to whichever run admitted them. A down
backend still loses its TOOLS at construction because `registry.get_definitions` re-probes on its own TTL; what can go
stale is the toolset NAME in the lane's accounting until the key moves. `invalidate_chat_lane_bundles()` is the explicit
hatch. A bundle whose best-effort components faulted is served to that turn and never stored.

### 4d. Repo-slot context reaches the prompt once (D1.12, 2026-10-11)

The turn's workdir is resolved ONCE, in `build_mission_chat_turn_context` (its three inputs — the
persona, the loaded `AGENTS.md` pointer, the primary slot's path — are first in hand there), and
handed to `mission_chat_reply(workdir=)`; the reply resolves only for a caller that hands none.
Under a slot assignment each assigned slot's declared `context.files` load, each as its own section
(`agent_runtime/workspaces/slots/persona_slots.py::load_slot_context`); a declaration that names none loads ONE file —
`AGENTS.md` when it has content of its own, else `CLAUDE.md`, never one that only points at the other
(`persona_slots.default_context_choice`, owner ruling 2026-11-01; the loaded file's receipt carries
`default_choice`, the other's `not_default` or `missing` with the reason; an agent's own per-slot pick —
`CLAUDE.md` / `AGENTS.md` toggles plus one custom `.md`, `slots.set`'s `context_files` — outranks both,
its receipts saying `override_choice: slot_override` or `override_off`, RT-SLOT-CONTEXT-FILE-PICKS; the turn's prompt-context row
carries the whole workspace receipt, slot receipts included, as `workspace_context_receipt` — None off a
turn — because under an assignment `context_files` has no workspace row, RT-SLOT-RECEIPTS-IN-PROMPT-CONTEXT). The sections ride the `context` tier of
the system prompt — after the static-prefix cache breakpoint, before the end-of-system one — so on a
five-turn, two-slot chat turns 2–5 read them from cache and a changed file re-writes only that turn's
tail; the resident actor's reuse key carries each file's `sha256`, so unchanged files keep one cached
prompt (`tests/agent_runtime/test_slot_context_cache_prefix.py`, RT-SLOT-CONTEXT-IN-CACHED-PREFIX). When the persona sets
`include_core_context_files` AND the workdir is grounded, upstream's prompt builder also injects the
cwd chain for that workdir, so `persona_slots.slot_context_for_prompt` drops every slot section whose
content (BOM, newlines and outer whitespace normalised) the chain carries WHOLE — found through
upstream's public `discover_context_files`, clean of the injection scan, inside the 20,000-char cap
floor (per file and for the merged `AGENTS.md` chain). Every other section is kept: an
`AGENTS.override.md` that replaced the slot's `AGENTS.md`, a non-primary slot, a config workdir
elsewhere, an oversized or scan-blocked file. The workspace receipt carries
`dedup = {"against": <cwd>, "dropped": [[slot, file], …]}`, and the prewarm builds its system message
and receipt through the same `_turn_workspace`, so a warmed actor still matches its first turn.
Measured on a one-slot persona carrying this repository's own `CLAUDE.md` + `AGENTS.md`: prompt
59,503 → 34,669 chars, turn-context build median 4.6 → 9.5 ms (the discovery walk).

## 5. MCP admission — the profile declares the server

`agent_runtime/mcp/admission/` turns the lane's honest refusal into a per-run, per-persona
admission. The invariants it holds (`:19-63`):

1. **The lane blanket never flips.** `discover_mcp_tools()` is never called from here; admission is
   `register_mcp_servers({name: cfg})` over an explicitly resolved subset.
2. **The profile declaration is the admission authority.** `_requested_servers` =
   `declared_mcp_server_names` ∪ `effective_required_mcp_servers` (`:786-812`). **There is no role
   lane.** S64 made declaration the sole authority; S66 removed the residual `task`/`stage`
   parameters and the "role-admitted" wire text (`:130-132`, `:707-712`, `:789-791`). The `role` on
   the decision record (`:352`, `:382`) is REPORTING only.
3. **`unbounded` never crosses the declared set.** `scope_toolsets_to_admission` (`:956`) runs AFTER
   permission-mode resolution and strips every `mcp-*` toolset this run was not admitted. It was
   load-bearing while `unbounded` resolved `all_registered_toolsets()` in a multi-persona serve
   process (that set includes another persona's admitted surface); since S0a §4c the resolved set is
   the profile's declaration, so the scope is DEFENSIVE — it keeps the property true by construction
   rather than by the shape of today's declarations, and it stays.
4. **Single-flight and bounded in time.** An interleaved second admission is refused as
   `mcp_admission_lane_busy` (`:123`); an over-budget registration degrades to
   `mcp_admission_timeout` (`:124`) and the turn continues without those tools.

Since D1.01 (owner ruling 2026-10-10) the admitted registry scope is RESIDENT
(`mcp_admission/resident.py`): it lives while the server's transport session, its listed tools and
the admitted config are unchanged, and isolation is `scope_toolsets_to_admission`. `release_mcp_admission` keeps it at the end of every
admitted run, so `registry.generation` does not move and a reused
actor's `get_tool_definitions` hits upstream's memo. A release fault
is a typed `mcp_admission_teardown_failed` row and never fails a finished turn. `read_only` admits from a
**positive** allowlist — the `reviewer` row of the launcher's own per-profile allowlist, pinned as a
26-tool snapshot (`:190-258`) — so a tool the server grows later is denied by default rather than
silently inherited; a server whose mutating tools cannot be named admits nothing
(`mcp_read_only_subset_unknown`, `:137`). A runtime with **no MCP client at all** —
`tools/mcp_tool._MCP_AVAILABLE` false because the optional `mcp` pip extra is absent — is its
own code, `mcp_sdk_unavailable` (`MCP_SDK_UNAVAILABLE`, read through
`mcp_admission.mcp_sdk_available`), because every such turn used to land on
`mcp_not_registered_on_lane`, whose hint sends the operator at the server and the command —
the two halves that are already healthy. That sentence cost weeks once
(root cause 2026-08-26; `harness-skills/harness-runtime-model/references/proof.md` lists it as
the hazard to check FIRST). Its hint names the extra and the required runtime RESTART, because
availability is read once at import. Warm-vs-cold transport is recorded, not inferred
(`TRANSPORT_WARM` / `TRANSPORT_COLD`) — and **the recorded milliseconds are not a spawn
discriminator**: the honest one is a non-empty admitted SET
(`registered_mcp_server_names()`, `mcp_admitted_servers`), never the clock. And the agent is told when it does not get what it declared:
`render_mcp_admission_line` (`:1713`) puts one compact line on the volatile tail, kept a SEPARATE
voice from the capability block — its denials resolve at a different lifecycle point and it has its
own kill switch, and folding them would give one fact two voices. `MCP_OPERATING_SKILLS`
(`agent_runtime/mcp/admission/vocabulary.py`) also names the surface's operating manuals —
`launcher_qa`: `launcher-mcp-operations` and `eternia-level-editing` (RT-LEVEL-SKILL-PRELOAD) — which a
run admitted the server AND granted the skill gets in its skill index (read on demand since L1.13), each
named on the admission line when it is behind its shipped source (RT-SKILL-FRESHNESS-CHECK); admitting
a tool surface without its manual burned the live 2026-07-29 QA turn.

### 5a. MCP progress (2026-12-20)

The fork no longer relays MCP progress itself (lane w1220zr-hmwholeB). Upstream's MCP handler sends
`_meta.progressToken` and turns each `notifications/progress` into its own throttled `tool.progress`
event (`tools/mcp/handlers.py`, `tools/context.py`). An MCP call is bounded by its configured timeout alone (no reset-on-progress).

### 5b. A provider retry wait

A turn that sits out a provider retry (a 429 or another refusal, a 5xx, a dropped stream) tells its viewers once per
wait, when the wait starts: the plugin event `plugin.eternia-harness.retry_wait` with `wait_seconds`, `attempt`,
`max_attempts` and `code` (`agent_runtime/providers/retry_wait.py::emit_provider_retry_wait`, called from
`agent/turn_api_error.py`).

**A reset no retry can reach ends the cycle instead** (row `RT-RETRY-AFTER-CAP-RETRIES-WEEK-LIMIT`):
each wait is capped at `RETRY_AFTER_CAP_S` (600 s), so a 429 whose reset (the later of its uncapped
`Retry-After` and its `reset_at`) lies beyond `600 s × (max_retries − retry_count)` is a wall every
retry walks into — the Anthropic Account's used week limit slept 600 s three times into the same 429.
`agent_runtime/providers/retry_wait.py::reset_outlasts_retries` (one seam `if` in the retry loop, beside the
attended free tier's `free_tier_cooldown_ends_turn`) ends it: fallback first, else the terminal
result whose `provider_error` settles as a typed refusal with `reset_at` / `resets_in_seconds`, and
no wait is announced. A reset the remaining waits do reach is still waited out.

## 6. Terminal envelope grants

`agent_runtime/chat_tools/terminal_envelope/` is the ONE deterministic answer to "may this command run on
this lane?". It exists because the same lane behaved two opposite ways on 2026-07-26: fail-CLOSED for
a profile-bound persona (the legacy envelope fires on the mere presence of
`HERMES_AGENT_RUNTIME_ROOT`, with no channel to obtain the demanded approval) and fail-OPEN for one
binding no profile (the variable never exported, the envelope inert, `git push origin main`
ungated). A bound `TerminalEnvelopeScope` closes the fail-open branch (`:1-58`).

Four classes (`:156-163`): `git_push`, `destructive_git`, `recursive_delete`, `network_egress`.
**Two independent grant doors** (`:56-70`): the **grants table**, deny-by-default, keyed
`agent_runtime.terminal_envelope.grants.<role>.<lane>` (`:486`) and read from ROOT config so a
profile cannot grant itself the right to push (`:489-497`); and the **permission mode**, where
`resolve` grants any class in `GRANTABLE_COMMAND_CLASSES` on `resolved.unbounded` alone, without
consulting the table (`:687`).

Ruling R-2 removed the last hard floors, so `GRANTABLE_COMMAND_CLASSES` **is** `COMMAND_CLASSES`
(`:168`) and `hard_floor_command_classes()` returns empty (`:1196-1207`). With `unbounded` shipping
as the default, **every envelope class runs on a governed lane today with no stanza written
anywhere.** That is deliberate: R-2 traded a preventive control for a detective one, and the
compensating control is that a mode grant is receipted through `record_envelope_decision`
(`:908-920`) with its provenance. `envelope_decision` returning `None` means "not governed, keep
legacy behavior byte-for-byte" (`:616-628`) — callers must treat it as fall-through, never allow.

## 7. Turn durability and the run budget

The transcript and the admission are upstream's: a message sent twice under one submission id runs once, a stop reaches
the running turn through the owner, and a turn whose process died is upstream's to recover. A chat of before the session
owner may still have a file `mission_chat_turns/<name>_<hash>.json`; `agent_runtime/store/chat_facts.py` reads from it
when its agent was last used, and nothing writes one.

**The run budget is an accounting seam, not a scheduler.** `agent_runtime/chat_turn/engine/run_budget.py` holds no
policy, enforces nothing and never raises: each mechanism decides on its own terms and then declares itself. A budget
trips the run (`RunBudgetExceeded`), lands the turn (a final checkpoint reply), or refuses one call and lets the turn
go on. The block rides the turn's facts line as `run_budget` (`run_budget.py::safe_accounting_block`). A message a
person sent has no wall clock: the step cap, the stream-stall retries and Stop bound it. A run somebody lent (a row, a
schedule, an agent's request, Lens) has one, `agent_runtime.mission_chat.default_max_seconds` unless its sender names
another (`agent_runtime/chat_turn/engine/run_record.py`), and the last `max(60s, 15%)` of it is kept for the checkpoint.

**The volatile tail** is how the agent is told any of this. Contributors register by name with their
own byte budget — `turn_budget` 1024, `capability` 4096, `mcp_admission` 2048
(`mission_chat_tail_roster.py`). Per-contributor, not global, so a
long capability account cannot squeeze out the countdown. Over-budget content states its shortfall
twice: in band, so the agent reads it was not told everything, and as a typed accounting row, so no
operator has to grep prose to learn a fact was clipped.

**What the turn left behind** rides the facts line as `turn_outcome`: the tests it ran, the commits it made and the
files it wrote (`agent_runtime/chat_turn/record/turn_outcome.py`, fed by the eternia-harness plugin's `post_tool_call`
hook in `turn_outcome_hook.py`). Failed calls are included, since a red test is what a turn left behind. The verdict
comes from the exit code alone, `pushed` is `true` or `null` and never `false`, and files come from `write_file` and
`patch` calls that succeeded. Absent means "not recorded": a Codex app-server turn fires no `post_tool_call`.

### 7a. A long tool call lost to a restart (RT-LONG-CALL-WAKE-LOST-ON-RESTART, 2026-10-19)

A call promoted to the background (`agent_runtime/long_tool_calls/long_tool_calls.py`) runs on a worker thread of the
owner that promoted it, so a restart kills it with no finish. Each profile's owner closes that gap for its own home when
it starts, in upstream's `restore_undelivered_completions`: a row whose process is gone becomes one `lost` finish, told
to the agent like any other, and an MCP job whose process died is told the same way.

## 8. Session scope and continuity

`agent_runtime/chats/sessions/chat_session_scope.py` is the ONE authority for *which* chat `SessionDB` is
operator-visible. It exists because the persona-instance store deliberately collapses per-profile
homes onto the shared runtime root while the chat SessionDB did not — so a CLI-lane turn minted its
transcript into `profiles/<active>/state.db` while writing the binding into the shared store, and
the cockpit dropped the row as `session_not_in_db` (`:1-38`). Ladder, highest first — six rungs
(`:43-75`):

| rung | source |
| --- | --- |
| `RELAY_CONTEXT` | the `_HERMES_HEAD_HOME` ContextVar — a nested relay turn cannot escape the operator that started it |
| `ENV_HEAD_HOME` | `HERMES_HEAD_HOME`, what the Launcher supplies |
| `INSTANCE_RECORDED` | `PersonaInstance.chat_head_home` — only when the caller names a `session_id`, because the chat head is a per-CONVERSATION fact |
| `SHARED_ROOT_POINTER` | `<store_root>/chat_head_home.json`, published by an explicitly-headed process |
| `CONFIG_DECLARED` | `agent_runtime.head_home`, written at `harness serve` boot by `root_anchor.py` |
| `AMBIENT_HOME` | degraded: `get_hermes_home()` (`:72-74`). **NOT authoritative** — this is the rung the 2026-07-25 binding massacre and the 2026-07-27 read-lane gap were both computed in |

Env and relay context always win over the pointer, so a recorded head can only ever narrow the
ambient fallback (`:37-39`). One exception, since `RT-CHAT-HEAD-CH2-LADDER` (2026-10-27): a record
stamped `PersonaInstance.chat_head_kind == "per_profile"` is the instance's own agent profile home
and outranks `ENV_HEAD_HOME` for its conversation, with no `ChatScopeMismatch`; a `per_profile`
home that is gone carries `refusal == "chat_head_missing"` and opens no store, never `base`.
`resolve_instance_chat_scope(instance)` is the same answer for a caller holding the instance.
Nothing stamps `per_profile` in production yet (plan
[chat-head-per-profile §7.2 decision 9](planned/chat-head-per-profile-2026-10-26.md)). Public surface: `resolve_chat_session_scope`
and `publish_chat_head_home` here; its siblings hold the rest by job: `chat_scope_model.py` (the scope's
types), `chat_head_records.py` (the pointer and `declared_chat_head_home`), `chat_session_db.py`
(`open_chat_session_db`) and `chat_session_policy.py` (`is_canonical_session_persistence`, the predicate
the unknown and foreign chat refusals gate on).

`agent_runtime/chat_verbs/return_summary.py` is narrower than its name: `return_summary_to_parent_session`
(`:21-60`) posts ONE bounded child summary (1,200 chars, ≤8 refs) into the parent's chat session as
an assistant message — refs and a distillation, never the child transcript.

### Cross-install continuity (S2b, R-IP10)

Everything above holds when the target is on another install, with exactly two
differences and both are stated on the refusal that enforces them.

**`session_id` crosses, and so does a clarify answer, to the machine that asked.**
A session id is a name the far install minted and handed back on the reply, and it
means the same thing on both machines. A clarify token is a ticket the FAR install
minted when its agent asked a question in a turn this install sent. The far serve takes it only when its ticket's question was asked
in a turn that same peer sent — the ticket records the turn's `requested_by`
(`peer:<install id>`), and the caller's install id comes off the authenticated
edge, never a param (`chat_turn.peer_clarify_token`). The token is a 48-bit lookup
key, not a secret, so it is the binding that grants the answer: an unknown token
and another peer's both refuse `clarify_token_foreign`, one kind, so a peer learns
nothing of tickets that are not its own; a peer reseeded since it asked has a new
install id and is refused too (fail closed — answer by `session_id`). An accepted
answer still passes the far serve's session guards and its own approval policy.

**There is no shared default thread across installs.** Locally the default
session is the one this pair has been using; on another install the default is
that install's most recently established thread with anybody, which is almost
never the one the caller means. So `agent_chat_open("@mac/dev")` with no
`session_id` is refused `remote_session_required` — before any dial — and names
the same source for the id.

**The far read is a real read.** `agent_chat_open` with an `@install/` target
calls `peer.thread.read`, which requires the `target` as well as the
`session_id` and applies the SAME lane guard the local read applies
(`_session_belongs_to_chat_lane`, through the shared
`peer_directory.read_chat_lane_tail`). So a session id that is not part of that
teammate's chat lane is `foreign_session` on either machine, and a paired
install can spend a pointer it was given and discover nothing else. Until S2b
that pointer — printed on every cross-install delivery since Stage 7 — resolved
to nothing on the machine that received it.

## 9. The agent create path

`runtime.agent.create` (`rpc_methods/agent.py::_runtime_agent_create`) performs roster row + chat root +
office placement in ONE handler with a recorded-progress reservation
(`agent_runtime/agents/create/agent_create_reservations.py`) and a compensating retire, replacing the launcher's
two sequenced writes over two transports. The service (`agent_create.perform_agent_create`) runs
with no `harness serve` because every lock in the path is a cross-process file lock. The argv
`harness agent create` / `harness agent retire` doors were deleted 2026-10-02 (owner ruling: the
launcher calls both only as methods). `runtime.agent.retire` is the same arrangement for the inverse
(`agent_retire.perform_agent_retire`), and `harness persona instance retire` is the argv door onto
it; see [06 — The inverse](06-office-and-board.md#the-inverse--one-call-takes-an-agent-off-the-level-and-says-what-left).
An unknown persona is refused with `persona_not_found` (`agent_create.PERSONA_NOT_FOUND_REASON`,
message built by `persona_not_found_message`), kept a separate reason from
`persona_roster_unavailable` because the two need opposite responses. Anchors here are symbols
rather than lines because this paragraph's `serve_rpc.py` line number (1960) was pointing thirty lines short of
its handler by 2026-08-27, and read as verified the whole time.

**The create path has THREE phases, and only two of them are atomic** (plan S4).
`instance` and `placement` are the pair the reservation joins — a failure in the
second compensates the first away. `skills` is deliberately outside that join.
It runs after both writes are durable, the receipt reads `placed`
(`agent_create_reservations.py::STATE_PLACED`), and its refusals stamp
`rolled_back: false` because the agent they refuse for is standing, correct and
messageable: only its skill assignment is owed. A placed agent without its
skills is what every launcher drop produces today; retiring it to satisfy
atomicity would archive a working agent to undo a file copy.

**What the phase does, in order** (`agent_create.py::run_skills_phase`). Every
id must be identical under BOTH `serde.safe_id` and the store's own
`safe_assignment_token` before any root is walked — that is what makes "never
path-joined from input" true and what makes the ack's `assigned` the list the
store HOLDS rather than one it quietly re-spelled. Then every canonical id
(`agent_runtime.install_roots.profile_home.CANONICAL_SHARED_SKILL_IDS`) goes through
`skill_install.install_and_verify_harness_skill`, which refuses unless the
destination exists, the install receipt is `ok`, AND an independent
`harness_skill_hash_mismatches` re-read is empty — three conditions because the
mismatch detector alone `continue`s past a destination that does not exist, so
a copy that never landed reads as a clean bill. Then `resolve_skills` must
answer `resolved` for every id. Only then is `skill_overrides` written, at the
INSTANCE tier through `PersonaInstanceStore.update_profile` — never
`persona.skills`, which would reconfigure every other instance of that persona.

**Install runs BEFORE resolve, which inverts the order D5 lists them in.** A
canonical skill's resolvable copy IS the installed one, so resolving first would
refuse `skill_unresolved: missing` on a fresh machine for a skill the next line
would have installed.

**This is the first place the repo↔installed hash is a GATE rather than a
report.** `profile_readiness` files a mismatch as a severity-15 row and
`prompt_observability` as a HUD flag; the launcher's sync control is a button.
Nothing refused, which is how the 2026-08-24 incident handed a running agent a
14457-byte copy of a 14906-byte skill. A verb that ASSIGNS a skill is the one
place where "the copy is stale" has an answer that is not a warning.

**The `None -> []` collapse in `persona instance update-profile` is fixed in the
same slice.** `_cmd_persona_instance_update_profile` passed
`skills=list(getattr(args, "skills", None) or [])`, so an omitted `--skill`
reached the store as an empty LIST and the store's correct
`if skills is not None or clear_skills:` contract then wrote
`skill_overrides = []`: a `--display-name`-only call silently cleared every
skill override on that instance. The store was never wrong — the collapse was in
the layer whose job is to translate absent into absent.

**`correlation_id` rides the create and echoes on its ack** (`agent_create` reads
`params["correlation_id"]`, threads it into the placement write and copies it onto the result), so
one gesture's create is joinable with its patches. Since S8b (`d107d132e0`) the RETIRE reads and
threads the SAME normalisation, and since S8b-b (2026-08-27) BOTH argv doors onto it publish the
flag, so a gesture's create half and delete half share one correlation space on the degraded lane
as well as the RPC one — 06's inverse section has the thread. Nothing else on this lane mints or
rewrites the token: it is the caller's, end to end.

**The create's cost is now attributed.** `agent_runtime/agents/agent_create_phases.py` splits the single
`phases.instance_ms` into named spans as an INFO log receipt rather than new wire fields — `phases`
rides the RPC result and a launcher parser reads it, so nothing there was touched (`:14-21`). It
inherits the same honesty rules with one addition: **accumulate, never overwrite** (`:34-36`). The
nesting is deliberate and encoded in `PHASE_ORDER`: `create_patch_ms` ⊃ `wire_row_ms` ⊃
{`permission_options_ms`, `chat_lane_scope_ms`, `tool_visibility_ms`} — summing the printed keys
over-counts, and that is the correct trade (`:40-52`). Instrumentation is free when nobody records
— one `ContextVar` read, and only `perform_agent_create` installs a recorder.

**The verdict the split produced is not the suspect it opened with.** Measured in a hermetic home
with the `check_fn` cache holed: an
unwarmed create bills `instance_ms` 2,781 ms, of which `chat_lane_scope_ms` alone is **2,421** —
`apply_chat_lane_tool_scope`, not `resolve_tool_visibility`, which measures **0** because the scope
application already filled every shared cache it would have reached. The same create after
`warm_persona_memos` bills 281 ms with `chat_lane_scope_ms` at 15 and zero probe rounds; the
neighbouring-memo-key suspicion is ACQUITTED at HEAD. No test asserts a millisecond; the gate is the
counted mechanism — the registry's probe-round counter (`tools/registry.py`).

## Invariants

1. **One id for the turn, minted by its sender**, equal at every hop. Nothing re-mints it; nothing joins on time.
2. **The profile declaration is the sole MCP admission authority.** Role names neither narrow nor
   widen it. **`unbounded` never crosses the declared set**, and the scope applies after permission-mode resolution.
3. **A config fault narrows** — permission default and envelope grants alike — and every
   harness-wide posture knob reads the ROOT config, never the active profile's.
4. **The MCP admission line and the capability block stay two voices** — two budgets, two
   independent failure modes.
5. **The volatile tail is budgeted per contributor**; a shortfall is stated in band AND as a row.

## Open rows

- **Chat-lane context, memory and affordance gaps** — core-context/profile-memory knobs with no
  operator surface, no shell hooks, no slash commands, no attachment *input*, no per-turn worktree
  isolation, skill surface filter → [plan](planned/chat-lane-context-and-memory-gaps.md).

## Supersedes

`planned/agent-placement-verb.md` — **deleted 2026-08-27 by the S10 fold-in
commit** (sha `1295212f2e`, in the history folded before the 2026-09-15 `main`, so not
reachable from `main` or any remote ref). Its chat-lane half is §9 above: the third phase, its two gates,
the order they actually run in, and the `None -> []` `update-profile` fix.

The rest are archived under [`archive/2026-08-22-pre-consolidation/`](archive/2026-08-22-pre-consolidation/),
superseded for the chat-turn lane by this document.

| archived doc | disposition |
| --- | --- |
| `mission-chat-turn-context.md` | §7 (tail roster, budgets, HUD field contract) |
| `mission-chat-mcp-admission.md` | §5. **Its role-lane language (`qa` at R1, `qa`+`dev` from the 2026-07-29 R4 widening) is STALE** — S64/S66 removed role admission entirely |
| `mission-chat-terminal-envelope-grants.md` | §6 |
| `UNBOUNDED_DEFAULT_PLAN_2026-08-09.md` | shipped; §4 is the as-built |
| `mission-chat-lane-gap-audit.md` | G3/G4/G5/G5b/G6/G7/G10 landed; G1/G2/G9/G11/G12/G13 resolved *for the default posture* by the unbounded ruling (§4); remainder → `planned/chat-lane-context-and-memory-gaps.md` |
| `chat-session-presence-authority.md` | §8 |
| `turn-durability-design.md`, `run-budget-accounting.md` | §7 |
| `send-policy-decisions-2026-08-09.md` | T5 shipped (§3); T2 and T7 are recorded decisions **not** to build (T7's registry census — 62 core tools / 93,075 bytes vs 34 deferrable / 32,182, 74% core — is that date's number; the decision, no chat-lane schema budget because deferral is maxed and the only other lever was the removed tool restriction, does not rest on it) |
| `AGENT_CREATE_ONE_CALL_PLAN_2026-08-16.md`, `UNIFIED_AGENT_CREATE_CALL_PLAN_2026-08-16.md` | both shipped on the hermes side; §9 |
| `PROVIDER_LOGIN_FIRST_CLASS_PLAN_2026-08-16.md` | PL-1 (`_provider_visibility_catalog` in `hermes_cli/harness.py`) and PL-2 (`agent_runtime/providers/auth_noninteractive.py`) shipped; PL-3/4/5/6 are launcher-repo work, not tracked here |
| `PERSONA_PROFILE_BINDING_AUTHORITY_PLAN_2026-08-16.md` | B-1 shipped; remainder → `planned/persona-binding-env-authority.md` |
| `eager-tool-discovery-audit-2026-08-09.md` | Fix B and Fix C shipped same-night; the lazy-builtin-discovery half is a startup-perf item, not a chat-lane one |

## Opt-in follow-up drafts

A draft is upstream's next-prompt prediction (`agent/prompt_suggestion.py::predict`): one text-only request
on the chat's own model, with the finished turn's system prompt, tools and transcript, so it reads the turn's
warm prompt cache (row `RT-PKG-FORK-JOBS-UPSTREAM-V1-NOW-DOES-ARE-BUILT-ON-UPSTREAMS`, owner 2026-12-19).
Upstream's own `capture_after_turn` skips persona-chat turns (platform `tool`), so the Eternia Harness plugin's
`post_llm_call` hook keeps a watched chat's turn with upstream's `capture_turn`
(`agent_runtime/console/drafts/turn_captures.py`). There is no separate model route and no context window.
`plugins.entries.eternia-harness.settings.console_suggestions_mode` defaults to off.

The service binds the head home for its settings and chat reads and never starts a persona to make a draft.
The native owner/session reader decides eligibility: active root leases, uncommitted latest input, structured
clarification and synthetic delivery origins are ineligible, and its bounded native revision fences a result.
A draft is offered only for the turn that was kept; a newer turn or a turn nobody watched gives no draft.
