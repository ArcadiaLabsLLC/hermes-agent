# 03 — Transport and Wire

How a shape leaves this process. The runtime speaks four transports — an argv
lane, a JSON-RPC method lane, an op lane carrying a push subscription, and MCP —
and one warm serve process answers all of them. This is the current,
code-verified contract for each: the frames, how a consumer negotiates what it
can fold, and which parts of the wire are pinned byte-for-byte across the repo
boundary. The old goal/task mission lane remains removed.

## Retired: the profile-scoped conversation methods

`runtime.conversation.*` (a conversation scoped to a profile rather than an agent, with its own turn
path, model answer and approval mode) is retired (`RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT`,
owner 2026-11-21 "yea retire the old path"): every chat with an agent is an operator chat
(`runtime.operator.conversation.*`, `runtime.chat.message`) on the one engine, and no Eternia screen
called them. The methods are gone from the manifest, as is `runtime.discussion.run.start_group`, and a
Work `conversation` reference of kind `native` is refused `invalid`.

What those conversations left is no longer adopted, imported or moved (no-legacy rule, 2026-12-10): the
route adoption, the group adoption, the compare import and the `conversation chat-folder migrate` verb
are deleted, and a retired conversation's routes and transcripts stay where they were, unread.

`agent_runtime/discussions/rpc.py` exposes the same discussion service to both
consumers. Non-spatial room admission uses explicit workspace and persona-instance
identities; spatial placement remains separate.

## Lean, scoped lists and their detail calls

The read-tier methods in `agent_runtime/serve/rpc/serve_rpc/` (`agent_reads.py`, `chat_reads.py`, `prompt_reads.py`,
`list_watch.py` and `workspace_reads.py`, over the shared `read_frames.py`) ask the owning feature for
each screen's facts. They share the frame's row builders and never import `agent_runtime.snapshot`.
The manifest lists accepted parameters. A bad parameter returns `invalid_params`, an unknown
detail id returns `not_found` (4001), and a failed read returns `handler_failed` with only `error_class`.
The table gives each method's default scope. The five most recent rule for unscoped agent instances,
boards and chats does not apply to workspace inventories (owner 2026-12-15).

**Revision 12** adds these facts to method results only. The snapshot and parity envelope stay unchanged.

- Both profile lists carry `gateway_running`, a boolean from `gateway.status.resolve_gateway_liveness`.
  Hermes checks each home once per call, including profiles served by a multiplexer. Unbound personas
  inherit the current home. A missing named profile reports false. Readiness and placements are independent.
- Read `runtime.workspace.list` once per install with no arguments for the full inventory, including
  archived and unassigned workspaces. `scope` echoes `{kind: "install" | "realm", realm_id, limit}`,
  with null for omitted parameters. A realm selects only direct members. Only an explicit integer
  `limit` (1–200) truncates the matching rows, newest activity first, null last, descending id on ties.
  `complete` is true when every **matching** row was returned, even at an exact limit or for an empty realm.
  Only a complete install scope establishes absence across the install. `active_workspace_id` always
  names the install selection, even when outside the returned rows.
- Realm and workspace list and detail rows carry `actions` keyed by verb. An accepted action returns
  `{allowed: true, reason: null}`, including idempotent repeats. A refusal returns `allowed: false`
  and the write's `error.data` fields. Realm `archive` checks `realm_server_bound` (`server_id`),
  `realm_is_active`, `realm_is_default` and `realm_not_empty` (live `workspace_ids`), in that order
  (`realm_manage.py::_archive_refusal`). Realm `unarchive` and workspace `archive` are allowed.
  Workspace `unarchive` refuses `realm_archived` when restoring into an archived realm.
- For a move to a different realm, first read the destination's `move_workspace_in` (`realm_archived`),
  then the workspace's `move_realm` for leaving its sources (`workspace_archived`, `realm_default_workspace`,
  or `workspace_move_confirm_required` with `owner_realm_id` and `owner_realm_name`). The source decision
  assumes no confirmation or credential. These are local preconditions at read time. The write rechecks
  the actual target, source membership, confirmation and publish authorization under the assignment lock
  (`workspace_manage.py::move_workspace_realm`). Paired-device and server permissions still apply.

| method (params) | result | builder |
|---|---|---|
| `runtime.persona.instance.list` (`workspace_id?` or `realm_id?`) | `{persona_instances: [{persona_instance_id, persona_id, display_name, state, effective_model, character_assignment, workspace_id, updated_at}]}`: the workspace's agents, the frame's order; by `realm_id`, the agents of that realm's workspaces (unknown realm: `not_found`); unscoped, the 5 most recently updated. `character_assignment` is the portrait/character block the frame row carries | `persona_assignments/roster.py::read_persona_instance_list` |
| `runtime.persona.instance.detail` (`instance_id`) | the tool detail, directory fields and settings, plus `persona_instance`: the frame's full row (null for a stored instance the roster does not offer); a miss is `{found: false, instance_id}` | `persona_assignments/detail.py::persona_instance_detail_for_id` |
| `runtime.persona.instance.steering` (`workspace_id`) | `{workspace_id, complete, reason?, steering: [{persona_instance_id, parents: [{persona_instance_id, flow_graph_id}], steers}]}`: the workspace's agents, the frame's order; each one's `steered_by` in fan-in order by canonical id (a record that named only `spawned_by` reads it here, the fallback Hermes'), the saved flow chart that set each edge (`flow_graph_id`, null when none), and the agents it steers in that workspace | `persona_assignments/roster.py::read_persona_instance_steering` |
| `runtime.persona.list` | `{agents: [{persona_id, display_name, profile_readiness, home_agent, gateway_running, placements}], available_personas: [{persona_id, display_name, profile_readiness, gateway_running, placements}], unlisted_instances}`: the runtime personas (readiness under the demand rule) and the profile templates. Where each is placed, ids only: `placements: [{persona_instance_id, workspace_id}]` names every offered instance of that profile by its canonical id (the identity map's), `workspace_id` null when placed nowhere; `unlisted_instances: [{persona_instance_id, persona_id, workspace_id}]` the offered instances whose profile neither list names. The workspace is a placement record, never part of an agent's address. An instance's row is `runtime.persona.instance.list`'s. Admits new local profiles first, at most once per discovery window, as a frame build does | `persona_templates/listing.py::read_persona_list` |
| `runtime.persona.get` (`persona_id`) | `{persona}`: the frame's `agents` row (missing skills, MCP servers, tool scalars), or a profile template's `available_personas` row | `persona_templates/listing.py::read_persona_template` |
| `runtime.workspace.list` (`realm_id?`, `limit?`) | `{workspaces: [{id, name, realm_id, archived, last_activity_at, agents, isolation, repo_slots, actions}], active_workspace_id, scope, complete}`: the realm's workspaces (archived included), most recently used first; unscoped, every workspace (unknown realm: `not_found`) | `workspace_lists.py::read_workspace_list` |
| `runtime.workspace.get` (`workspace_id`) | `{workspace}`: the frame's workspace row plus `actions` | `workspace_lists.py::read_workspace` |
| `runtime.realm.list` (`limit?`) | `{realms: [{id, name, archived, default_workspace_id, slug, server_id, workspaces, sync, actions}], active_realm_id, default_realm_id}` (archived included), most recently updated first | `workspace_lists.py::read_realm_list` |
| `runtime.lists.subscribe` (`watch?`, `client_scope?`) | `{subscribed}`, then pushes `runtime.lists.changed {kind, ...}` when a list moves: `workspaces {workspace_id, realm_id?, change}`, `realms {realm_id, change}`, `agents {persona_instance_id, workspace_ids}`, `chats {persona_instance_id, session_id, change}` (`created`, `deleted`, `archived`, `unarchived`, `renamed`, `titled`; every change but `created` is read off the event log, so a command-line process's change is heard too); `missions {install_id, workspace_id}` (revision 15). Re-read only that list. A `chats` or `missions` notice reaches only connections whose account (a paired device's bound one) may read that chat (`serve_workspace_subscriptions.watch_as_account`). `watch: false` stops it | `serve/list_changes.py` |
| `runtime.prompt_observability.revision` (`instance_id`) | `{revision: {persona_instance_id, session_id, context_id, system_prompt_hash, revision}}`: moves when the agent's chat finishes a turn or its stored system prompt changes; re-read `runtime.prompt_observability.agent` then | `prompt_observability/revision.py` |
| `runtime.work.dispatches.settled` (`persona_instance_id?`, `since_revision?`) | `{rows: [{dispatch_id, persona_instance_id, session_id, state, notify_operator, completed_at}], revision}`: the sender's settled agent requests newest first (unscoped, the 5 newest); `since_revision` answers only those after it. Tier console | `running_work/settled_dispatches.py` |
| `runtime.realm.get` (`realm_id`) | `{realm}` with `actions` and `rekeyed_from` null for server realms and remote callers | `workspace_lists.py::read_realm` |
| `runtime.realm.agent_rekeys.resolve` (`realm_id`, `persona_instance_ids`, `client_scope?`) | Read 1-200 prior placements on this install using their original realm ID. `results` preserves request order and duplicates. Each row has `requested_id` and `status`. Only `rekeyed` adds `realm_id_was`, `realm_id`, `persona_instance_id_was`, `persona_instance_id` and the completion time `at`. The destination is a distinct agent with its own chats. Prefer a restored `original_live`. Never redirect on `unchanged`, `pending`, `ambiguous` or refusal. A remote read requires the live paired account and install bound on fresh adoption. Unattributed history stays local to the operator. A hidden or unknown resource refuses the entire batch with `not_found`. | `realm_rekey_journal.py::resolve_agent_rekeys` |
| `runtime.board.list` (`workspace_id?`) | `{boards: [{board_id, workspace_id, title, revision, updated_at, orphaned}], boards_unreadable}`: the workspace's boards; unscoped, the 5 most recently updated | `board/summary.py::read_board_list` |
| `runtime.board.get` (`board_id`) | `{board}`: the frame's board row (columns, at most 500 masked card rows, flags) | `board/summary.py::read_board` |
| `runtime.persona.chat.list` (`persona_instance_id?`, `client_scope?`) | `{chats: [{session_id, persona_instance_id, title, state, updated_at, clarify_token, holder_retired}]}`, newest first: the agent's chats under the frame's bound (recent ones, every live one pinned); unscoped, the 5 most recent of every agent's. `clarify_token` names a waiting question; `holder_retired` says the copy that held the chat was retired. Whether a remembered chat is still stored is its own `runtime.operator.conversation.read` (`session_not_found` once deleted). One chat's turns: `runtime.persona.chat.history`; one agent's whole paged list: `runtime.operator.conversation.list`. Its rows (the account chat list Eternia keeps) carry the same `clarify_token` from the same ticket read, beside `runtime_state`; both creates (`runtime.agent.conversation.create`, `open_chat` with `new_session`) answer `chat_row`, the new chat's row exactly as that list shows the asker (`None` without `install_id` and `client_scope`). An account (a paired device's checked one) lists only its own and untagged chats | `persona_chat_history/chat_list.py::read_persona_chat_list` |
| `runtime.persona.chat.get` (`session_id`, `client_scope?`) | `{chat: {session_id, persona_instance_id, title, state, updated_at, clarify_token, holder_retired, persona_id, workspace_id}}`: one chat by its id alone, its list row plus the agent and workspace that hold it (`workspace_id` null for a retired or unplaced holder); `session_not_found` (4001) when no chat has that id or the asking account may not open it, answered alike | `persona_chat_history/chat_list.py::read_persona_chat` |
| `runtime.persona.chat.trace` (`persona_instance_id`, `client_scope?`) | `{trace: {persona_instance_id, persona_id, session_id, entries}}`: the frame's `persona_chat_trace` row for that agent's chat (its recent turns' tool and progress entries, paged by turn); an agent with none yet answers `entries: []`; an id the roster does not offer is `not_found`; another account's chat is refused 4090 `conversation_owner_changed` | `persona_chat_history/trace.py::read_persona_chat_trace` |
| `runtime.operator.channel.list` | `{channels: [{channel_id, persona_instance_id, persona_id, session_id, display_name, state, conversation_status}]}`, the frame's order (one per agent, so unscoped) | `operator_channels/listing.py::read_operator_channel_list` |
| `runtime.operator.channel.get` (`channel_id`) | `{channel}`: the frame's channel row (conversation titles only, trace, warnings) | `operator_channels/listing.py::read_operator_channel` |
| `runtime.persona.instance.resolve` (`persona_instance_ids`, 1-200) | `{canonical: {id: canonical_id}}`: each id looked up in the frame's `identity_map`, itself when it has no alias | `persona_assignments/identity_lookup.py::resolve_persona_instance_ids` |
| `runtime.skills.installed.list` | `{skills: [{name, category, description, source_kind, loadable}]}` by name: every installed skill, every skill root (install-wide and not ordered by recency, so unscoped; the catalog's cap of 160); `tests/agent_runtime/test_installed_skills_reads.py` pins each row to the `available_skills` an agent's `available_skills_ref` resolves to | `prompt_observability/installed_skills.py::read_installed_skill_list` |
| `runtime.skills.installed.get` (`skill`) | `{skill}`: the catalog row an agent's `available_skills` carries for that skill (no agent asked, so `status: available`, `load_state: catalog_only`) | `prompt_observability/installed_skills.py::read_installed_skill` |

A workspace's own skills (`agent_runtime/serve/rpc/serve_rpc/skill_grants.py`, the `skills` feature's door
`agent_runtime.skills`): `runtime.workspace.skills.list` (`workspace_id`, read tier) answers
`{workspace_id, realm_id, skills}`; `runtime.workspace.skills.add` (`workspace_id`, `skill`, optional
`credential`) answers that plus `{added}`; `runtime.workspace.skills.remove` (`workspace_id`, `skill`, optional
`credential`) answers it plus `{removed}`. Neither write touches the workspace's realm's skills folder: no realm
grants its skills (RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES). A workspace in a realm changes only
for someone who may publish that realm (the realms door's `may_publish`; `credential` is the realm verbs'
brokered object, which a server realm needs), else `publish_right_required` (4090) with the realm's own refusal
code in `error.data.detail`; a workspace in no realm is this machine's own and is not checked
(RT-PKG-A-WORKSPACES-SKILLS-CHANGE-ONLY-FOR-SOMEONE-WHO-MAY-PUBLISH-ITS-REALM). Add refuses a pointer whose skill
is not where it points, `skill_not_found` (4001). Other refusals carry `error.data.reason`: `invalid_request`,
`workspace_not_found` or `realm_not_found` (4001).

At revision 14, the realm skill methods use the verified scope below. Read-tier
`runtime.realm.skills.list` returns `realm_id, cloned, skills`. Each pointer includes
`pointer, skill, source, description, changed`. An uncloned folder returns `cloned:false`.
Console-tier `runtime.realm.skills.share` previews a local pointer and returns the affected agent
and workspace counts with `share_revision`. Execute with `dry_run:false, expected_share_revision`.
It answers `{old, new, agents_repointed, workspaces_repointed}` (`old` and `new` pointer rows). The move is an
uncommitted change in the realm's clone; the realm's next `runtime.realm.sync.publish` commits it. Refusals
(nothing moved) carry `error.data.reason`: `invalid_request` (not a local pointer), `realm_not_found` or
`skill_not_found` (4001), `realm_not_cloned`, `skill_stays_local` (the share check's code in
`error.data.detail`: `shipped_with_hermes` or `package_refused`) or `skill_name_taken` (the realm's folder
already holds that name; these three 4090).

## Agent Flow at RPC revision 18

The console uses the existing three calls. They accept `client_scope` and check the workspace grants of
the owner and bound agents. A scoped reader needs pull access and a writer needs publish access.
An unscoped machine owner retains operator access. A denied get or save returns `scope_denied`.
Lists omit inaccessible charts before applying the limit.

- `runtime.flow.get` takes `graph_id`. A hit includes `graph_id`, `owner_instance_id`, `doc`, `updated_at`
  and `revision` alongside `found: true`. A miss returns `found: false` and `graph_id`.
- `runtime.flow.list` returns `flow_charts` in descending update order. Each row has the same identifiers,
  timestamp and revision. With `instance_id` it lists every chart owned by or binding that agent.
  Without it the call returns the five most recent readable charts.
- `runtime.flow.apply` takes `graph` as an object or JSON text, required `expected_revision` and optional
  `request_id`. Send null only to create. Send the positive integer from the last read to replace.
  A stored chart without a revision starts at 1. Every save and realm adoption increments the local
  revision, including a layout edit. A stale request returns conflict 4090 with `stale_revision` and
  `current_revision` (null if absent). Re-read before editing again. There is no `dry_run` parameter.

After a lost reply, repeat the same request with the same key. The installation keeps an account-scoped
receipt containing the digest of the document and precondition and the original outcome. A retry returns
that outcome even after a later save, subject to current access. Changed intent returns `idempotency_conflict`.
A process interrupted between reservation and completion leaves `apply_incomplete`. Inspect the chart and
steering before issuing a fresh request. The journal stays local when a realm is published or rekeyed.

The report includes the committed `revision`. Inspect `failed_count` even after a successful save.
Failed `reconciled` rows carry `reason` (including `cycle`, `self_steering`, `unknown_instance` and
`steering_failed`). An ignored edge reports `unbound_source` or `non_owner_blueprint`. Only the
owner's outbound edges change steering. An agent may participate in three or more charts.

A connection watching `runtime.lists.subscribe` receives `flow_graph.changed` with `graph_id`,
`owner_instance_id` and `revision` when it can still read the chart. Re-read after reconnecting.
A refused save and an exact replay emit nothing. The workspace steering read returns `complete`.
Treat missing relationships as unknown when `reason` is `instance_scan_partial` or `instance_scan_unavailable`.
Either condition also blocks removal of prior bindings.

## Events after a durable cursor

`agent_runtime/serve/rpc/serve_rpc/events_after.py` registers `runtime.events.after` (read tier), the
launcher webhook source's replay: `{cursor?, types?, limit?}` →
`{events: [{event_id, type, at, payload}], next_cursor, at_tail, refused?}`. The event log is the
journal (`agent_runtime/store/event_cursor.py`): a cursor is `<journal_id>:<logical offset>`, the id
minted once into `events_journal.json`; a page scans at most `limit` (200, max 500) matches and
4 MiB, and `next_cursor` passes every byte scanned. Kinds are a closed allow-list
(`lens.episode.changed`, `lens.receipt.changed`, `persona_chat.turn_ended`) and each payload is
projected onto its contract's declared fields. No cursor answers the tail; a cursor from another
journal, past the tail or below `resume_floor_offset` is a `refused` result naming the cursor to
move to (`journal_mismatch` / `cursor_ahead_of_journal` → `tail_cursor`, `journal_truncated` →
`floor_cursor` + `lost_bytes`, `journal_unreadable`), and a refused page's `next_cursor` is the one
sent. A newline-terminated line that will not decode is passed, not stalled on: the page advances and
names it in `skipped: [{reason: journal_line_unreadable, from_cursor, to_cursor, bytes}]`; only a torn
tail (no newline yet) ends a page for the next read to take whole. Plan: [launcher-event-cursor](planned/launcher-event-cursor-2026-10-28.md).

## Discussion presentation and change notifications

The dispatcher binds the authenticated principal. Every private record belongs
to one canonical Eternia account digest. A local console can assert that digest.
Pairing or a computer grant binds remote calls. An active local workspace needs
console authority. A server realm also requires live project membership and the
matching account. Archived workspaces remain readable to an authorized owner.
Writes there return `workspace_archived`. An inaccessible workspace looks missing.
An inaccessible run or definition looks missing within the caller’s workspace.
At the next turn boundary the worker checks the stored owner's permission and
requests a hosted stop on revocation. See
`agent_runtime/discussions/definition_rpc.py::workspace_access` and
`agent_runtime/discussions/native.py::NativeTurns._execute`.

The first open of a v1 development database discards discussion definitions,
runs, edit receipts, claims, member links and commands. Each lost count is logged.
The cutover in `agent_runtime/discussions/run_schema.py::initialize_runs` builds
schema 2 under one immediate transaction in `state.db`. The run marker also
advances to 5 to fence pinned clients. Future versions refuse to open. No owner
is inferred. SessionDB, hosted rooms and native execution receipts survive.
New run identities use a distinct namespace so an old start key cannot attach
to an orphaned hosted room.

Every table and preset mutation takes `expect_revision` and `idempotency_key`.
Creation uses revision zero. Loading a preset also checks `expect_preset_revision`.
Retry a lost reply with identical parameters. After authorization the original
answer is replayed. Changed intent yields `idempotency_conflict`. A stale fresh
write yields `stale_revision` with `current_revision`. Deletes return `deleted`
with `kind`, `workspace_id`, `definition_id` and the committed `revision`.
Branch on `error.data.reason` and, where supplied, `field`. See
`agent_runtime/discussions/definition_store.py::DefinitionStore.edit` and
`agent_runtime/discussions/run_values.py::discussion_refusal`.

The subscription baseline and each definition list carry `definition_seq`.
Subscribe before loading. Refresh both lists on reconnect or a sequence gap.
A committed definition change emits `runtime.discussion.changed` with the
same target fields as a delete, a boolean `deleted` and the new sequence.
Delivery checks the account and workspace again. The committed journal also
supplies changes to other serve processes. See
`agent_runtime/discussions/rpc.py::subscription`.

Read `run.member_models` for current facts and `run_revision`. Send that
revision as `expect_revision` on `run.member_model`, with an idempotency key
and either `model_id` (optional `save_default`) or `reasoning_effort`.
The chat picker and its capability levels govern selection. A session choice
has one session writer. A saved default atomically records the default and a
fingerprint retiring just the reviewed model override in the agent record.
The session's independent effort survives. A later explicit pick wins.
The model claim and completion each use a full-sync journal transaction.
The command receipt records `done` or `unknown`. A failure across the write
boundary leaves the key reserved. Read the exact receipt and refresh facts.
An uncertain change blocks additional edits while stop and end remain available.
See `agent_runtime/discussions/member_models.py::member_models` and
`agent_runtime/chats/console/operator_session_models.py::select_member_model`.

`runtime.discussion.run.list` reads one account, optionally narrowed by `workspace_id`.
A scoped principal sees only its own rows. An unscoped machine operator can
read across owners and stop a run. An unknown or unauthorized selector yields
an empty page. Supply `limit` from 1 to 100 (default 50) and
send the prior `next_cursor` as `after` until null. An invalid cursor requires a
fresh first page. The snapshot excludes later admissions, including backdated ones.
Rows carry workspace id and name, run id, table id, topic, creation time, phase,
revision and the room watermark. See `agent_runtime/discussions/run_store.py::RunStore.list`.

`runtime.discussion.roster` takes `workspace_id` and `purpose` (room or table).
Each offer identifies an installation and instance. Its availability is for joining.
An independent room can include an offline profile or an agent at another table.
Readiness controls taking a turn. A table additionally requires effective placement,
readiness and an unclaimed seat. Seat and role are null until assigned. A joined member
has a seat and a moderator or participant role. Start checks the binding again.
See `agent_runtime/discussions/native_context.py::NativeContext.roster`.


`runtime.discussion.run.get` returns a run, its members, tasks, progress and one
transcript page. Member `display` has a stable `code` and canonical `label`.
Codes are `ready`, `finished`, `queued`, `working`, `listening`,
`waiting_input`, `uncertain`, `stopping`, `joining`, `removing`, `removed`,
`failed` and `unknown`. Task `display` uses the same vocabulary and includes
`pending`. The `progress` projection has `code`, `label`, `detail`,
`phase_label`, the working, active, waiting and failed member IDs, `round`
(one-based or null), and `round_limit`. Its current-topic evidence comes from
the durable log at its watermark, independent of the requested transcript page
and retained tasks. See `agent_runtime/discussions/room_display.py::room_display`
and `agent_runtime/discussions/hosted_room_history_pins.py::discussion_display_evidence`.

Supply `idempotency_key` on `runtime.discussion.run.get` for one exact
`command_result`. The run revision, authorized owner, latest 64 commands and
indexed result share one SQLite snapshot. The result carries `command_key`,
`operation`, `state`, `reason` and `run_revision`. A missing key returns
`not_recorded` with null operation and reason. Match the operation before
interpreting `pending`, `done`, `failed`, `cancelled_by_stop` or `unknown`.
Only a failure carries a reason. Completion proves command execution alone.
The transcript cursor and later run revisions cannot establish that outcome.
See `agent_runtime/discussions/run_store.py::RunStore.detail`.

`runtime.discussion.run.respond` journals the authenticated actor, task,
generation, native turn, approval request and choice. A matching replay reads
the existing result even after the card has expired. Changed intent conflicts
and a new key must match the current revision. Stop and end cancel pending
responses. Before touching the native queue, the dispatch winner commits
`unknown`. If the process loses the result it cannot replay the attempt or
infer success from a missing card. See
`agent_runtime/discussions/room_commands.py::RoomCommands._respond`.

Each detail task's `recovery_actions` contains only the offered operations.
An offer carries `operation` (`retry` or `abandon`), `label`, `task_id`,
`generation`, and `confirm: true`. Abandon also carries `native_id`. Commands
revalidate the exact attempt and require positive evidence the execution is
absent. A journal-confirmed terminal result is never offered for replay or
abandon. `runtime.discussion.run.active` returns a scoped summary with the same
member and progress facts, live task rows and no transcript or recovery
descriptors. Both reads fold evidence without persisting it.
See `agent_runtime/discussions/room_state.py::RoomState.presentation` and
`agent_runtime/discussions/executions.py::SessionExecution.recovery_actions`.

`runtime.discussion.subscribe` registers the connection for a workspace and
returns the current scoped run marks. It then emits `runtime.discussion.changed`
when the marks or attempt evidence change. The notification can repeat the same
`revision`, `phase` and `latest_seq` when only an attempt, a request or a
recovery offer changed. The existing hosted-room reconciliation loop observes
vanished workers even when their process cannot send a callback.
See `agent_runtime/discussions/service.py::DiscussionService.announce` and
`agent_runtime/discussions/service.py::DiscussionService._observe_attempt_changes`.


## Operator text admission

The method-lane manifest (`ready` / `hello_ok` / `version`, `rpc.limits`) carries
`operator_text: {max_length, unit}` from `agent_runtime/chat_turn/engine/operator_message.py`
(`operator_text_admission`): the length every operator-text door admits and the unit
it counts (`unicode_code_point`, Python `len`). A composer resolves its own limit
from that value and product entitlements and refuses before send; the server refusal
(`message_invalid`) stays final. No client copies the number.

`rpc.limits.files` (RT-MISSION-CHAT-MESSAGE-TAKES) is
`agent_runtime/chat_turn/engine/operator_files.py::files_limits()` = the native conversation lane's
`conversations/prompt.py::files_capability()` — `{max_count, max_file_bytes,
max_total_bytes, media_types}`, one owner of the number (D2.01). It bounds the `files`
param of `runtime.chat.message` below; the console reads it the way the native lane reads
`capabilities.files`.

## Operator model selection

The existing `runtime.operator.conversation.model.select` also accepts
`scope: "conversation", use_agent_default: true` with no `model_id`. It clears
only that session's model pin through the existing session-store owner; it does
not save an instance/profile default. Ordinary model picks still use
`scope: "conversation", model_id: <catalog id>`, and explicitly saving an agent
default still uses `scope: "agent_default"`. Model facts advertise
`can_reset_model_override` and report `model_is_default` so consumers can gate
the reset and confirm inheritance. The same ownership, console tier, idle-turn
and root-lease checks cover every selection. Managed installations may reset a
chat while default writes remain unavailable.

## Operator thinking capability facts

`runtime.operator.conversation.models` and full `model.select` answers carry
`facts.models[].reasoning_capabilities` per offered choice. Each uses the
provider wire shape below, resolved inside the agent's profile with the
choice's own model, endpoint and API mode. Compare top-level `read_revision`
only within a connection epoch and the same account and conversation. The
number is reserved before collection. After a selection, authorized readers
receive a `model_changed` chat notice on `runtime.lists.changed`. Refresh
the affected chat and discard earlier outstanding reads.

For a refused selection, `sign_in_required` means a known route is explicitly
unauthenticated with no saved pool entries. `login_expired` requires an
exhausted pool with a dead OAuth grant. `chosen_credential_unusable` keeps
precedence when another credential kind is benched. Unproven causes and stale
choices give `model_unavailable`. If the full answer exceeds the inspection
limit, `response_too_large` can follow a committed pick. Reconcile the exact
chat through `runtime.operator.conversation.model.facts` before another write.

`_chat_effective_model_payload` projects `reasoning_capabilities` for the same
profile-scoped provider/model cascade as the next turn. Both operator model
RPC reads carry it in `facts`; persona-instance summaries and model/provider/
API-mode patches carry the same value. It records provider, model, API mode,
supported/unsupported/unknown state, nullable exact levels, inherited default,
provider default, descriptions, source and unmapped provider levels.
Missing information stays missing; the legacy boolean is a compatibility
projection of supported nonempty levels.

Serving-catalog facts take precedence over reference metadata. Existing provider
hooks and native wire vocabularies remain the authorities. Already-fetched
Codex, Copilot and OpenRouter-shaped catalogs populate the existing reasoning
cache, scoped by profile, auth-owner revision, endpoint and secret fingerprints.
Inspection neither resolves credentials nor fetches/warms catalogs. Supported
native IDs are ordered by the existing effort ladder; new unmapped terms remain
inspectable and cannot be sent as invented choices. No Launcher model allowlist
or default is required. [Verification](../downstream/reasoning-capabilities-2026-10-12.md).

## Launcher generated-output invocation identity

`agent_runtime/chat_tools/app_functions/launcher_invocation.py` binds runtime-owned placement coordinates;
`LauncherLink.request` in `agent_runtime/chat_tools/app_functions/launcher_app_functions.py` stamps them
as `params._meta.invocation`, after stripping model-supplied metadata. For an operator turn the
invocation contains all six origin fields below and may also include `persona_instance_id` and
`profile`. Without verified execution evidence the operator invocation is omitted. Internal tool
context still knows the session. `params._meta.origin` remains the separate reach classification
`local` or `paired_device`.

`agent_runtime.chat_turn.operator_origin` binds `{install_id, client_scope, channel: "operator",
session_id, turn_id, turn_request_id}`. The session is the stable root. The journal key is the raw
request ID. A token such as `k_0` can describe both `k:0` and `k_0`, so neither it nor the transport
request ID identifies a reply. Send rejects a request ID that journal encoding would change.

- `_RunPhases._write_ahead` records only the executing install and verified account alongside the
  existing root, turn and request key. A successful write precedes `turn.start`. Deltas belong
  to that stream. The verified object travels as `origin` on start, on the visible bound output
  in `turn.end`, `chat.final` and buffered delivery, and on a matching projected replay.
- `_SettlePhases._commit_native` pins `native_assistant_message_id` to one stored reply. A tool step,
  a failed boundary, an unrelated prefix or ambiguous outputs cannot supply that pin.
  `persona_chat_history.messages._page_with_evidence` decorates only the matching row after
  paging on `runtime.persona.chat.history` and `runtime.operator.conversation.read`. It leaves
  curation, history revisions and cursors alone. A branch inherits no source placement.
- `runtime.operator.conversation.status` returns `read_revision`, `receipt_state` (accepted,
  settled or not_recorded) and `journal_state` (null without exact evidence). Only the exact
  admission and journal can supply `origin` and `reply_row_id`. An admitted or finished turn
  alone does not prove delivery. Status reads no transcript. Reader projections require
  current ownership, matching execution audience and install. They never infer the sender
  from a viewer or confer write authority through a share.

The wire lane itself (`agent_runtime/vocabulary/client_requests.py`) asks
`launcher.app_functions.list` ONCE per admitted connection: the catalog is
cached by sink and forgotten on the serve's one disconnect path
(`_on_connection_closed` → `forget_launcher_connection`) and on a
`runtime.client.capabilities` re-declaration, so a reconnect lists afresh. A
connection that closes with requests open has them failed at once with
`data.refusal: connection_closed`; nothing is resent on the next connection.
The Launcher's eight typed refusals and the confirmation outcome reach the model
through `agent_runtime/chat_tools/app_functions/launcher_app_function_answers.py` (one reading: `retry`
and `detail` per word, `confirmed: true|false` on a `confirm` entry), and a
session held at `read_only` blocks every entry the Launcher marks
`requires_confirmation` through the same `permission_options_for_chat`
chokepoint that blocks `READ_ONLY_BLOCKS`.

- `operator` uses the verified address above in `GPTPersonaRuntime._execute`.
- `discussion`: `discussions/app_functions.py` binds the admitted Launcher
  connection; `room_commands.py` activates a queued message's connection only
  after preceding work settles. `profile_turns.py` and `native.py` stamp the run
  and logical public task ID. Read/replay cannot retarget pending work. End and
  shutdown release connection references; source restarts do not replay effects.

The optional metadata is a reference, not generated content or another history.
Launcher persists it beside its existing document record and mounts its one
GenUI editor. Calls outside a bound invocation remain valid library operations.
`test_launcher_app_functions`, `test_native_app_functions`,
`test_discussion_app_functions` and `test_persona_runtime_fake` prove wire
provenance, native relay, logical task identity and operator context.

## Existing operator conversation attachment

`agent_runtime/serve/rpc/serve_rpc/operator_conversation.py` registers three exact-target
methods: `runtime.operator.conversation.read` at read tier, and `.message` and
`.stop` at console tier. All validate installation, workspace, instance and
existing session; none selects a default or creates a conversation worker.
Read projects SessionDB, the turn journal, admission receipts and clarify tickets.
Message calls the existing `perform_chat_turn`; Stop targets its exact admitted
execution. See [turn ownership](05-chat-turn-lane.md#existing-operator-conversations).
A settled turn's history row carries `turn_outcome` and its `executions[]` entry
`left_behind` — the same stored block, copied, absent when nothing was recorded
([what the turn left behind](05-chat-turn-lane.md#7-turn-durability-and-the-run-budget)).

## 1. The serve process model

`hermes harness serve --ndjson` is one warm process replacing the per-call CLI
spawns the Launcher bridge otherwise pays a ~3s import tax on
(hermes_cli/harness_parts/serve/__init__.py:1-7). Requests arrive as NDJSON, one frame
per line, and dispatch into the **existing** harness argparse tree unchanged:
`ArgvLane.dispatch` (hermes_cli/harness_parts/serve/argv_lane.py:231) builds a fresh parser per request
(`ArgvLane.parser`, hermes_cli/harness_parts/serve/argv_lane.py:216, over the tree the serve's entry
handed in: the `serve` trampoline's whole tree, the phone's two turn verbs) and calls the same `_cmd_*` handler the CLI
would, including the harness error-envelope contract — argv arrives verbatim as
the bridge already builds it, which keeps the per-call CLI fallback
byte-identical to the served path. **`ready` is a BOOT frame, not a request
frame** — classified as boot in the protocol block (`serve.py`) and emitted
exactly once per process, at its single emit site. What rides a REQUEST is `line` × N,
`exit` and `stderr` (`:31-37`), plus a typed `error` frame when argv parsing or
dispatch fails (`:1346`, `:1355`). Handlers `print()` directly and streaming
turns emit deltas live, so stdout/stderr are swapped once for contextvar-dispatching
proxies (`_LineFrameProxy`, `:706`), one write lock keeps frames atomic, and
writes from handler-spawned threads carry `"id": null`.

**A parse failure is raised from the parser and nowhere else** (RL-24,
2026-09-06). `argv_parse_failed` is a word the LAUNCHER acts on — its
stale-child fallback re-runs that argv on a fresh CLI, which is safe only
because the frame is supposed to mean "the parser refused this before a handler
was bound". Until this stage `parser.parse_args(argv)` and `func(args)` shared
one `SystemExit` path in the argv dispatch, so a handler calling `sys.exit()`
AFTER its effect landed reported the parser's word and had the effect replayed.
Three exits now, three frames, all on the request's own sink and all followed by
the usual `exit` frame with the same code:

| escape | frame | means |
| --- | --- | --- |
| `argv[0] != "harness"` | `error: argv_root_unsupported`, `root: <word>` | refused BEFORE a parser was built |
| `SystemExit` from `parse_args` | `error: argv_parse_failed` (unchanged bytes) | nothing ran; replay is safe |
| `SystemExit` from the handler | `error: handler_exit`, `code: <int>` | it ran; terminal for this attempt |

`HandlerExit` and `ArgvRootUnsupported` (`serve.py`) are `SystemExit`
subclasses, so every non-serve caller of `ArgvLane.dispatch` keeps the process
behaviour it had; the request loop orders their `except` arms above the generic
one. The root refusal is R-C11's runtime half: `hermes profile delete <p> --yes`
is a real CLI verb, this lane owns the harness parser only, and an argparse
`invalid choice` was indistinguishable from a stale child — so the launcher
replayed the identical argv the identical way, forever. A consumer that has
never heard of the two new words decodes them as it does today (an unknown
`error` kind is ignored and the `exit` frame settles the request); only
`argv_parse_failed` may be replayed.

**Chat turns AND long runs are marked at the argv boundary, and the mark is a
safety contract.** Two tuples, one derivation: `_CHAT_TURN_COMMANDS` is
`mission-chat message|steer` and `_LONG_RUN_COMMANDS` is
`characters turnaround|rows|auto` (both in `serve.py`, beside each other);
`_ArgvRequest.__init__` matches the argv tail against each and sets
`is_chat_turn` / `is_long_run`. The `ping` reply counts both (`_busy_frame`:
`chat_turns` and `long_runs`) because the Launcher supervisor must never recycle
serve while either is in flight, and a drain deadline expiring with
`held_by_chat_turns > 0` **or** `held_by_long_runs > 0` emits a NON-terminal
`drain_timeout`, keeps serving, and re-arms (`_drain_monitor`: the `expiry`
frame's `held_by_chat_turns` / `held_by_long_runs`, `"terminal": not
(chat_turn_ids or long_run_ids)`, and the keep-serving re-arm on the branch
below it; contract in the `drain` block of the module docstring).
Recording safety outranks restart latency.

Both counts are reported, never merged: `held_by_chat_turns` keeps its exact
name and meaning (the launcher decodes the sibling `chat_turns` off the `busy`
frame by name), and `held_by_long_runs` is additive beside it because the WAIT
differs — a chat turn ends in seconds, a `characters rows` batch may be fifteen
minutes from done. The long-run hold is only bounded because the generation is:
`agent_runtime/agents/characters/charsheet/pipeline.py::PROVIDER_TIMEOUT_SECONDS` puts a deadline on every
provider call, which is what stops one wedged image backend from holding a drain
open forever. A long run being a generation is also why a sandboxed
proof of this lane needs the draftsman seam: `HERMES_CHARSHEET_DRAFTSMAN=fake`
(RL-26, `agent_runtime/agents/characters/charsheet/fake_draftsman.py`) is the declared, default-off way a
SPAWNED serve runs `characters turnaround|rows|auto` to real, committed
revisions with no provider call, and every `characters` `--json` result it draws
says `"draftsman": "fake"`. Cancel semantics are unchanged — a RUNNING generation still
answers `cancel_denied`, and a running `harness stream` request is still the sole
exception to "running requests cannot be cancelled", cooperatively cancelled and
releasing its pool worker (`is_runtime_stream`, `:835`, used `:2952`).

**A standing subscription is not work, and the pump is silent about it**
(RL-13, 2026-09-05). `busy` carries five counts: `chat_turns`, `long_runs`,
`pending` (everything in flight — unchanged name, unchanged meaning), plus the
additive `subscriptions` (the `is_runtime_stream` subset) and `work`
(`pending − subscriptions`). The split exists because an attached launcher holds
TWO infinite `harness stream` requests for the life of the attachment, so
`pending` on an IDLE runtime is 2 and never 0 — measured on the live service,
which announced `{"event":"busy","chat_turns":0,"long_runs":0,"pending":2}`
every five seconds while doing nothing. `_liveness_pump` now emits (to stdout
AND `_broadcast_lanes`) only when `work > 0`; `ping` always answers with all
five, because a supervisor that ASKS needs to see the subscriptions it is
holding. `_report_quiet_requests` still receives the whole pending list and
does its own exclusion. Pinned in
`tests/agent_runtime/test_serve_request_silence.py` (DEFECT D).

**Two transports, one dispatcher.** `serve_loop` is transport-agnostic. One
serve per root owns a localhost socket, decided by an OS-held exclusive lock
(`agent_runtime/serve/socket/serve_socket/`); the loser runs stdio-only and says so on
`ready`. **A DEAD owner is not an owner** (R-L2, 2026-09-04). The identity
sidecar `serve_socket.owner.json` outlives its process — a killed serve never
gets to unlink it — so `SocketOwnerLock.acquire` proves the pid with
`liveness.pid_alive`, the same probe that classifies a registry row
`stale_dead_pid`, before believing the file. Proven gone → the lane is taken
and the block carries `took_over_from` plus the corpse's `owner_started_at`,
with one `serve_socket_owner_takeover` line on the service log; a probe that
cannot answer is never read as a takeover; a LIVE owner is refused exactly as
before. The OS lock is not the stale part — the kernel releases it when the
holder dies — so the only shape needing a retry is a held lock whose sidecar
names a corpse, and that retry is bounded at one. Measured cost of the missing
rule: a launcher respawn that did not await the old child's exit left the
replacement stdio-only for a whole session, and therefore with no LAN listener.

**A LEAVING owner is not a serving owner, and a contender waits for it**
(RS-3/RS-4, 2026-09-07). R-L2 with the pid ALIVE: a build-behind restart drained
the runtime, the replacement asked for the lock 14 s into that drain, and was
refused by a process whose listener had already closed. The order is not the
defect — `_finish_drain` in `hermes_cli/harness_parts/serve.py` releases the
socket lock and only then unregisters its row — but the release is the last act
of a shutdown that first waits out every in-flight request, so for that whole
window the holder is alive, holding, and finished. Two facts now let a contender
read that from outside the process. First, the drain ANNOUNCES itself:
`SocketOwnerLock.mark_draining` (`agent_runtime/serve/socket/serve_socket/`) stamps
`draining_at` on the owner sidecar as the first act of the drain, before the
listener closes, additively — the port an already-attached client is using stays
on the record. Second, the moment the registry stops advertising the runtime is
one line, `serve_instance_unregistered` (`reason` = `drain` | `drain_abandoned` |
`shutdown`), on the same service log as `serve_socket_owner_takeover`; the
drain's terminal frame is published BEFORE the teardown it accounts for, so
nothing used to date the row's removal. Given either proof — `draining_at`, or a
live owner with no `serve_instances/<pid>.json` — `SocketOwnerLock.acquire`
polls the lock every `SOCKET_LOCK_DRAIN_POLL_SECONDS` (250 ms) for at most
`SOCKET_LOCK_DRAIN_WAIT_SECONDS` (25 s, derived from the launcher's 20 s
`drainDeadline` in
`EterniaLauncher/lib/features/mission_control/data/mission_control_serve_session_io.dart`
plus margin, and named once so the two repos cannot drift) and takes the lane
when it frees: `acquired`, `took_over_from`, `waited_for_drain_ms`. An owner
that is alive and SERVING is refused on the first attempt without a poll, as
before; a wait that expires degrades exactly as before and carries the number.
Pinned by `tests/agent_runtime/test_serve_socket_drain_wait.py` (all four arms)
and `tests/hermes_cli/test_harness_serve_drain_order.py::test_drain_releases_the_lock_before_it_drops_the_row`.

The handshake is challenge-response and the SERVER speaks first —
`server_hello` carries a 64-hex nonce and `hello_contract: 3`, and the client
answers `HMAC-SHA256(key=<per-root token>, msg="v3|<the port it DIALLED>|<nonce>")`.
**The token never travels**: it is the HMAC key, never a field, so a captured
transcript is unreplayable. **The proof is bound to the port**, which is what
makes it un-RELAYABLE — a fresh nonce stops replay but not a live relay, and the
port is the one value each end takes from its own socket rather than from
anything the other one claims. `serve_socket.hello_proof` is the authority;
prose that disagrees with it has been wrong before (this file and two module
docstrings all said `msg=<nonce>` and contract 2 until 2026-08-27 — which costs a
client author an afternoon, because a proof over the wrong message is refused
`bad_proof`, byte-identical to holding a bad credential).
Only authentication failures (`bad_proof`, `hello_required`, `hello_malformed`)
charge the rate limiter; server-state reasons never do, because charging them
made a blocked window extend itself forever.

**Discovery reads rows, and rows only** (RL-16, 2026-09-05). Since the
end-reason sidecar joined `serve_instances/`, that directory holds two file
shapes — `<pid>.json` (the row) and `<pid>.ended.json` (why the runtime that
wore that pid ended). `listing.list_serve_instances` filters the suffix,
and it is the ONE scan every consumer on this lane is built on:
`resolve_socket_target` (hence `harness serve connect` and the launcher's
`local_serve_attach`), `prune_stale_serve_instances`, and `harness status`'s
`serves=<live>/<entries>`. A sidecar read as a row is a record with no pid, no
port and no identity baseline, which classifies `unknown` — the fail-safe
direction, and therefore a defect that reports nothing. **Nothing about the
sidecar is on the wire**: no frame carries it, no op returns it, `ops` and `rpc`
did not move, and the launcher reads the FILE beside the stale row it already
found. The record's shape and its closed vocabulary are in
`02-runtime-data-and-shapes.md`; which ending writes which word is in
`04-boot-and-lifecycle.md`.

### 1.1 The gateway listener — the same lane, bound beyond loopback

Since the remote gateway's Stage 1 a serve can open a SECOND listener. It is the
same `ServeSocketServer` class with three constructor arguments filled in, not a
second implementation, because the hardened parts of that class are exactly the
parts a copy would get wrong (the accept loop that announces its own death, the
pre-auth bound that counts peers who have proven nothing, the two limiters and
the rule that server-state refusals never charge the auth one). Config, under
the plugin manifest (`plugins.entries.eternia-harness.settings.*`, declared in
`plugins/eternia-harness/plugin.yaml`'s `config_schema`, read only by
`agent_runtime/store/harness_settings.py`): `remote_gateway_listen` (an IP literal;
`false` is off, and boolean `true` is REFUSED — an operator opening a LAN port
has to say which interface) and `remote_gateway_port` (0 = ephemeral; usually
pinned, because a firewall rule and a paired phone both need a number that
survives a restart). The legacy top-level `remote_gateway` keys are ignored.
The rest of this section uses `remote_gateway.listen` as shorthand. The gateway is off by default.

**Live changes** (capability `listen_reconcile`). Only the local console of the desktop
socket owner can use these methods.

| Call | Parameters | Answer |
|---|---|---|
| `runtime.gateway.listen.get` | none | Current snapshot, without retrying |
| `runtime.gateway.listen.set` | IP literal or `false` for `listen`. Optional `port` is 1–65535. Omitting it retains the stored port, including on disable. | Snapshot plus saved `listen`, `port` and `changed`. Even `changed: false` retries a failed apply. |
| `runtime.gateway.listen.subscribe` | none | Snapshot plus `subscribed: true`, then ordered `runtime.gateway.listen.changed` notifications with each new snapshot in `params` |

A snapshot identifies `install_id`, `boot_id` and an increasing `revision` within that boot.
Replace the baseline on reconnect. `desired` contains `listen` and `port` (null for automatic).
`effective` contains `state` (`listening`, `disabled` or `unavailable`), `host`, actual
`port`, `started_at` and `cert_fingerprint`. The four facts are null without a listener.
`reconciliation` contains `status` (`applied`, `pending` or `failed`) and nullable `reason`.
A local TLS listener alone cannot establish whether a particular device can reach this computer.

Invalid parameters give `invalid_request`. Storage can refuse with `config_managed`,
`config_unreadable` or `config_write_failed`. A missing owner gives `socket_unavailable`.
Late attempts are fenced with `draining` or `superseded`. Transport failures report
`address_in_use`, `address_unavailable`, `socket_unavailable`, `certificate_unavailable`
or `accept_start_failed`. On `accept_loop_exited` the owner withdraws the listener and
tries three times with increasing delays. After `recovery_exhausted` the next explicit
set starts a fresh budget. These transitions never invoke process recovery.

A port change keeps the current listener while its interface remains permitted. A narrower
or disjoint interface withdraws it before preparing the replacement. The owner verifies
the loaded TLS identity and waits for the accept loop before advertising the new endpoint.
The greeting, discovery file, `runtime.gateway.id` and peer announcements use that same
generation. An explicit empty endpoint list withdraws a peer's cached announcement while
preserving its paired trust record.

| | loopback lane | gateway lane |
|---|---|---|
| host / port | `127.0.0.1`, ephemeral | operator-chosen, usually fixed |
| link | plaintext | TLS, self-signed per-install cert, client PINS the fingerprint (R1) |
| credential | the per-root `serve_auth` token | a per-DEVICE token (`gateway/devices.json`) or a per-INSTALL secret (`gateway/peers.json`) |
| `connection.transport` | `socket` | `gateway` |
| caller kind | `local_console` | `device`, carrying its stored tier — or `peer`, carrying an allowlist |
| ops | every op minus `shutdown` | that, minus `drain` |
| argv lane | yes | **no** |

The device hello names `device_id` and proves
`HMAC-SHA256(key=sha256(device token), msg="gwv1|<port>|<device_id>|<nonce>")`
(`serve_gateway_auth.device_proof`). A hello naming `pairing_code` instead
redeems a short-TTL code minted by `harness gateway pair`, and is admitted as
the device it just created with the token riding that one `hello_ok` and never
again. Every credential failure on this lane — no id, unknown id, revoked row,
wrong proof, wrong code — collapses into ONE `bad_proof` rejection, so a peer
that has proven nothing cannot enumerate device ids by watching the reason
change. The one exception is said only AFTER a proof verifies: a `channel` credential (the owner's
own external gateway, [09](09-multi-device-runtime.md) § Channel credentials) is rejected
`external_access_off` while the namespace's external-access switch is off — not an auth failure,
so it charges nothing.

**Neither door accepts the other's credential**, in both directions: the root
token is refused on the gateway lane, a pairing code is refused on loopback.

**"Allow access" off refuses use, never reach** (row
`RT-ACCOUNT-ONLY-A-COMPUTER-WITH-ALLOW-ACCESS-OFF-STAYS-REACHABLE-BUT-LETS-NONE-OF-YOUR-DEVICES-USE-IT`).
One flag, `plugins.entries.eternia-harness.settings.remote_gateway_access` (absent = allowed; `false`
or any other value = off), written only by the local-console verb `runtime.gateway.access.set`
(`allow`: bool → `{access, changed, closed}`) and read on every call (`agent_runtime/devices/gateway_access.py`),
so it needs no respawn. While off, `authorize_call` refuses a `device` (either kind) or `peer` caller
`access_off` for every verb outside `ACCESS_OFF_ANSWERS` (`runtime.gateway.reverse.offer` / `.withdraw`,
`peer.ping`, `peer.announce`), and the `stream` subscribe op refuses it `access_off`; console kinds and a
`computer` caller are untouched. The hello is unchanged — admission, code redemption and the reverse-lane
park still run — and a device's or peer's `hello_ok` carries `access` (bool). A change closes every open
device, peer and channel connection on both listeners (a parked or attached reverse lane is not in a
listener's table and stays), so each says hello again and reads the new answer.
A confirmed denial closes device lanes on shared calls while preserving the calls.
If persistence cannot confirm a denial, the owner withdraws the gateway and blocks
remote use until a subsequent access write succeeds.
Acceptance: `tests/agent_runtime/test_serve_rpc_gateway_access_set.py`.

**One live row per account device** (RL-23, 2026-09-06). A redeem used to write
a row and revoke nothing, so a launcher re-pairing on a backoff left a live
credential per attempt — five rows on this machine for one Mac, fourteen on the
Mac for this one, every one of them able to open the door. A redeem whose
pending entry named an `account_device_id` now revokes every non-revoked row
carrying that same label IN THE SAME WRITE, stamping `revoked_reason:
"superseded"` and `superseded_by: <the new device id>` (both additive; absent on
every earlier row and on every hand-run `harness gateway revoke`, and absent
reads as "nobody said"). No reader ever observes two live rows for one device.
An UNLABELLED row supersedes nothing — `harness gateway pair` names no device,
because a phone has no id until it redeems, so treating the absent label as a
key would collapse every manually paired device into one. The far side's old
credential still verifies as a signature and its row is revoked, so the door
answers `device_revoked` — the honest word, and a different sentence from
`unknown_device`, though the WIRE still collapses both into one `bad_proof`.
`note_device_seen` and the verifier path are untouched.
`serve_gateway_auth.prune_revoked_devices` deletes revoked rows thirty days past
their `revoked_at` at serve boot, beside the two `serve_instances` prunes; a live
row is never a candidate at any age, and an unreadable `revoked_at` is kept.

**The argv lane is unreachable from a device**, and that refusal is what makes
the tier gate real rather than decorative: `authorize_call` gates the METHOD
lane, while `{"argv": ["harness", …]}` reaches the CLI dispatcher where no tier
declaration exists. Without it a `read`-tier device refused
`runtime.agent.retire` sends the same verb as argv and is obeyed. It is a
REFUSAL rather than a second gate because gating argv means deciding a tier for
every CLI verb in this repo and keeping that map correct forever — the
duplicated-authority shape this stack keeps retiring.

**The loopback lane is byte-identical whether or not the gateway lane is up**,
and that is asserted directly rather than inferred: two steady-state boots
compared field by field on `ready` and on a loopback client's `hello_ok`
(`tests/agent_runtime/test_serve_gateway_lane.py`).

A `gateway` block rides `ready` / `hello_ok` / `version` on the same "states its
own outcome" rule as `socket`, and since R-L1 (2026-09-04) it has **four**
outcomes rather than three, because "there is no listener" had four causes and
one word:

| outcome | means | carries |
|---|---|---|
| `listening` | the door is open | `host`, `port`, `started_at`, `cert_fingerprint` |
| `disabled` | `remote_gateway.listen` is off. The default | Stored port when present |
| `socket_unavailable` | **the config asked for a listener and the socket lane is why there is none** | `reason` (the `socket` block's own outcome, verbatim: `disabled` \| `lock_held_by` \| `error:<token>`), `pid`, `owner_started_at`, plus the `host`/`port` that were asked for |
| `error:<Type>` | the bind or the certificate failed | `host`, `port` |

Never absent, and the capability list (R-IP16) rides every one of them.
The session-owned listener projects the effective greeting. On a serve without
the desktop socket, `gateway_block_when_no_listener` reports `disabled` when
the setting is off and `socket_unavailable` when the setting asked for a listener.

**Why `socket_unavailable` had to exist.** The LAN listener is deliberately
coupled to the loopback lane — the serve that owns a root's socket is the serve
that opens that root's doors, or two serves bind one operator-chosen port and
the second loses that race too — so every way the socket lane fails is a boot
with no listener. Until R-L1 all of them said `disabled`, the word for "the
operator never asked", and on 2026-09-04 the launcher had *just* asked: it wrote
`remote_gateway.listen` correctly, respawned, the replacement lost the
socket-owner lock to a dead pid, and the greeting told it the feature was off.
The launcher rendered `unsupported` and the operator got a grey switch.
`socket_unavailable` also means the launcher's `unsupported` shrinks to its true
meaning — a runtime that predates this block.

Note that `socket_unavailable` can only ride `ready` and a stdio `version`
reply: in that state there is no loopback listener to greet on, so no `hello_ok`
exists to carry it. That is precisely why `ready` has to be complete.

**Operational note — the Windows firewall.** The port is operator-chosen, and on
Windows the first bind beyond loopback raises the Defender Firewall prompt
naming the PYTHON interpreter (not `hermes`), because the listener is a socket
in that process. Allowing it on Private networks is what a LAN pairing needs;
Public is the wrong answer and is what the dialog defaults to on some networks.
An operator who dismisses the prompt gets a listener that binds successfully and
is unreachable from every other machine — `ready` will say `listening` and be
telling the truth, which is why the firewall is named here rather than inferred
from a connection failure. A pinned `remote_gateway.port` is what makes a
`netsh advfirewall` rule writable in advance; an ephemeral port cannot have one.
**Undriven by any test in this repo.** It is driven from the product side
since S3-FW (2026-09-03): the launcher's host-firewall lane probes the rule,
escalates once, confirms it and retries (`EterniaLauncher/lib/core/services/host_firewall/`),
and the sentence this paragraph carried until 2026-09-06 — "and by nothing
else either" — is false. What is still honest is the Stage 1 gap in
[archive/remote-gateway.md](archive/remote-gateway.md): no test on THIS side
binds beyond loopback. The whole lane is drawn in
[09 — Multi-device runtime](09-multi-device-runtime.md).

### 1.2 The peer hello — the same door, a second kind of caller

Since the remote gateway's Stage 6 the gateway listener admits a second
credential: a paired INSTALL, not a paired device. `gateway/peers.json`, beside
`devices.json`, one row per edge — `{peer_install_id, display_name, endpoints,
cert_fingerprint, secret_verifier, approved_at, last_seen, revoked,
revoked_at}`.

The peer hello names `peer_install_id` — **the DIALER's own install id**, the
name it asks to be recognised under — and proves
`HMAC-SHA256(key=secret_verifier, msg="pwv1|<port>|<peer_install_id>|<nonce>")`
(`gateway_peers.peer_proof`). A hello naming `peer_code` instead redeems a
short-TTL code minted by `harness gateway peers pair` on the OTHER install, and
carries the joining install's own name, endpoints and fingerprint so the edge
can be dialled back; the minted secret rides that one `hello_ok` in a `peered`
block and never again.

**Both ends store `sha256(secret)` and key the HMAC with it directly.** That is
the difference from the device lane, where a phone holds a token and digests it
per connection, and it is what makes the edge symmetric: either install can dial
the other with the row it already holds. The install id in the message is what
that symmetry then requires — with one key and one nonce, A's proof to B and B's
proof to A would otherwise be identical bytes and a relay could bounce one back.
The `pwv` prefix (against the device lane's `gwv`) means a device proof does not
verify as a peer proof even at equal contract numbers.

**Exactly one credential per hello, counted rather than ranked.** A frame naming
two of `pairing_code` / `peer_code` / `peer_install_id` / `device_id` is refused
(`serve.py::_credential_kind`); the sole exception is a join's `peer_code` plus
`peer_install_id`, where the code is the credential and the id is the name being
claimed under it. Counting rather than a precedence, because a rule like "a peer
beats a device" is one refactor away from picking the more privileged one.
Neither door accepts the other's credential in ANY direction: the root token is
refused on the gateway lane, a pairing code on loopback, a device credential on
the peer field, a peer credential on the device field, and each code in the
other ceremony's verb.

**A peer holds an ALLOWLIST, not a tier** (`call_authorization.PEER_METHOD_ALLOWLIST`
— `{peer.ping, peer.agent_chat.execute}` since gateway Stage 7, seven at HEAD
with `peer.media.get` (P4), `peer.roster.list` / `peer.thread.read` (S2b,
read-only by R-IP9), `peer.announce` (S2c) and `peer.agent_chat.cancel` (D1.07,
the execute's Stop); the set and each member's
reason are in [09](09-multi-device-runtime.md)), and the arm
runs BEFORE the read-tier arm — which is open to
every caller, so a peer evaluated after it would inherit the whole read surface.
This is where canon 06's exclusion ("agents never mint or retire agents on
another install") stops being a sentence: `runtime.agent.create` and
`runtime.agent.retire` are absent from the peer surface because EVERYTHING is
absent unless it is in the set, and a test iterates the whole registry against
it rather than naming those two. A peer is refused every other method with the
same typed `data.reason: "scope_denied"`, and inherits Stage 1's two door
refusals (`drain`, the argv lane) because both key on the LANE and not on the
device stamp.

The four operator verbs are `harness gateway peers pair | join | list | revoke`.
**Every edge is approved on both sides (R5)** — not by a flag on a row but
because neither half of the ceremony can be performed by the other install: A
never learns B's address until B dials, and B cannot mint a code in A's store.
Revocation is likewise one-sided; reaching across would be one install writing
into another's credential store.

**Peer dialling reads endpoints from the PAIRING RECORD and never from a
registry file** (`gateway_peers.dial_peer`): the serve registry names ports on
the local machine, so a cross-machine read of it is not stale but impossible.
Staleness is R8's retry posture, built in Stage 7. Acceptance:
`tests/agent_runtime/test_gateway_peer_two_roots_e2e.py` — two real serve
children, two isolated roots, both CLI verbs, `peer.ping` A→B.

### 1.2a The reverse lane — a computer drives a phone over the lane the PHONE dialled

Product pairing is account pairing (owner 2026-11-23: "wait to be honest we should just have account
pairing only"): Eternia pairs a person's devices through their account, and the reverse lane answers a
computer only at the account level, as one of your own computers (hermes row
`RT-ACCOUNT-ONLY-A-PHONE-ANSWERS-A-PAIRED-COMPUTER-ONLY-AS-ONE-OF-YOUR-OWN`). `harness gateway pair` and its
unlabelled device codes stay for the operator's own CLI, messaging channels (`--kind channel`) and
Eternia's QA lane; hermes never sees an account, so it cannot be the account gate.

A phone runs no listener (D3 2026-09-30; superseded 2026-11-23, see the note below), so a computer reaches a phone's engine over a
connection the phone opens (Eternia row `MC-PHONE-DRIVEN-THE-PHONE-DIALS-OUT-SO-A-COMPUTER-CAN-REACH-ITS-ENGINE`,
plan `EterniaLauncher/docs/embedded_hermes/planned/PHONE_DRIVEN_BY_A_COMPUTER_2026-11-21.md`, review
w1118a.79). `agent_runtime/peer_calls/reverse_lane/`:

**2026-11-24 note (review w1122d.28).** The owner superseded "a phone runs no listener" on 2026-11-23: "when i heard the phone never listens is that right? why? shouldn't they both try to call". A phone now listens too whenever its OS lets it. Any two of your devices keep one call between them, and that call carries both directions. The reverse lane above becomes one lane of that call. Rows `RT-ACCOUNT-ONLY-ANY-TWO-OF-YOUR-DEVICES-SHARE-ONE-CONNECTION-WHICHEVER-OPENS-IT-FIRST` and `RT-ACCOUNT-ONLY-A-CONNECTION-FROM-ANOTHER-MACHINE-THAN-THE-ONE-YOUR-DEVICE-PAIRED-WITH-IS-DROPPED-FIRST`. The ruling is in `EterniaLauncher/docs/embedded_hermes/subsystems/PHONE_DRIVEN_BY_A_COMPUTER_2026-11-21.md` §18. The decision recorded as D3 2026-09-30, the phone's secrets vault (`docs/downstream/phone-gate-to-zero-plan-2026-09-30.md`), is unchanged. The no-listener rule was that plan's M5 premise.

- **Park.** The phone's engine (`runtime.gateway.reverse.dial`, asked by its owner) dials the
  computer's gateway, pinned, with its own device hello plus `reverse_lane: <lane id>` (32 hex,
  minted per dial). The computer's hello hook (`ConnectionAdmitter`'s `handoff`) parks the
  connection by device id and answers `reverse_lane_parked`.
- **Attach.** The computer's owner says the loopback hello with `reverse_attach: <device id>`.
  The hook answers `reverse_attached` with the lane id, tells the phone, and copies bytes both
  ways. The hooks run after the credential verified and on the connection's own thread; a park
  off the gateway or by anything but a plain device, or an attach by anything but the loopback
  owner, is `reverse_lane_refused`; no lane, or a device unpaired since it parked, is
  `reverse_lane_absent`. The splice is trusted as the owner's process: the lane's TLS ends there.
- **The lane hello.** The phone hands the socket to a listener-less `ConnectionAdmitter`
  (`serve_socket/admit.py`, split from `server.py`'s bind and accept) on the `gateway` transport,
  which runs this section's hello with the proof bound to the lane id instead of a port:
  `HMAC(sha256(token) hex, "gwvr<contract>|<lane id>|<computer id>|<nonce>")`
  (`serve_gateway_auth/proof.py::reverse_lane_proof`), verified against the phone's grant
  (`reverse_lane/grants.py`). The caller is `computer` with the grant level `account`, the one
  level: a computer the phone's own signed-in Eternia proved is on the phone's account (hermes
  never sees accounts; only that Eternia calls the local-console grant verb). `call_authorization`'s
  computer arm, placed like the peer arm before the read opening, answers it by the paired-device
  rule for a `console`-tier device
  (`call_authorization.paired_device_answers`, the device arm's own predicate), so it reaches
  what one paired computer reaches on another, the phone's provider sign-ins and keys included
  (owner 2026-11-22), and `LOCAL_CONSOLE_METHODS` stay refused to it. Any other grant word is
  refused, fail closed: a stored grant row still holding the retired `look` or `chat` reads as no
  grant (its computer's next hello is refused) and a stored accept holding one is dropped on read,
  with no store migration. No verb states a per-level reach and the manifest carries no
  `computer_reach` block.
- **The grant is bound to the pairing.** A dial whose device id is not the grant's pairing finds
  no grant (a re-pair starts with none); a dial refused `bad_proof` (the computer unpaired the
  phone) deletes the phone's grant for that computer; turning a grant off closes its lane.
- **The grant, offer and accept (one consent, the phone's: the computer's Eternia accepts an offer from a phone on its own account by itself, owner 2026-11-23 "No, drop Accept", Eternia row `MC-ACCOUNT-ONLY-YOUR-COMPUTER-USES-YOUR-PHONES-AGENTS-WITHOUT-PRESSING-ACCEPT`)** (Eternia row
  `MC-PHONE-DRIVEN-A-PHONE-LETS-A-PAIRED-COMPUTER-USE-ITS-AGENTS`, plan §15). The phone's owner
  asks its engine to grant (`runtime.gateway.reverse.grant`: the computer's address, pin and the
  phone's credential on it, plus `level: account`). The engine mints the grant (a new grant replaces
  any the computer held; with one level nothing changes in place) and offers the
  computer its credential ONCE over its own pinned device connection
  (`runtime.gateway.reverse.offer`, read tier, answered only to a plain paired device, as
  itself); the minted token never reaches the phone's Eternia. An offer that does not land
  deletes the grant. The computer holds offers in memory (`reverse_lane/accepts.py`); its Eternia
  answers with `runtime.gateway.reverse.accept` (the token once, for Eternia's credential store,
  and a non-secret accept row in `gateway/reverse_accepts.json`) or `.decline`. An accept whose
  device is no longer paired is dropped on read. `runtime.gateway.reverse.revoke` is the phone's
  switch off and the phone's unpair of that computer; when the phone's serve knows the way to that
  computer (a grant or dial named it since it started, held in memory only), the engine then calls
  `runtime.gateway.reverse.withdraw` over its pinned device connection, and the computer forgets that
  device's accept and any offer it still holds (read tier, answered only to a plain paired device, keyed
  by the transport's device id; row `RT-FU-A-PHONES-REVOKE-TELLS-THE-COMPUTER-SO-IT-DROPS-ITS-ACCEPT`;
  a phone whose serve no longer knows the way tells nothing, and the computer's owner declines or unpairs). `.lanes` also answers the held offers, the
  accepted phones, the phone's grants and when each phone's lane was last here (`seen`); a parked
  lane whose phone hung up is evicted on that read. Every verb but `offer` and `withdraw` is local console.

Acceptance: `tests/agent_runtime/peer_calls/test_reverse_lane.py` (the real phone `serve_loop`, the
computer's real listeners) and `tests/agent_runtime/test_reverse_grant.py`.

### 1.2b The call — one connection between two of your devices, both directions on it

Row `RT-ACCOUNT-ONLY-ANY-TWO-OF-YOUR-DEVICES-SHARE-ONE-CONNECTION-WHICHEVER-OPENS-IT-FIRST` (owner 2026-11-23:
"whatever can open it should open it" / "both devices should try" / "in regards to using ones connection i meant
the call" / "they should both be able to confirm that requests are applied"; 2026-11-24: "1 yes not confirmed").
`agent_runtime/peer_calls/pair_call/`:

- **Dial.** `runtime.gateway.call.dial` (local console only) hands the engine the far device's install id,
  endpoint, pin, machine id and this device's credential on it (held in memory only). A `CallDialer` per far
  install keeps trying, on both sides of a pair: a pinned TLS dial, this device's own hello plus
  `pair_call: {"call": <32 hex>, "install": <dialer install id>}`. The far gateway's hello hook answers
  `pair_call_accepted` with its `install` block (`machine_id`, `namespace`, `install_id`), which the dialer checks
  in that order before the socket becomes the call. `runtime.gateway.call.hangup` stops it;
  `runtime.gateway.call.calls` lists the calls (with a `generation` per far install: a new number means a new
  call, so re-read that device's state) and the dialers.
- **One call per pair.** When a second call to the same far install passes its hello, both sides keep the call
  whose dialer has the lower install id (plain string order) and close the other `duplicate_call`
  (`registry.kept_call`). While a call is up the dialers wait; after a drop both redial at once with jitter, and the
  first to connect is the call. A failed dial backs off 1 s doubling to 30 s.
- **Lanes.** Every frame after the hello is `{"lane", "to": "machine:<id>/namespace:<id>", "install", ...}`,
  checked by its receiver machine first, then namespace, then install id; a mismatch drops the frame and logs
  `pair_call_address_mismatch` (ids only). Either side opens a lane (`{"ctl": "lane_open"}`); the far side admits
  it through a socket pair into a listener-less admitter on the `gateway` transport whose check
  (`calls.call_lane_authenticator`) wants the lane caller's OWN credential: a computer holding this phone's grant
  (the reverse lane's proof, bound to the lane id), or a device paired here on the call's far machine
  (`serve_gateway_auth/proof.py::call_lane_proof`, bound to the call and lane ids). The machine owner's Eternia
  attaches over loopback with `call_attach: <far install id>` and is answered `call_attached` with the lane id;
  its bytes are bridged, unread.
- **Confirmations.** An answer settles only the request that went out on its lane, by id. On a drop every
  waiting request fails `{"ok": false, "reason": "link_closed", "dispatched": true, "confirmed": false}`: not
  confirmed, never reported done; nothing is re-sent here.
- **A phone listens too** (`agent_runtime/peer_calls/pair_call/listener.py`,
  `RT-ACCOUNT-ONLY-YOUR-COMPUTER-CAN-OPEN-THE-CALL-TO-YOUR-PHONE-WHILE-ETERNIA-IS-IN-FRONT`): while its Eternia is in
  front and signed in it calls `runtime.gateway.call.listen` (`host`, `port`, both optional; answered `host`, `port`,
  `cert_fingerprint`), and `runtime.gateway.call.unlisten` when it leaves the front, on sign-out and on an account
  change; `runtime.gateway.call.calls` carries the `listening` block. The listener admits ONE hello: a computer
  holding a grant this phone minted, naming `pair_call`, checked machine first (the grant's), then namespace, then
  the grant's proof bound to the listener's port (`serve_gateway_auth/proof.py::grant_dial_proof`, `gwvg`), and an
  offer whose install is the grant's; every other hello (a pairing or peer code, a device or peer credential, a lane,
  none) is the one `bad_proof`. The computer dials with `runtime.gateway.call.dial`'s `computer_id` in place of
  `device_id`. A revoked grant ends its call. The certificate needs `cryptography`: on phones Flet's 48.0.0, under
  the desktop's 50.0.0 floor, by the one phone-only exception in `scripts/bundles/phone_wheels.py`
  (`PHONE_ONLY_VERSION_EXCEPTIONS`, owner RULED 2026-11-24) until
  `RT-FU-BEFORE-RELEASE-PHONES-SHIP-A-CRYPTOGRAPHY-AT-OR-ABOVE-THE-SECURITY-FLOOR`.
- **Not yet:** the reverse lane's own socket, the offer and withdraw one-shots and the peer methods move onto the
  call once Eternia uses it (`RT-ACCOUNT-ONLY-YOUR-DEVICES-HOLD-ONLY-THE-CALL-ONCE-ETERNIA-USES-IT`).

Acceptance: `tests/agent_runtime/peer_calls/test_pair_call.py` (two engines' real gateway listeners, TLS, pins and proofs;
and the real phone `serve_loop` dialling a computer whose Eternia drives it on a lane) and
`tests/agent_runtime/test_phone_listener.py` (the computer dialling the real phone `serve_loop`'s listener).

### 1.3 What an edge CARRIES — cross-install chat (gateway Stage 7)

An agent on install A reaches an agent on install B by the address B's agent
carries (`machine:<id>/namespace:<id>/persona-instance:<id>`), read from
`agent_chat_threads(machine=…)`; one route (`agent_runtime/running_work/dispatch/agent_request_route.py`,
plan `planned/agent-request-runs-on-its-targets-own-serve-2026-12-04.md` D4) sends
it here when the machine and namespace are this process's, to a usable peer whose
pairing bound that `machine_id` in our namespace, and refuses anything else with a
typed reason (`not_an_address`, `malformed_address`, `other_namespace`,
`machine_not_paired`, the edge's own `peer_*`) before any dial. **A bare name is
local, always** (owner 2026-12-04): one not found here refuses `not_here` and never
reaches a peer. No request crosses accounts, and the workspace is not part of the
address.

**The dispatch row lives on the SENDER install.** `agent_chat_send`
records it exactly as it does for a local target, and the supervisor
(`agent_runtime/running_work/dispatch/agent_chat_dispatch`) substitutes a peer-tier call for the native
turn it would otherwise run here — `peer.agent_chat.execute`, whose ack is an
ACCEPT and whose turn's frames ride the per-request lane the local launcher
already reads. B records the executed turn in its own chat store like any
inbound agent message. There is no distributed row and no two-phase state.
Every send returns its handle at once and the far answer arrives as its own
message (owner 2026-12-04: no sender waits).

**A local dispatch ends with its serve.** Its turn runs natively on a thread of the serve
(`agent_runtime/running_work/dispatch/agent_chat_dispatch/native.py`, 2026-11-21), so a serve that stops mid-dispatch takes the turn
with it, as it takes an operator's own turn. The row's owner is that serve; at the next boot and on the
drain's orphan sweep `settle_if_orphaned` settles it `unknown`, pointing the sender at the target's
thread. (Until 2026-11-21 a dispatch ran in a child process that could outlive its serve, with a result
file, a re-adoption pass and a Windows Job Object per dispatch; all three retired with the child.)

**Who asked comes off the CONNECTION.** B derives the calling install from
`context.caller.peer_install_id` — set only for a connection whose peer HMAC
verified — and lowers it to `--requested-by peer:<install_id>`. There is no
params key by which a peer names a different install; a correlation token
arrives by the other route precisely because a token is correlation and never
identity.

**Transport retries, an answer settles** (R8). A failed dial costs one of
`MAX_DELIVERY_ATTEMPTS` with a bounded per-attempt dial timeout; an install that
ANSWERED with a refusal settles the row immediately. The cap converges to a
terminal `error` completion carrying `peer_unreachable` — delivered, not
`dropped`, because "the other machine is not answering" is the fact the sender
most needs. Retrying is safe because `turn_request_id` is derived from the
dispatch id: B's reservation replays rather than running the agent twice.
Acceptance: `tests/agent_runtime/test_gateway_peer_cross_install_chat_e2e.py`.

**Known gap:** the relay chain does not cross an install boundary (it would be
an assertion the far side cannot check), so a cross-install dispatch is a fresh
chain root on B and **A→B→A across two installs is not detected as a cycle**.

### 1.4 The socket lane — the protocol, as `serve_socket.py`'s module docstring stated it

Relocated verbatim by lane R3's MOVE (the single-file module became the `agent_runtime/serve/socket/serve_socket/` package; ruling Q3: prose relocates, it is never a reason to split). The package map is `agent_runtime/serve/socket/serve_socket/__init__.py`; `hello_proof` in `agent_runtime/serve/socket/serve_socket/hello.py` stays the authority for the proof this prose describes.

The socket lane: one durable, multi-client serve per runtime root.

#### What this module owns

Transport mechanism only — bind, accept, authenticate, frame, count, close —
plus the ONE-OWNER lock that decides which serve gets to run the lane for a
root. It owns no protocol policy: every authenticated line is handed to the
injected ``dispatch_line`` callback, which is the SAME dispatcher the stdio
lane feeds. One dispatcher, N transports; a second copy of the op table is
exactly the duplicated-authority shape this stack keeps retiring.

#### Why localhost TCP and not a named pipe

A Windows named pipe would give a real ACL — the correct control — but only
through ``pywin32``, a dependency this runtime does not have and will not take
on for one transport slice. Loopback TCP on an EPHEMERAL port is available
everywhere Python is, keeps macOS/Linux on the same code path, and is reachable
by any local process — which is precisely why the hello handshake below is
mandatory and why the per-root token landed one slice EARLIER than this file
(``agent_runtime/serve/registry/serve_auth.py``). ``SO_REUSEADDR`` is deliberately NOT set: on
Windows it permits a second process to bind a port already in use, which would
turn "the address is taken" into a silent hijack.

#### Auth is first, and the token never travels

The SERVER speaks first. On accept it writes exactly one frame::

    {"event":"server_hello","nonce":"<64 hex chars>","boot_id":…,
     "contract":<frame schema>,"hello_contract":3,"algorithm":"hmac-sha256"}

and the client answers::

    {"op":"hello","client":…,"client_build":…,
     "proof":"<hex HMAC-SHA256(key=token, msg="v3|<dialled port>|<nonce>")>"}

**The message is not the bare nonce**, and the two spellings above were wrong in
both halves until 2026-08-27: this block said ``hello_contract`` 2 and
``msg=nonce`` while :data:`HELLO_CONTRACT_VERSION` has been 3 and
:func:`hello_proof` has bound the PORT since the relay defence landed. A client
written against the prose computes a proof over the wrong message and is refused
with ``bad_proof``, which is the least debuggable possible failure — it looks
exactly like a wrong credential. Found by the launcher's socket client actually
being built against it (launcher `527940a0e`). :func:`hello_proof` is the
authority; this paragraph is a description of it and must be re-read against it,
never trusted over it.

Before that proof is verified a connection can do exactly nothing: no ops, no
subscription, no answers. A wrong or missing proof gets ONE typed
``hello_rejected`` frame and the connection is closed.

Why a proof and not the token (the hardening this replaced)
    The first cut sent ``{"op":"hello","token":<raw>}``, and discovery could
    hand a client a target it had itself classified ``stale_dead_pid`` — so a
    local impostor that bound the dead serve's port harvested the real token in
    cleartext, live-proven. Two independent halves close that: discovery
    returns LIVE rows only (:func:`resolve_socket_target`, with a non-live row
    reachable exclusively through an explicit ``allow_stale=True`` that carries
    the classification so the caller must refuse it by name), and the token
    itself never traverses the wire at all. A stolen transcript is unreplayable
    — the nonce is fresh per CONNECTION — and an impostor server learns only
    one HMAC, bound to the port the victim DIALLED, which therefore does not
    verify at the real service's port. That binding is load-bearing and was not
    in the first pass: freshness alone stops replay but not a live relay, since
    an impostor can dial the real service, adopt its nonce as its own
    challenge, and forward the answer. Binding to anything the greeting merely
    asserts (`boot_id`, a claimed port) would be binding to a number the
    impostor echoes; the dialled port is the one value each end knows from its
    own socket. The token value still appears in no frame, no log line, no
    error, and no registry entry; the proof is the only derived artifact.

    ``hello_contract`` is versioned on the ``server_hello`` frame precisely so
    the future Launcher client asserts the handshake it was written against
    instead of proceeding on hope. There is no compatibility shim: the socket
    lane has no other clients yet, and a shim that accepted the old token hello
    would keep the cleartext lane open forever.

Repeated AUTH failures trip a rate limiter, so a local process cannot grind the
256-bit secret by reconnecting. Capacity, drain, and handshake-timeout
rejections are NOT auth failures and never touch that limiter — charging them
to it produced a permanent self-sustaining lockout (a ``rate_limited``
rejection re-armed its own window, so 12 polite retries with the RIGHT
credential over 12s never recovered). Handshake timeouts have a throttle of
their own, and pre-hello connections have a bound of their own: counting only
AUTHENTICATED peers against ``max_connections`` let 64 silent sockets sit on
the runtime's threads without a single rejection.

#### Two listeners, one implementation (Stage 1)

This class binds the LOOPBACK lane, and — when an operator opts in — a second
GATEWAY listener bound beyond loopback. They are the same class with three
constructor arguments filled in, deliberately, because the hardened parts here
are the parts a second copy would get wrong: the accept loop that announces its
own death, the pre-auth bound that counts peers who have proven nothing, the two
rate limiters and the rule that server-state refusals never charge the auth one,
the lingering close that keeps a rejection frame alive. A second listener class
would be a second place all of that has to stay true.

The three arguments, all defaulted to what the loopback lane has always done, so
a server constructed without them is byte-identical to the one that shipped:

* ``port`` — 0 (ephemeral) by default; pinned for an operator who has to write a
  firewall rule and tell a phone a number that survives a restart.
* ``ssl_context`` — ``None`` by default. The loopback lane stays PLAINTEXT and
  that is the local trust model unchanged: a local process that could read the
  token file gains nothing from a TLS layer, and adding one would cost every
  local client a handshake to protect a wire that never leaves the machine. The
  gateway lane is wrapped (R1: encrypt, self-signed per-install certificate,
  fingerprint pinned by the client).
* ``authenticator`` — ``None`` means the per-root token, i.e. the code that was
  inline here before the seam existed. The gateway lane injects a per-DEVICE
  check (``serve_gateway_auth/``), which is the only way a connection ever
  gets a ``device_id``/``device_tier`` stamp, which is in turn the only way
  ``call_authorization`` mints a ``device`` caller.

What the gateway lane does NOT get is a second dispatcher, a second op table, or
a second hello contract. It answers the same ``server_hello``, over the same
frame vocabulary, into the same ``dispatch_line`` callback. Where it must differ
— the credential, the encryption, the ops it is offered — it differs by an
argument, not by a branch.

#### One owner per root

Two serves can legitimately run against one root (a launcher restart overlaps
its replacement; a QA lane spawns its own). Only one may own the socket, or
"connect to the service for root X" has two answers. The winner is decided by
an OS-held exclusive lock on ``<store_root>/serve_socket.lock``, held for the
process's lifetime, following the same ``msvcrt.locking`` / ``fcntl.flock``
pattern as ``agent_runtime/locks.py``. The loser does not fail: it runs
stdio-only and SAYS SO on its ready frame
(``socket: {"outcome": "lock_held_by", "pid": …}``). A silent degrade here
would be indistinguishable from a socket that never worked.

**It retries in exactly one case, and the case is written down** (RS-4,
2026-09-07). This paragraph used to end "and does not retry", and that was the
rule the operator's restart broke: a build-behind restart drained the old
runtime, the replacement asked for the lock 14 s into that drain, and the old
owner was alive and holding it — because the lock is released at the END of a
drain, after the in-flight work. The replacement degraded permanently against a
process that was about to let go. So a contender that can PROVE the holder is
leaving — ``draining_at`` on the sidecar, or a holder with no registry row —
polls the lock every :data:`SOCKET_LOCK_DRAIN_POLL_SECONDS` for up to
:data:`SOCKET_LOCK_DRAIN_WAIT_SECONDS` and takes the lane when it frees,
reporting ``took_over_from`` and ``waited_for_drain_ms``. A holder that is alive
and SERVING is refused immediately, without one poll, exactly as it always was;
a wait that expires degrades exactly as today and carries the number.

The holder's identity lives in a sidecar, ``serve_socket.owner.json``, and not
in the lock file itself: on Windows ``msvcrt.locking`` is a MANDATORY lock, so
a loser cannot read the bytes of the file it just lost. The sidecar is also
where a leaving owner announces itself: :meth:`SocketOwnerLock.mark_draining`
stamps ``draining_at`` on it as the FIRST act of the drain, before the listener
closes, so no window exists in which the lane refuses new connections while
still advertising itself as healthy. When Eternia spawned the serve with
``ETERNIA_OWNED_SPAWN`` set, :meth:`SocketOwnerLock.publish_owner` also writes
that value as ``spawn_token`` (RT-OWNER-RECORD-SPAWN-TOKEN, 2026-10-31): every
descendant inherits the variable, so the client's recovery-lane reap scans for
it to find a previous instance's detached descendants no pid walk can see.
Unset or blank, the key is absent. It is a process tag, not a secret.

**A DEAD owner is not an owner** (R-L2, 2026-09-04). The sidecar outlives its
process — a killed serve never gets to unlink it — and until this stage a boot
that found one simply believed it. On the operator's machine that cost a whole
session: the replacement serve read a sidecar naming a corpse, answered
``lock_held_by``, ran stdio-only, and therefore never opened the LAN listener
the operator had just enabled. :class:`SocketOwnerLock` now proves the pid with
the same probe the registry uses for ``stale_dead_pid``
(``liveness.pid_alive``) and, when it is provably gone, takes the lane and
says so: ``took_over_from`` and ``owner_started_at`` on the block, and one
``serve_socket_owner_takeover`` line on the service log. A LIVE owner is refused
exactly as before.

#### Fingerprint exclusion (load-bearing)

``serve_socket.lock`` and ``serve_socket.owner.json`` MUST NOT be added to any
freshness fingerprint — not serve's ``_FINGERPRINT_ROOT_FILES`` /
``_FINGERPRINT_STORE_DIRS``, not ``stream._scope_fingerprint``, and they MUST BE
PRESENT in ``core_cache._EXCLUDED_STORE_ENTRIES``. They appear at
the first socket boot and vanish on every clean exit, which inside a
fingerprint would cold the read-model cache exactly when a fresh runtime is
warming up and make the stream emit ``state.reconciled`` on every restart. Same
standing precedent as ``dispatch_delivery.DRAIN_STATE_FILENAME``,
``paths.SERVE_AUTH_TOKEN_FILENAME``, and ``serve_instances/``.

The sentence above names TWO obligations because there are two fingerprint
designs in this runtime with OPPOSITE defaults, and one doctrine written for the
first silently fails to bind the second. Serve's read-cache key and
``stream._scope_fingerprint`` are ALLOWLISTS — a file nobody enumerates is
already out, so "do not add these" is satisfied by inaction.
``core_cache.build_input_fingerprint`` is a DENYLIST walk of the whole store
root — everything not named in ``_EXCLUDED_STORE_ENTRIES`` is IN, so the same
words there require an action, and until 2026-08-18 nobody had taken it: both
files sat inside the read-model core's key and cost it a hit on every boot. A
new store-root writer has to satisfy both halves; naming only the allowlists is
how this one was missed.

#### Root as INPUT

Every entry point takes ``store_root``. This module never resolves a root and
never reads ``HERMES_HOME``: multiple roots coexist on this machine, and a
transport free to re-derive its own root could bind a socket for one root while
answering from another — silently, because both answers would be well-formed.

## 2. Capability advertisement — `rpc` and `ops`

A durable service outlives the install it was started from, so "what does the
thing I am attached to carry" must be answerable at any time. Two manifests ride
`ready` (stdio), `hello_ok` (socket), and the re-askable `version` reply:
`"rpc"` from `serve_rpc.manifest()` (`agent_runtime/serve/rpc/serve_rpc/`) and `"ops"`
from `ops_manifest(transport=…)` (`serve.py::ops_manifest`),
`{"contract", "transport", "ops", "subscribe_lanes", "service"}`.

`service` is read two ways and both are deliberate (L-h, 2026-09-05). Its
PRESENCE says this runtime understands `--service` at all — a hermes predating
the flag carries no `service` key anywhere, which is the launcher's membership
gate for falling back to the stdio-pipe transport — and its VALUE says whether
this process is running as one. The same fact, plus `starter_pid` (the parent at
BOOT; a detached service is reparented the moment its starter exits, and `null`
on POSIX when the parent at boot only ADOPTED the process — a subreaper such as
`systemd --user`, or init — told by the session: `agent_runtime.serve.registry.serve_starter`,
RT-SERVE-STARTER-PID-NOT-THE-SUBREAPER), rides all
three greeting frames as top-level keys beside `pid` and `boot_id`, and the
registry row. The contract integer did not move: an added key on an existing
block is the set-plus-integer rule these manifests already use.

`ops` answers PER TRANSPORT because the answer genuinely differs, and there are
now three answers rather than two: `shutdown` is stdio-only (it is the verb of
the process that owns the pipe), and `drain` is additionally absent from the
`gateway` answer — it ends the runtime for every other attached client, which a
paired device does not get to decide even at `console` tier. `launcher_beat` (and
`drain_if_idle`, `settle_ack` and the play-session handback's `play_sessions_pending` /
`play_sessions_ack`) are absent from it too: a beat steers which pid this
runtime watches as its launcher (09 § The runtime outlives the launcher), which is the
local launcher's word and never a device's. A device learns
what it may ask by MEMBERSHIP; the manifest and the dispatcher cannot disagree,
because both read one tuple (`OPS_EVERY_TRANSPORT` minus `OPS_GATEWAY_DENIED`).

**`hello_ok` also carries `reached_at: {host, port}` — the one address on this
lane that is measured rather than inferred** (D12, ruled 2026-09-05). It is the
accepting socket's own `getsockname()`, read once at accept
(`serve_socket/wire.py::_reached_at`, parked on `SocketConnection.reached_at`), so on
a wildcard bind it names the single interface *this* connection arrived on — the
address that demonstrably carried a packet, as against the routing-table read
(R-D8) and datagram probe (R-D2) every published candidate comes from. The same
value rides each `connections` row (`SocketConnection.payload`), which is how
the accepting install's own launcher reads it, and the `gateway peers join` ack,
copied off the frame and never re-derived. Absent — never fabricated — when the
socket cannot answer, when the sockaddr is not an IP one, or when the host is a
wildcard: R-D1's "never hand out a bind address" held at a new door. On the
loopback lane it honestly reads `127.0.0.1`; a consumer promoting it to a
published endpoint reads `transport` first.

The live manifest gives the complete RPC roster. The table below highlights the
Office and chat operations. Agent Identity clients require contract 1 at revision
13 and check each method, tier and parameter on the target install.

| Method | Handler | Domain |
|---|---|---|
| `runtime.office.get` | `_runtime_office_get` | read the level |
| `runtime.office.subscribe` | `_runtime_office_subscribe` | office push lane on |
| `runtime.office.unsubscribe` | `_runtime_office_unsubscribe` | office push lane off |
| `runtime.office.upsert` | `_runtime_office_upsert` | place / move |
| `runtime.office.remove` | `_runtime_office_remove` | delete |
| `runtime.office.surface.update` | `_runtime_office_surface_update` | folder taxonomy |
| `runtime.office.resolve_conflict` | `_runtime_office_resolve_conflict` | realm-sync resolve |
| `runtime.agent.create` | `_runtime_agent_create` | new template, plus one seat, chat root and actor when scoped |
| `runtime.agent.place` | `_runtime_agent_place` | one more instance of an EXISTING agent + chat root + actor (no persona or profile) |
| `runtime.agent.retire` | `_runtime_agent_retire` | the inverse of the above |
| `runtime.persona.prewarm` | `_runtime_persona_prewarm` | warm a persona |
| `runtime.chat.message` | `_runtime_chat_message` | send one mission-chat turn |
| `runtime.chat.steer` | `_runtime_chat_steer` | steer the running turn |
| `runtime.media.index` | `_runtime_media_index` | what media this install can hand over |
| `runtime.media.get` | `_runtime_media_get` | one artifact's bytes, by content handle |
| `peer.ping` | `_peer_ping` | is the install⇄install edge alive |
| `peer.agent_chat.execute` | `_peer_agent_chat_execute` | run one chat turn for a paired install |
| `peer.agent_chat.cancel` | `_peer_agent_chat_cancel` | stop the turn a paired install's execute started |

**Row count corrected 2026-08-27 (gateway Stage 6).** This table said TEN and
listed ten while the runtime had twelve: Stage 3's `runtime.chat.*` pair landed
in the manifest and in four literal pins but not here. The two rows above are
that correction, made while adding the thirteenth rather than filed for later.
**Fourteen since gateway Stage 7** added `peer.agent_chat.execute` (§1.3), and
**SIXTEEN since gateway Stage 8** added the two `runtime.media.*` verbs
(§2.1).

**`peer.agent_chat.cancel` (D1.07).** Cancel is owned by the process that
supervises the work; for a cross-install dispatch that is the install running
the turn. The sender (`agent_runtime/running_work/dispatch/agent_chat_dispatch/remote.request_remote_cancel`,
reached from `running_work.cancel_work("dispatch:…")` in any process) writes the
row's durable `cancel_requested`, dials ONCE at the dial timeout and sends
`{dispatch_id, reason}`. The owner (`agent_runtime/devices/peer_chat_cancel.cancel_peer_turn`)
re-derives the execute's `turn_request_id` (`dispatch_store.models.dispatch_turn_request_id`,
`agent-dispatch-<id>` — a wire literal between builds), refuses to see a receipt
whose replay scope names another install, and answers `stopping` (the receipt's
`stop_requested` made durable for a queued turn, then the serve's
`interrupt_operator` seam), `already_finished` (with `exit_code`) or
`not_running`. A stopped turn keeps the partial output it wrote (owner ruling
2026-10-10). The sender's own supervisor reads the mark before every attempt and
after an accept, so it never re-sends the execute after a Stop, and forwards the
cancel on its own edge when the Stop raced the accept. An install that cannot be
reached answers `peer_unreachable`; one without the verb, `peer_refused`.

`peer.ping` is the first name outside the `runtime.*` family, and the prefix is
a declaration: `runtime.*` verbs act on this install's level — read it, mutate
it, or run an agent on it — while `peer.*` verbs are about the EDGE between two
installs and touch no level at all. A client can tell them apart without
consulting a table, which matters most for the one surface an operator on
another machine is asked to trust.

**Each method also declares a TIER, and the map rides `rpc` beside `methods`**
(`"tiers": {"runtime.office.get": "read", …}`, hermes `8d69f8858b`). The
classification rule is one line: a level MUTATION is `console`, everything else
is `read` — so the four office writes and both agent verbs are `console`, and
`get` / `subscribe` / `unsubscribe` / `prewarm` are `read`. `prewarm` sits with
the reads because its own contract is that it writes no store state, emits no
event and mints no id; spending CPU is a rate-limiting question, and rate
limiting is not a tier.

The tier is REQUIRED at the registration — `@method(name, tier=…)` has no
default, so a tierless method is unrepresentable rather than merely untested,
and an unknown tier raises at import. Adding the block moved no contract
integer: it is a key beside `methods`, not a shape change to any existing
method's request or result, which is exactly what the set-plus-integer rule
below permits. The launcher reads it (`MissionRuntimeRpcManifest.tiers`) and
branches on nothing — a manifest says what a call WANTS, never what a connection
HOLDS. The enforcement is `serve_rpc.handle_request`'s gate; see
[06 §authorization](06-office-and-board.md).

**A third map rides beside them: `params`, which says which KEYS a method
honours** (`"params": {"runtime.chat.message": [...], "runtime.chat.steer":
[...]}`, R-C8). The method lane ignores an unknown param rather than refusing it
— a client cannot be refused for a key a runtime has never heard of — and that
kindness is exactly what made a client unable to trust the lane: on 2026-09-06 a
console send from Windows to a Mac never left the launcher, because the
launcher's lowering could see that `runtime.chat.message` EXISTS and not that it
silently dropped `workspace_name`, so it fell back to argv and argv to a remote
install is a designed wall. Publishing what is heard is what makes ignoring the
rest safe. The block covers the two chat verbs and only those — they are the
ones whose surface an operator types into, and a block claiming to be exhaustive
over twenty-six methods would be a promise `manifest()` cannot keep. The lists
are derived from `chat_turn`'s own `CHAT_MESSAGE_PARAMS` / `CHAT_STEER_PARAMS`
tuples, which the normalisers read, and a test drives each normaliser through a
recording mapping to assert the advertisement equals the keys actually asked
for. Additive under the same rule as `tiers`: no existing request or result
shape moved, so the integer holds, and a manifest with NO `params` block reads
as "a runtime that predates R-C8" — the launcher falls back to the eleven keys
it knew — rather than as "no params".

**`input_mode` on `runtime.chat.message` (RT-CHAT-TURN-INPUT-MODE, 2026-11-03).** `typed` | `voice`, how the operator
made the message; any other word refuses `input_mode_invalid` at the door. Absent means typed and lowers to no flag;
given, it lowers to `--input-mode <mode>`, the write-ahead turn record stores `input_mode`, and the operator's row in
`persona chat history` and the operator conversation history carries it, so a spoken turn stays spoken across a
restart (`agent_runtime/chat_turn/engine/chat_turn.py::_input_mode`).

**`interrupted` on `runtime.chat.message` (RT-FU-ETERNIAS-AGENT-CALL-CAN-USE-HERMES-OWN-INTERRUPT-RULES, 2026-11-27).**
A boolean: this message cut off the agent's previous spoken reply (a voice call's talk-over). Anything but a
boolean refuses `interrupted_invalid`; absent or `false` lowers to no flag. `true` lowers to `--interrupted`, and the
turn stages hermes's own `SPEECH_INTERRUPTED_NOTE` (`tools/tts_streaming.py`) on the one-shot note channel, ahead of
any surface note, so the model reads it on that turn only and the operator's visible row stays their words
(`agent_runtime/chat_turn/engine/turn_interruption_note.py`). It is the serve's form of the gateway's per-turn `prompt.submit`
`interrupted`; the CLI's process-wide `mark_speech_interrupted` is never used by a serve turn, which shares its
process with other chats. The flag tells the model; it stops nothing: a client that talks over a running turn
stops that turn itself first (`runtime.operator.conversation.stop`, what a Stop button sends), else the send queues behind the chat and runs once the
cut-off reply has finished. It is a fact of the send, not of the turn record: a `retry_of` or `turn_model`
re-run of an interrupting turn sends `interrupted` again when it still applies.

**`steer_of` on a late steer's own turn (RT-STEER-NEXT-TURN-NAMES-THE-STEER-IT-DELIVERS, 2026-11-12).** A steer
accepted too late to land inside its turn runs as the conversation's next turn, `steer-next-<id>`. That turn's
queued send states `steer_of`: a list of the client message ids of the operator steers it delivers, oldest first
(one id from the settle's or the serve boot's ledger sweep; every addressed operator steer of a hand-back, which
can be several in one turn; never a background notice's id). The write-ahead turn record stores it, and the
turn's operator row in `persona chat history` and its operator-conversation message carry it. Absent on every
other turn, and on a `steer-next-…` turn whose hand-back kept no ids — that turn's id is `steer-next-<the turn
the steer was typed at>`, which names no steer. A client links the steer it echoed to the turn that delivers it
by this field, never by taking the `steer-next-` prefix off a turn id.

**What a late steer's own turn runs as (RT-LATE-STEER-TURN-RUNS-AS-THE-WORK-REQUEST-IT-WAS-TYPED-AT, owner
ruling 2026-11-12: "it should be an ordinary chat message").** Every `steer-next-…` send is written by one
function (`chat_turn_commit/leftover_steer.py::_next_turn_send`), from the persisted send of the turn the
steer was typed at. Typed at an operator's own send, or at a pass of an until-done run, it keeps that send
(requester, budget, origin) with only the message and its ids replaced — an until-done run's late steer is a
turn of the run. Typed at a single Work pass or a wave lane's turn, it is the OPERATOR'S OWN send on that
chat, what `runtime.chat.message` would have queued: `requested_by` `gateway_device`, no `max_seconds` (a turn
a person sent has no wall clock), no `run_workdir` (the agent's own folder, never the lane's worktree), and
the origin `{owner: null, gateway: false}` — no `kind: work`, request, rows, lane or lent skills. So its
`chat_turn` running-work row carries no `work_request`, its settle goes to the chat (not to the Work
executor's listeners), and the run is reported ended once, on its own turn's reply: `work.exec_settle` is
emitted once per run and the board card shows the run as it ended. A steer too late for THAT turn is again
the operator's own message. `steer_of` is stated the same way in every case. Pins:
`tests/agent_runtime/test_late_steer_at_a_work_turn.py`.

**`images` on `runtime.chat.message` (RT-OPERATOR-CHAT-SEND-PERSONA, 2026-10-18).**
`[{media_type: image/png|image/jpeg, data_b64}]`, at most 4, each at most 5 MiB
decoded, magic bytes matching the declared type; refusals `image_invalid` /
`image_too_large` at the door. The authenticated socket admits the base64 in
those picture fields and any accompanying `files[].data` under their published
limits. The handshake, ordinary requests, and the remainder of a picture send
each keep the 1 MiB wire budget. The bytes are stored content-addressed under
`<store root>/operator_images/` and the argv names each as `--image
sha256:<hex>.png|.jpg` (never a path, never bytes), so the accept fingerprint
covers them. The turn refuses `vision_unsupported` (admission family) when
upstream's `agent.image_routing.decide_image_input_mode` answers `text` for the
model it runs on; otherwise the provider gets upstream's
`build_native_content_parts` and the transcript row carries one `MEDIA:<path>`
line per image (the bubble, and `runtime.media.get`'s derived scope). Module:
`agent_runtime/chat_turn/engine/operator_images.py`.

**`files` on `runtime.chat.message` (RT-MISSION-CHAT-MESSAGE-TAKES, 2026-10-19).**
`[{name ≤200, media_type, data (base64)}]` — the native lane's `prompt.files` item shape —
bounded by `rpc.limits.files` (8 files, 256 KiB each, 512 KiB together, `text/*`, json,
xml, yaml, csv, pdf). Refusals at the door are the native spellings, `file_unsupported` /
`file_oversize` / `file_invalid` (`ChatTurnInvalid.reason`). The bytes are stored
content-addressed under `<store root>/operator_files/<sha256>.<ext>` with a
`<sha256>.name.json` sidecar, and the argv names each as `--file sha256:<hex>.<ext>`. A
file is STAGED, never inlined (owner ruling 2026-10-19): the turn's request text and its
user row gain one guidance sentence and one `FILE:<path>` line per file, before any
`MEDIA:` lines, and the agent reads what it needs with `read_file`. A `FILE:` line joins
`runtime.media.get`'s derived scope only when its path sits directly in that store
(`media_handles.declarations.DECLARATION_ADMITS`). `RPC_CONTRACT_VERSION` does not move. Module:
`agent_runtime/chat_turn/engine/operator_files.py`.

**A paired device has full control** (Stage A5, landed with the gateway's
Stage 1; the view-only level was removed 2026-11-23, owner "No, remove it",
row `RT-FU-HERMES-PAIRS-A-DEVICE-ONLY-AT-FULL-CONTROL-WITH-NO-VIEW-ONLY-LEVEL`).
Every pairing writes `console` into the device's record in
`gateway/devices.json` (`harness gateway pair` takes no `--tier`), and a stored
row holding any other word is no device: the handshake refuses it and its
holder pairs again — no migration. `authorize_call` still compares the tier the
record holds against the tier the verb DECLARES (a `console` device runs read
and console verbs alike); the METHOD tier `read` stays, and means a verb that
writes nothing. Nothing local moved: `local_console` and `stdio_owner` are
grandfathered exactly as A3 left them, because a device's authority was added
BESIDE that set rather than folded into it — two callers whose authority comes
from different kinds of fact should not share one membership test. A caller
the transport could not place (`unknown`) is refused every verb, reads
included; no transport produces one today
(`tests/agent_runtime/test_no_transport_hands_the_dispatcher_an_unplaced_caller.py`).

**A PEER is refused by an allowlist rather than by a tier** (Stage 6, §1.2).
`PEER_METHOD_ALLOWLIST` was `{peer.ping, peer.agent_chat.execute}` (Stage 7
widened it by one, §1.3, with the reason in a comment beside the set; the
same-account pairing lane and P4 took it to six — §1.2 names them — and D1.07's
`peer.agent_chat.cancel` to seven) and the
arm runs before the read-tier
arm — which is open to every placed caller, so a peer evaluated after it would hold
this runtime's entire read surface including verbs nobody has written yet. The
choice of an allowlist over a third tier word is about what happens as the
registry GROWS: a tier comparison admits every future verb declaring that word,
where a membership test admits nothing it was not edited to admit. So canon 06's
exclusion holds by construction, and the test that pins it iterates
`method_names()` rather than naming `runtime.agent.create` and
`runtime.agent.retire` — a rule pinned by two literals stops being pinned the
moment a third verb arrives.

`peer.ping` itself declares `read`, and that is not a lie to device or console
readers. The map answers what a call WANTS, never what a connection HOLDS, so a
verb that reads no store, writes nothing and mints no id belongs with
`runtime.office.get`; any paired device may indeed call it. The allowlist
NARROWS the peer lane and does not widen this row. A third tier word only one
caller kind could hold would put a value in the map every existing reader must
be taught to ignore.

`peer.agent_chat.execute` declares `console` by the same rule read the other
way: a chat turn runs an agent with tools, so anything softer would be a door
around `console` — the same answer `runtime.chat.message` gives. The tier is
still not what admits a peer, and the verb refuses a non-peer caller with its
own `peer_identity_required` rather than `scope_denied`: the chokepoint DID
admit a console caller, and it is the VERB that has no provenance to run under.

**Both `runtime.media.*` verbs declare `console`, and this is the row where the
one-line rule does NOT decide it** (gateway Stage 8). Neither mutates anything,
so the rule as stated would put them with the reads. They are `console` for two
reasons the rule does not cover. Handing a caller the raw BYTES of a file on
this machine is an EGRESS, not a read of the level, and a `read` declaration
would hand the bytes to every caller a read verb answers — a peer's allowlist
aside, the gate would no longer be the place that says who may pull files off
the disk.

This table used to be a list of ten LINE NUMBERS. Two of them (`2055`, `2115`)
had already rotted by 2026-08-27 — a slice landing above them moved both — while
the sentence around them still read as verified. A method name is what a client
sends and a handler name is what `@method` binds it to; neither moves when
somebody edits the function above.

Both follow one discipline: **a set plus an integer.** The set grows when a verb
is added — a client only ever sends a verb it FOUND — and the integer moves only
when an existing verb's shape changes incompatibly. Beside them the `rpc` block
carries `revision` (`RPC_REVISION`, `serve_rpc/protocol.py`, ledger there): it
rises by one whenever an answer gains something a client is built to rely on or
changes shape in place, and never falls. A client keeps one floor and tells its
user to update the harness below it; a manifest without `revision` is revision
0. `ops` is answered **per
transport** because the answer genuinely differs: `shutdown` is the stdio
owner's verb and is refused on the socket, so `OPS_STDIO_ONLY` (`:289`) is
unioned in only for stdio, and the block names the transport it describes so a
cached copy cannot be mis-applied.

#### Agent Map at revision 17

`runtime.office.get`, the subscription baseline and the items in a
`runtime.agent.create` receipt share `agent_runtime/office/defaults.py::office_item_wire_row`.
Each item carries its owning `actor_key`, `actor_kind` and actor `revision`.
An unknown stored kind reads as null. Never infer it from a desk or its address.

For a held actor, read `conflict_review_versions[actor_key]` alongside
`conflict_kinds[actor_key]`. Only keys with a version are actionable.
Pass that opaque string as `review_version` to `runtime.office.resolve_conflict`.
Missing or blank input is invalid. A changed hold returns 4090
`stale_review_version` with `current_review_version` (null if unusable).
Refresh and review again before deciding. An already consumed hold returns
4001 `conflict_not_found`. See `agent_runtime/office/conflicts.py::resolve_conflict`.

For level, map and prefab set and clear, omitted `expect_sha256` remains
unconditional, null requires absence and a digest compares the exact stored
bytes. A mismatch returns 4090 `sha256_mismatch` with `current_sha256`.
`agent_runtime/realms/sync/realm_sync/document_family.py::DocumentStore` and
`apply_document_pull` share one file lock per destination from local read through
write, clear or conflict parking. Pull compares semantic hashes under that lock.
Clearing is local. A later pull can restore a still-published document.

#### Prompt accounting for one capture

`runtime.prompt_context.chat` selects the latest capture for the holder and chat.
`runtime.prompt_context.show` selects an exact context ID, including an archived one.
Both return `read_revision` even on a miss. Compare it only within a connection
and query. Both check the reader before projecting detail and enforce the 900 KiB
reply limit including the breakdown.

`agent_runtime/prompt_observability/context_store.py::_publish_capture` serializes
writes to the shared index. First publication determines the capture's position.
`capture_revision` advances within the holder and chat on each published version,
including late metering. Compare revisions for updates to the same capture.
A higher revision of a different capture does not select the latest turn.
The next write after an interrupted publication reconstructs order and high
water marks from the records. A latest publication or enrichment tells the
chat's readers `runtime.lists.changed` with kind `chats` and change `context_changed`.

`agent_runtime/prompt_observability/context_budget.py::capture_answer` derives
`breakdown` in tokens from that row. `total` describes one model request and
`window` describes capacity. Each amount carries `state`, `value` and `basis`.
Measured first-call usage takes precedence over estimates. An unavailable
amount has a null value. Coverage can be partial even with a measured total.

Each item gives its source `id`, optional `parent_id`, `tier`, `relation` and
`amount`. Only `partition` entries describe disjoint spans. `contains` groups
detail such as system blocks. `reference` links overlapping evidence such as
file contributions, layers and individual tool sizes. Never add these to the
partition or subtract estimates from the meter to infer missing history.

#### Retry decisions on saved chat pages

`runtime.persona.chat.history` and `runtime.operator.conversation.read` return a
serve-local `read_revision` and one `retry_offer` on the decision row of a turn.
Compare the read stamp only within one connection and query. The history
digest and pagination cursor remain independent. Refresh the affected page
on the chat's turn settlement notice.

The offer carries `action`, `retry_of` and `reason`. A positive offer names the
logical request ID and has a null reason. `retry` applies to an interrupted,
provider-refused or budget-exhausted marker without a successor. An explicit
`turn_model` is required for `redo_on_model` on the latest delivered reply.
A failed redo leaves its original eligible. A delivered replacement supersedes
it. Send either action with a fresh request ID. A negative offer has action
`none`, null target and a reason such as `wrong_root`, `in_flight`,
`attachment_missing`, `not_latest` or `superseded`.

`agent_runtime/chats/sessions/persona_chat_history/messages.py::RetryAdmission`
checks lineage beyond the page and resolves stored attachments again. The
send path repeats the decision under the root lease in
`agent_runtime/chat_turn/engine/turn_pipeline/chat_turn_commit/admit.py::_admit_retry`,
including queued sends. Only the successor stores `retry_of`.

#### Root chat missions at revision 15

Contract 1 adds one console method, `runtime.mission.list`. The saved chat feature owns the
projection in `agent_runtime/chats/sessions/mission_list.py`. A mission exists while its saved root
holds a goal, including a done goal. Clearing it removes the mission. Its ID is the root session ID,
its title is the goal text and its members are the exact instances linked by `goal_id`. Zero members
is valid. The existing Identity instance edit checks the goal and its audience at preview and apply.
An empty string unlinks. A missing, cleared or inaccessible goal returns `goal_not_found`.

Supply `install_id`, the viewer's `client_scope` (paired transports bind it), and optionally
`workspace_id`. Only an unscoped operator can read across accounts. The chat ownership rule admits
the viewer's own and ordinary untagged roots. Filtering precedes ordering, paging, counts and pulse.
The workspace comes from the root holder, never the selected desktop workspace.

| Mode | Selection |
| --- | --- |
| `operational` (default) | All visible missions |
| `attention` | Only missions requiring attention |
| `exact` | Require `workspace_id` and `mission_id`. Optional `expected_item_revision` guards navigation. No paging. |

List modes accept `limit` from 1 through 100 and an opaque `cursor`. With neither workspace nor
limit the page contains the five most recent matches ordered by urgency. Otherwise the most urgent
comes first, then latest activity and ascending mission ID. The default page size is five. Restart
from the first page on `stale_cursor`. A changed exact row returns `stale_item`, and an absent or
inaccessible one returns `mission_not_found`.

The answer contains `scope`, UTC `generated_at`, integer `revision`, `fresh`, `complete`,
`next_cursor`, `summary` and `items`. Compare revisions for the same connection, account and query.
Discard older answers even when they finish last. Reset on reconnection. A successful page is fresh.
Only the last page is complete. A required read failure returns an error with `complete=false` and
`fresh=false`, without rows or totals. Keep the previous display stale and retry.
Summary covers the full selection with mission, agent, attention, active and unknown counts and
a pulse of `attention`, `active`, `unknown`, `ready` or `empty`.

Each item carries `install_id`, `workspace_id`, `mission_id`, `item_revision`, `title`, `agent_count`,
`phase`, numeric `urgency` (zero first), `needs_attention`, `next_action` and `target`.
The live goal, its running attempt, questions, approvals and linked agents determine the phase.
Urgency increases in priority from ready to unknown, finalizing, in progress, blocked, failed and
awaiting input. The last three require attention. Unknown has null attention and no action.
For `open_console`, the target repeats both scope IDs and gives the exact `persona_id`,
`persona_instance_id` and root `session_id`. Never move a chat or pick another seat.
An archived or retired destination yields `none` and null target.

The existing subscribed list follower coalesces goal, member and phase changes between observations.
`runtime.lists.changed` sends `kind=missions` and only the two scope IDs to readers of the affected
root. Refresh the list on subscription and on a matching notice. The notice contains no chat content.

#### Realms at revision 14

Require contract 1, revision at least 14 and membership in the advertised method set. The sole added
method is console-tier `runtime.realm.sync.history`. Revision 14 clients must refresh after a stale
comparison and obtain a new decision from the user. Missing comparisons fail with `invalid_request`.
The method manifest and `agent_runtime/realms/membership/requests.py` enumerate the accepted fields.

* Bootstrap `runtime.realm.get` with `install_id,realm_id`. Send those same IDs, an explicit
  `workspace_id` (null for the realm or the exact live member), and the returned
  `binding.binding_revision` as `expected_binding` on sync, agents and realm skills. Read the
  returned `scope,binding,effect`. Transfers and History always concern the realm. Adopt targets
  one installation and server. Revocation targets the installation and realm, with a timezone-bearing
  event time for membership loss. Automation settings belong to Eternia.
* History reads the cached subtree versions reachable from local and upstream tips. Request
  `limit` 1–100 (default 50) and pass the returned opaque `next_cursor` unchanged with the same
  limit and scope. `tracking` is absent or cached. `local_head,upstream_head` are independently
  nullable. Rows carry the full SHA, author time, author, both head flags, changed paths, count and
  `paths_complete`. Up to 100 paths per version and 500 versions per walk. A null cursor with
  `complete:false` means the window ended. Paths are display facts.
* `sync.status` supplies `actions,holds,sync_revision,last_pull_outcome`. Pull, publish and revert
  take `expected_sync_revision,dry_run`. Publish, revert and resolve require `yes:true` to execute.
  Revert requires one of `all:true` or 1–200 items even with a History `to` SHA. Publishing
  distinguishes preview, unchanged, committed locally and pushed. Only an acknowledged push counts.
  Workspace badges and aggregate unpublished use the same workspace change assessment.
* A pre-generation broker binding needs a successful live adoption refresh from its recorded
  owner before review. Other callers, previews and ordinary reads cannot establish its stamp.
* `sync.resolve` accepts only a live hold's `family,key,expected_hold_revision` and `take`
  local or remote. Open a workspace record in its own workspace. The only families are `record`
  and `profile_file`. Use the returned fields, profile, destination, artifact kind and offers.
  A changed preimage refuses with `row_changed`. A skill folder uses Git conflicts and drift.
* `agents.show` returns the authoritative selection, pinned references, missing IDs, published
  eligibility and Identity definitions. `agents.set` requires `expected_selection_revision,dry_run`
  and exactly one of `workspace:true`, `none:true` or 1–200 `agents`. Each entry carries
  `subject,expected_profile_revision` or preserves an existing unresolved `persona_id,missing:true`.
  Identity revision 13 owns independent copies. Saving and publishing remain separate.
* Status and pull share the durable last-taken outcome. Only a completed live pull returns
  `taken:true`. Unknown, unavailable, pending and incomplete receipts convey no binding verdict.
  For a taken receipt use the install, realm, binding, sequence, head and graph scopes recorded
  at adoption. Read `outcomes.flow_graph_sync.binding_scan.complete` before interpreting any
  unbound node triples. A failed scan leaves bindings unknown, including in Agent Flow.

#### A realm member who may only pull runs nothing, at revision 25

Contract 1 keeps the same 473 methods. The names here omit `runtime.`. Owner ruling 2026-12-18 ("in a shared
realm read only means read only"; row
`RT-PKG-A-REALM-MEMBER-WHO-MAY-ONLY-PULL-STARTS-NO-DISCUSSION-RUN-ON-THE-REALMS-AGENTS`).

* In a workspace whose realm has a server, `discussion.table.save`, `.preset.save` and every other discussion
  record write, `discussion.run.start`, `.run.start_room` and every run command (`run.send`, `run.stop`,
  `run.member_model`, ...) need the asking account's `publish` in that realm. A member who may only pull is
  answered `workspace_not_found` (`error.data.reason`), as for a missing workspace; its reads (`table.list`,
  `run.list`, `run.get`, `run.active`, `subscribe`) are unchanged. A room whose owner lost `publish` takes no
  next turn (the turn is cancelled and the room pauses). A membership the backend could not check is
  `membership_unavailable`, never a refusal.
* A local instance (no realm, or a realm with no server) is unchanged: every paired account reads it, places
  discussions and starts runs; only this computer's operator changes the workspace itself.

#### Account chats on a channel, and operator-only local writes, at revision 24

Contract 1 keeps the same 473 methods. The names here omit `runtime.`.

* `operator.channel.list`, `.get` and `.deliveries.changed`, read by an account, carry only the chats the chats'
  one owner rule opens to it (its own and untagged ones, as `persona.chat.list`). An agent whose bound chat is
  another account's answers with no chat: `session_id` null, a conversation with no chat's title, no `history`,
  `trace` or `dispatch_deliveries`, and the channel id `<persona>::<instance>` instead of
  `<persona>::<session>`. Take the channel id from the list the reader was answered, never from another
  account's. A delivery into another account's chat is not pushed. The operator's channels are unchanged.
* Owner ruling 2026-12-18: a workspace no account owns (no realm, or a realm with no server) and an agent or
  chart placed in no workspace are changed only by this install's operator. A write by an account on any
  other connection is refused exactly as for a missing one: an agent's context file in such a workspace is
  served read-only (`writable: false`), and the in-process chart write answers `scope_denied`. Reads are
  unchanged: every paired account reads it. An archived workspace still answers `workspace_archived` to the
  operator. A realm member's write to its realm's workspace is unchanged.
* The operator is a fact about the connection, never a parameter: this computer's own console (the serve-token
  hello) and pipe, whether or not the call names `client_scope`. A paired device and a granted computer are
  never the operator, and naming no `client_scope` makes no caller one. The console signed in as an account
  is the operator for the workspaces no account owns (`flow.apply` over a local agent applies), and otherwise
  answers by that account: its chats, a realm workspace's membership and its channels' chats are that
  account's. Only the console naming no account reads every chat.
* A discussion sits in its workspace with read intent: its tables, presets, rooms and runs are its owner's
  records, so any account starts one in a local workspace it reads (revision 25 narrows a server realm's). Its records keep their owner rule: no account reads another's. Saving a member's model as
  the agent's default writes the agent's own record, so in a workspace no account owns only the operator may
  (`scope_denied`). `run.list`, `run.get`, `run.active` and `run.stop` without `client_scope` are the
  operator's alone; from any other connection they answer `scope_denied`.

#### Account-scoped workspace reads at revision 23

Contract 1 keeps the same 473 methods. The names here omit `runtime.`. Owner ruling 2026-12-18: a local
workspace is readable by the operator and every account paired to this install, archived or not; a workspace
in a server realm needs that account's live membership.

* A read that names a workspace, realm, board, operator channel or agent the asking account may not read is
  answered exactly as one that does not exist (`not_found`, `found: false`, `agent_not_found`,
  `workspace_not_found` or `instance_not_found`, each method's own). A membership the realm backend could not
  answer is `membership_unavailable`; retry, never treat it as "not yours".
* Lists built for an account hold only its rows, filtered before `limit` or the 5-newest cut, and say
  `complete` (false when any membership was unknown): `workspace.list` (scope `kind: "account"`),
  `realm.list`, unscoped `board.list`, `operator.channel.list` and `persona.list` (placements and unlisted
  agents). A decoder that accepts only `kind: "install"` must take `"account"`.
* Steering names only parents, and charts, the account may read. An agent placed in no workspace is the
  operator's alone. `persona.instance.resolve` answers an alias of an unreadable agent as itself.
* `lists.changed` (workspaces, realms, agents), `operator.channel.deliveries.changed` and the
  `persona.instance` and `office` watches reach only a reader of the workspace, rechecked at delivery.
* Every such read publishes `client_scope`: a paired device is the account its pairing bound whether or not it
  names one, and naming another is refused. `account_fence.READ_ACCOUNTS` declares whose facts each read-tier
  method answers. The operator's answers are unchanged, except that a missing `workspace_id` is `not_found`.

#### Agent Identity at revision 20

Contract 1 keeps the same 473 methods. The names here omit `runtime.`.

* `persona.instance.list`, `persona.instance.detail` and the `persona.instance.changed`
  notification carry `status`. Use that word directly. It counts live turns, preserves
  a working agent's blocked state and distinguishes completed, failed, idle and unknown.
* Detail carries the template's `profile_readiness`, `readiness_summary` and
  `default_model`. The seat's effective model remains on `persona_instance`.
* On `persona.list`, Resume uses `actions.open_console`. Only a single verified
  placement can supply its instance target. With zero or multiple placements
  the persona target has a null `persona_instance_id`. Respect `allowed` and
  `reason` even when a target exists.
* A shipped persona's `persona.get` value for `locally_changed` includes changes
  on any of its seats. Instance detail describes just that seat and its persona.
* Detail's `revision` belongs to the persona. Pass it as `expected_revision` on
  `persona.update_profile` (name or instructions) or `persona.set_skills`.
  Use `instance_revision` for `persona.instance.update_profile` (seat overrides).
  A direct persona profile write requires a revision. A signed review already
  binds one. Keep the precondition outside the reviewed intent. On conflict
  (4090, `stale_revision`, `current_revision`), reload before editing again.
* The editor profile's `effective_assignment` follows the persona live when the
  seat inherits. The seat's `assignment` and integer `character_revision` remain
  the inputs for an appearance edit. Explicitly unassigned seats stay unassigned.

#### Agent Identity at revision 13

The two new methods are console-tier `runtime.agent.edit.preview` and
`runtime.persona.update_profile`. Other changes extend existing methods.
The frame and parity envelope are unchanged. All names below omit `runtime.`.
Read the registered parameter sets from the install's manifest.

**Resolve before selecting.** The agent rows of `persona.list`, `persona.get`,
`persona.instance.list`, its initial subscription, `persona.instance.detail`
and `agent.directory` carry `actions` and `impact`. Lists report
`hidden:{unresolved,elsewhere,collapsed,by_reason,complete}`. Incomplete counts
cannot prove absence. Each of `edit`, `copy`, `delete`, `place` and `open_console`
returns `{allowed,reason,target,requires}`. Use the returned target and
requirement. Actions are checked again at execution. Impact names `known`,
`reason`, `shared_across_realms`, `affects_other_realms`, `affected_realm_ids`,
`affects_other_personas` and `audience`. Null realm IDs withhold disclosure.
Unknown impact blocks affected edits. A seat edit affects its own seat.
A profile avatar can affect several personas.

`persona.instance.resolve` retains the spelling lookup by `persona_instance_ids`.
Exact resolution sends `{install_id,targets,client_scope?}` with 1–200 targets.
Use `{kind:"instance",persona_instance_id,persona_id?,workspace_id?}`,
`{kind:"placement",workspace_id,placement_id,persona_id?}` or
`{kind:"child",workspace_id,persona_instance_id,parent_instance_id,flow_graph_id?}`.
Each indexed entry in `resolutions` gives a status and either a verified target,
instance and parents or a reason. Only use `resolved`. Never choose a sibling
from recency, a stale actor, an alias echo or a matching name.

**Review one section.** A target contains `install_id`, `kind` (persona, instance
or profile), `persona_id`, `persona_instance_id`, `profile_id`, `workspace_id`
and `realm_id`. Keep nulls. Load with `agent.edit.preview({subject,client_scope?})`.
For profile assets use the persona's exact backing token with kind `profile`.
The result contains `target,profile,impact,decision,reason,choices,warnings,
review_token,expires_at`. The editor profile supplies the revision, names, focus,
goal ID, instructions, context, direct and effective skill pointers, character
assignment and revision, avatar handle, field scopes, reset risks, actions and impact.

Send the same subject with `expected_profile_revision` and
`intent:{method,params}` using the full native method name and its exact body
without control fields. Decisions are `allow`, `confirm`, `copy_required` and
`refuse`. A resettable shipped change warns `shipped_update_reset`.
A copy requires a second preview with `copy:{mode:"persona",name}` or
`copy:{mode:"new_seat",name,workspace_id,realm_id?,position?}`. The latter
places a new seat and keeps the source seat and chats. Only offer returned
choices. A move via `agent.duplicate` with `instance_id` requires separate
explicit review. Cancellation sends nothing.

Submit the original body and scope with
`review:{token,request_id,choice:"as_asked"|"independent_copy"}` to the native
method. A review lasts five minutes in the issuing process. Repeat the identical
request after a lost acknowledgement. A changed payload conflicts. On
`review_required`, `review_expired`, `review_stale`, `review_invalid` or
`stale_profile_revision`, refresh and review again. Never retry on another
target. A partial operation with `rolled_back:false` requires reconciliation
by its recorded IDs. Never infer that the whole editor saved.

| Native write | Scope and result |
|---|---|
| `persona.update_profile` | `persona_id` and exactly one of `display_name` or `instructions`. Empty instructions clear. Guidance is local to this install and enters new operator chats. Session rules stay separate. |
| `persona.instance.update_profile` | Exact `persona_instance_id` with name, `current_chat_goal`, `goal_id` or skill overrides. Clear is empty and inherit is null. Retains `updated_instance`. |
| `persona.set_context`, `persona.set_skills` | Persona switches and template pointers. Preserve supersession and unresolved pointers. |
| `character.assignment.set`, `character.assignment.restore_previous`, `character.appearance.set` | Match kind, ID and persona, expected revision and operation ID. Combined portrait and character changes require a seat. |
| `profiles.avatar.set` | Profile token, expected handle and PNG. Shared owner effects require review. |
| `media.context_file.write` | Resource ID, handle and text. Media checks the actual file under lock. A definition SOUL goes through the same review. |

Saved editor sections retain native result fields and add
`identity:{request_id,target,profile,changed_fields,idempotent_replay,copy}`.
Use the returned profile after each section. Refresh after partial failure.
Offers, reviews and receipts are scoped to the authenticated caller.

**One map gesture.** Create a new agent with one `agent.create` carrying
`persona_id,display_name,workspace_id,request_id,install_id` and optional
`source_instance_id,realm_id,placement_id,position,folder,skills,client_scope,
correlation_id`. The existing `idempotency_key` and `request_id` select one
reservation and are mutually exclusive. The request ID form echoes request,
install and realm IDs. Omitting workspace creates a template only. Place an
existing persona once with `agent.place`, workspace and `idempotency_key`.
Include review for protected overrides. Never follow scoped create with place.

A reserved intent precedes minting. Replay checks scope and ownership and
returns the same IDs with actor and skills freshness. An incompatible retry
returns `idempotency_conflict`. A failed skills phase keeps the placement and
permits a correction on its existing key. Placement compensation requires
durable ownership, unchanged identity and proof of actor absence under lock.
An uncertain outcome keeps recovery data. These stores can show intermediate
state during crash recovery.

**The push gate is `subscribe_lanes`, not `ops`.** `"subscribe" in ops` says the
op is dispatched; `"stream" in subscribe_lanes` says THIS lane is carried
(`SUBSCRIBE_LANES = ("stream",)`, `:295`). A runtime predating the advertisement
carries no `ops` key — read that as "undiscoverable, keep the existing lane",
not as a failure. The advertisement exists because a probe cannot distinguish
"too old" from "refused THIS subscribe": `unsupported_lane`, `draining` and
`already_subscribed` are all real answers a live lane gives (`:2595-2651`).

**A third block rides the same three frames, and it is not a manifest.**
`"install"` — `{install_id, display_name, state}`, resolved once per boot from
`agent_runtime/devices/gateway_identity.py` and echoed on `ready`, `hello_ok` and every
`version` re-ask — answers *which runtime you reached*, where `rpc`/`ops` answer
*what it can do*. It rides the greeting for the same reason they do: a client
that must ask a second question has a window in which it does not know, and from
the remote gateway's Stage 2 a client on another machine has no `runtime_root`
path it can interpret. It is a pair of strings, not a set plus an integer, so
nothing negotiates on it and its arrival moved no contract integer
(`SERVE_SCHEMA_VERSION`, `RPC_CONTRACT_VERSION` and `OPS_CONTRACT_VERSION` are
all unchanged by it). Three rules hold it:

- **It names; it never authorises.** The per-root `serve_auth` token proves a
  caller may talk to this runtime, and the device/peer tiers will do so remotely.
  An id that did both is how "I know your install id" becomes "I am you".
  Nothing secret is reachable from the block.
- **It states its own outcome.** `state` is `loaded` | `minted` |
  `error:<reason>`, so a runtime that could not write its identity is
  distinguishable from one that predates the lane — which absence alone cannot
  say. Same rule as `auth.token_file` and `socket.outcome`.
- **It is resolved at boot, not per frame.** A `version` re-ask echoes the block
  the greeting carried, so an operator rename mid-session cannot make a later
  frame disagree with the handshake a client correlates against.

The record is `<store_root>/gateway/install.json`, per store root and
mint-iff-absent — deliberately NOT `monitoring.install_id` (home-scoped and
rotatable by design) nor the telemetry `install_id` (an anonymity primitive).
The argument is in the module's own docstring; the staged plan is
`archive/remote-gateway.md`.

### 2.1 The `fetch` family — media by content handle (gateway Stage 8)

`runtime.media.index` answers `{contract, cap_bytes, truncated, artifacts:
[{handle, reference, kind, media_type, size_bytes, fetchable, remote, writable}], scanned: {logs,
declarations}}` and takes no argument but `correlation_id`. `writable` is stated on every row and
per caller (row `RT-FU-THE-FILE-LIST-SAYS-WHICH-CONTEXT-FILES-THE-CALLER-CAN-SAVE-BACK`): true only on
a local SOUL.md or AGENTS.md row (`agent_file_handles.context_file_writable`, the one predicate
`runtime.media.context_file.write` refuses by) for a caller the dispatcher's own gate would let run
that write; a display fact the write never reads.
`runtime.media.get` takes `{handle}` and answers `{contract, handle,
media_type, size_bytes, encoding: "base64", data}`.

**Three kinds, one handle table** (row
`RT-FU-A-DEVICE-DRIVING-THIS-ENGINE-OPENS-THE-DIFFS-AND-CONTEXT-FILES-ITS-AGENT-WROTE`). `kind` is
`image` (a chat's declared picture), `diff` (a patch call's diff artifact in the live
`patch_diffs` directory, the path its trace row names) or `context_file` (SOUL.md, AGENTS.md or
`.skills_prompt_snapshot.json`, as the newest prompt-context frames list them loaded), enumerated by
`agent_runtime/agents/profiles/agent_file_handles.py`, so a device driving this engine from elsewhere opens what the
trace and the Context Inspector show by path. `config.yaml` is never a row (it can hold inline
secrets; never served, owner 2026-11-22), nor are the memory files. An agent's safe settings reach a
device instead as the `settings` block of `runtime.persona.instance.detail` (read tier, owner
2026-11-22): exactly `{model, provider, toolsets}`, the one tuple
`agent_runtime/agents/profiles/agent_settings_summary.py` `SAFE_SETTINGS_FIELDS`, each read from its own resolver
(the turn's model precedence, the bound profile's toolset declaration), never a filtered config. All three kinds are served
at the verbs' `console` tier, the tier a chat's own history is read at. `peer.media.get` resolves
images only.

**Why two verbs.** A chat image reaches a client as a `MEDIA:<absolute path>`
line inside the message TEXT — there is no media field on any chat record and no
blob store under the store root — so the client's only pointer is a PATH, and it
cannot compute a content handle from one. `index` is the bridge: each row
carries the `reference` the client already rendered AND the `handle` it may
spend.

**A reference travels OUT and never IN, and that asymmetry is the security
story.** What comes back is a string the caller already read out of a message it
was allowed to read. What goes in is `sha256:<64 hex>`, refused by a regex
before the process constructs a `Path`, so there is no traversal surface — there
is no step that turns caller input into a path. A handle resolves only by
LOOKUP in a set the server enumerated itself.

**The scope is DERIVED, never registered** (`agent_runtime/devices/media_handles/`).
It is rebuilt per call from the chat live-log mirror
(`<head-home>/chat_live_logs/*.jsonl`), through that module's own
`capture_chat_live_log_root` rather than a second resolution ladder. There is no
handle registry to drift, and the per-file digest memo is keyed on
`(path, size, mtime_ns)` so a rewritten file mints a new handle instead of
serving the old one's bytes.

**Two bounds beyond reachability.** Only files whose extension is in the image
set ever become handles — `MEDIA:` is a line the MODEL writes, so reachability
alone would put `MEDIA:~/.ssh/id_rsa` in the namespace; the allowlist makes a
credential unrepresentable rather than rejected. And `MAX_FETCH_BYTES` is 5 MiB,
which is `gateway/platforms/api_server.py`'s `_MEDIA_DATA_URL_MAX_BYTES` reused
rather than re-decided: the same question about the same protocol. Consequence,
stated rather than hidden: video and PDF have no handle at all.

Refusals branch on `data.reason`: `handle_invalid` (where a path-shaped argument
lands), `unknown_handle`, `artifact_too_large` (carrying `cap_bytes` and
`size_bytes`), `artifact_unreadable`. No ranging exists, because no artifact
measured on this machine exceeds the cap.

**`PEER_METHOD_ALLOWLIST` was not widened**, so a paired install is refused both
verbs by construction — the property the iterated registry test asserts about
the rule rather than about names. Cross-install media is an open row.

**The proxy arm's dial is off the reader loop (2026-09-02).** Stage P4 shipped
it inline and filed the cost: a handle that resolves to a `RemoteMediaArtifact`
made this loop wait on another machine's power state — up to
`media_proxy.PEER_DIAL_TIMEOUT_SECONDS` to give up dialling, up to
`PEER_READ_TIMEOUT_SECONDS` more if the far install accepted and then went
quiet — with every other request from that client queued behind it. The fetch
now goes to the SAME worker pool the chat lane uses, through
`RpcContext.spawn_reply`, and the finished frame is emitted from the worker on
this request's own `id`.

The seam is `spawn_chat_turn`'s argument made general: a chat turn hands the
pool a whole request and acks, this hands it the TAIL of one — a callable
returning the frame the handler would have returned. A handler that takes it
returns `serve_rpc.DEFERRED`, and the dispatcher's one job is not to write that
sentinel (`serve_rpc.is_deferred`). Three things deliberately did not move: the
frame (byte for byte, refusals included), the bound (`media_proxy`'s two
timeouts stay the only clock — a watchdog on the reader would be a second one,
and the long-run lane's rule is that work is bounded at its source), and the
LOCAL arm, which never dialled. What moved is arrival ORDER, which JSON-RPC
2.0 §6 already requires a client to tolerate and which this lane's own clients
already do (`media_proxy._ask` correlates on `id` and skips the rest). The seam
declines while DRAINING — a drain is waiting for that pool to empty — and a
handler that finds it absent (a test-built context, a transport with no pool)
answers on its own thread.

**The ten `runtime.realm.*` verbs ride the same seam (2026-10-06, lane h-newchat-t1).**
`status` fetches the realm remote and walks every store for drift; inline, the launcher's
periodic poll held the reader loop from 01:25:01 to 01:25:04 local and the operator's first
chat send of a new chat was accepted only after it (`send_to_admit_ms=2564`, turn
`5377d205`). `agent_runtime/serve/rpc/serve_rpc/realm.py` now offers each verb to `spawn_reply` and
runs them one at a time among themselves (`_REALM_VERB_LOCK`), which is the serialization the
inline lane used to give them for free.

**`runtime.realm.publishing.push` publishes a ready-made folder to a realm's publishing repository (2026-11-16, `RT-REALM-PUBLISHING-PUSHES-A-FOLDER`, lane w1115e-ph).** Method-lane only, console tier. Params: `realm_id`, `folder` (an absolute path on the install hermes runs on), `credential` (inline: the backend's `POST /api/realms/{id}/publishing-host/credential` answer, the frozen v1 shape with `realm_id` = `publishing:<realm id>`), `branch` (default `gh-pages`), `dry_run`, `yes`, `paths` (additive, 2026-11-16, `RT-REALM-PUBLISHING-PUSH-SENDS-ONLY-THE-CONFIRMED-LIST`: the dry run's `paths` the player confirmed, a list of strings; required with `yes`, ignored by a dry run). A push goes up only as that list: the folder's list is built again at the push (the same skips and secret check) and, before the clone is touched, `yes` without `paths` is refused `confirmation_required`, and a list that differs is refused `publishing_list_changed` (conflict) with `data.added` (in the folder now, not confirmed) and `data.removed` (confirmed, gone), both sorted; a confirmed file whose content changed since the check still goes up (documented, not worked). It pushes the folder as it is, plus `.nojekyll`, as a fast-forward of the branch from its own clone (`paths.realm_publishing_clone_dir`), never the sync clone, after asking the backend's `sync_permission(…, "publish")` (`realm_membership.ask_backend_permission`). Result: the `realm_publishing_push` envelope `{realm_id, repository, branch, files, paths, changed, commit, dry_run}` — `paths` (additive, 2026-11-16) is the sorted list of the folder's relative POSIX paths that go up, `files` its count, `.nojekyll` (added by the verb) in neither; the dry run answers the same list the push copies (built once, `realm_publishing.push.site_paths`). What goes up (`RT-REALM-PUBLISHING-PUBLISHES-SECRETS-IN-THE-FOLDER`, owner RULED 2026-11-16): every hidden entry — a file or folder whose name starts with `.` (`.env`, `.git`, `.ssh`, …), at any depth — is left out, so a site's `.well-known/` is left out too (documented, not worked); so is anything matched by the folder's own ignore file, `.publishignore` (itself never published): one pattern a line, blank lines and `#` lines skipped, a trailing `/` matches folders only (and all inside them), a pattern holding another `/` is anchored to the folder's top (leading `/` dropped) and one without matches that name at any depth, `*` `?` `[…]` are case-sensitive shell globs, no `!` negation. What is still left and looks like a secret refuses the whole publish, dry run included and before the clone is touched, with `sync_secret_excluded` and `data.paths` naming the files: realm sync's `is_secretish_path` (`SECRET_PATH_MARKERS`) and `file_contains_secret_assignment` (token-shaped text), publishing's `SECRET_NAME_PATTERNS` (`.env*`, `id_rsa*`, `id_dsa*`, `id_ecdsa*`, `id_ed25519*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.jks`, `*.keystore`, `credentials.*`, `*.credentials`, `service-account*.json`, case-insensitive per path part) and a `-----BEGIN … PRIVATE KEY-----` block. Refusals (`data.reason`): `publishing_not_on_this_device` (conflict, not retryable; additive 2026-11-16, `RT-PHONE-REALM-PUBLISHING-SAYS-NOT-ON-THIS-DEVICE`: the install's realm sync runs the pure-Python git — config `realm_sync.git_backend: dulwich`, a phone — so there is no git program to publish with; answered first, before the folder or any git is touched), `publishing_not_connected` (no credential), `sync_secret_excluded` (the files in `data.paths`), `publishing_list_changed` (`data.added` / `data.removed`), `sync_auth_failed` (a credential for anything but this realm's publishing repository, or expired), the backend's `membership_denied` / `role_insufficient`, `sync_push_rejected`, `sync_remote_unreachable`, `invalid_request`, `confirmation_required` (no `yes`, or `yes` without `paths`). Code: `agent_runtime/realms/publishing/realm_publishing/`.

**`runtime.realm.revoked` records backend `realm.revoked` (2026-10-18, lane w2-realm).** Hermes
holds no realtime subscription and no credential between calls, so the launcher, which receives
the durable `personal:` event, forwards `{realm_id, reason}` (the backend's `RealmRevokedReason`).
`agent_runtime/realms/sync/realm_sync/revocation.py` writes `realm_sync_state/<realm>.revoked.json`: the realm
and its local data stay, the snapshot's realm `sync.revoked` carries `{reason, revoked_at,
host_state}` (`host_state` true for `git_host_unbound`), and every credentialed sync verb refuses
`realm_revoked` (not retryable) before any network call — `status` degrades to its local half. A
re-adopt lifts the mark. Method lane only; it rides `_REALM_VERB_LOCK` with the ten. The credential
mint's permanent `409 realms.git_host_unbound` / `409 realms.git_host_binding_lost` are forwarded
through the same verb (`reason` may be either `error.code`, `BACKEND_REFUSAL_REASONS`) and become
host-state marks — never `sync_remote_unreachable`, the retryable 503's word. No `realm.granted`
follows a reconnect, so a host-state mark is lifted by the next call carrying an admitted credential
(the mint re-verified the binding); a membership mark is lifted only by a re-adopt.

**A member-access `realm.revoked` makes the realm local (2026-11-12, `RT-LEFT-SERVER-REALM-STAYS-LISTED`).**
Owner: after you leave a server, or are removed from it, its realm stays on your machine and becomes a
local realm. `runtime.realm.revoked` with any reason that is not the git host's state
(`MEMBER_ACCESS_REASONS`: every `membership_*`, `timeout_started`, `role_revoked`, `grant_removed`,
`ownership_transferred`, `realm_deleted`, `server_deleted`) calls `agent_runtime/realms/membership/realm_leave.py`
`make_realm_local`: the realm record drops `server_id` and `sync_manifest_ref`, the install-local record
`realm_sync_state/<realm>.shared_from.json` keeps `{server_id, server_name, reason, left_at}`, the
realm's own sync clone `realm_sync/_clones/<realm>` is removed at once (an older install's shared
`realm_sync/<server>` once no realm is bound to that server), the mark and
the cached sync state are cleared, and `realm.updated` `{change: "became_local", server_id}` is
appended. All member reasons, not only the three `membership_*` ones: the backend emits `realm.revoked`
once, on the grant diff, so a realm left bound after a lost role would get no second event when the
member later leaves. Owner ruling 2026-11-12, asked "Should losing your role or access also turn the realm
local, not only leaving or being removed?": "Yes, keep it wide". The verb takes an optional `server_name` (the caller's display name for the server)
and answers `{realm_id, reason, revoked_at, host_state, became_local, shared_from, rekey, rekeyed_to,
rekey_waits_on, stale}`; a repeat answers the first record with `became_local: false` (also once `realm_id` is the
id the local copy had before its re-key). It also takes an optional `occurred_at` (ISO 8601, the backend
event's time; naive is read as UTC, anything else is `invalid_request`): a notice older than this install's
binding of a still-bound realm (the realm's `created_at` — the adopt, a re-join's fresh realm included) is a
replay of an earlier binding's leave and changes nothing, answering `stale: true`, `became_local: false`
(2026-11-12, `RT-REVOKED-REPLAYED-AFTER-A-REJOIN-TURNS-THE-FRESH-REALM-LOCAL`; without it the replay turned the
fresh realm into a second local copy). With no `occurred_at` every notice is taken, as before; `stale` is
false on every other answer. `rekey` is the state of the re-key the leave owes (`owed` |
`running` | `done`; null on a git-host reason), `rekeyed_to` the local copy's realm id once it is `done`
(null before — the copy still answers to `realm_id`), `rekey_waits_on` what it waits for when it could not
run in this call (`turn` | `work_run` | `build` | `rename_blocked` | `serve`). The snapshot's realm row and the full `realm_row` (`realm show`, the archive verbs) carry `shared_from`
(null on a server-bound realm and on a realm that never had a server), and beside it `rekeyed_from`
(2026-11-12, `RT-REKEY-ID-MAP-FOR-ETERNIA`; plan `planned/rejoin-fresh-realm-2026-11-12.md` §8): null until the
local copy's re-key has run (`agent_runtime/realms/rekey/realm_rekey.py`), then
`{realm_id, workspaces: {old: new}, agents: {old: new}, at}` — the ids the copy had as the team's realm, and
when it took its own. From `at` on the copy has its own agents with empty chats; the team's agents and
their chats wait on this machine and return with a re-join. The same map is appended once as the event
`realm.rekeyed` `{realm_id (new), realm_id_was, at, workspaces, agents}`. A client follows the workspace map
for what it had open (active workspace, an Office subscription, per-workspace view state) and keeps anything
filed under an agent or a chat with the OLD id. How long a client shows "this copy now has its own agents"
is the client's own. Nothing is sent: the team's copy
is unchanged, and a later publish or pull is a local realm's. Archive then follows the local rules
(`realm_manage.py`).

**The leave owes a re-key, and a re-join brings the server's realm back fresh (2026-11-12,
`RT-REJOIN-PULLS-THE-SERVER-REALM-FRESH`; plan `planned/rejoin-fresh-realm-2026-11-12.md`).** Owner: "it
would be less buggy if it kept your local realm and then re-pulled the fresh one from the community server";
"it should be rekeyd as soon as you leave and checked for a rekey again once joined back". `make_realm_local`
records the re-key as owed (`realm_rekey/<realm>.json`, the id map minted from the realm as it is at the
leave) and `agent_runtime/realms/rekey/realm_rekey_triggers.py` runs it the first moment nothing is running: inside the
`runtime.realm.revoked` call itself when the serve is idle, else when its last turn ends, on a 20 s tick, and
at the next serve start before the socket accepts. Until it runs the local copy still answers to the team's
ids and shows the team's agents; afterwards it has its own realm id, workspace ids, board ids, board-minted
card ids and new agents of the same personas with empty chats (`rekeyed_from`, `realm.rekeyed`). What the
member adds after the leave was never the team's and keeps its ids.

`runtime.realm.adopt` (and the argv twin) for a granted realm this install still holds as a LOCAL realm —
its re-key owed or half done, or a realm left under a build that owed none — finishes that re-key first, so
the adopt creates the server's realm new, exactly as for a first-time joiner: the team's realm id, the default
workspace, nothing else until the first pull. It is never the local copy bound again; `shared_from` and
`rekeyed_from` stay on the local copy, which is how a client tells the two realms of one name apart. When the
re-key cannot run in that call the adopt is refused **`realm_busy`** (JSON-RPC conflict, `retryable: true`,
`data`: `realm_id`, `running` — `turn` | `work_run` | `build` | `rename_blocked` | `serve` —
`retry_after_ms`, and `blocked_step` for a refused rename) and NOTHING is adopted, for any realm of that
grant list. The first pull of the fresh realm puts the team's agents back before its mint door looks —
the ones the team still publishes, under the team's ids, so their chats (which never left this machine)
re-attach; an agent the team has since removed stays parked. The team repository's head is not moved by a
re-join, and nothing done while local is published by it. This machine's folder slots, env fills and Lens
watches moved with the local copy: the fresh realm's workspaces arrive with no folder bound, as for a
first-time joiner. Install-wide catalogues (maps, prefabs, persona definitions, skills) are not re-keyed:
the fresh pull meets this install's copy of an id by each family's ordinary pull rule, as for a member who
edited offline. A git-host reason
is unchanged: the realm stays bound under the mark described above. `runtime.realm.adopt` also converts
any realm still bound under a member-access mark written before this rule (`make_marked_realms_local`).

## 3. The mission-control stream

`agent_runtime/stream/session.py::stream_frames` (the whole function) was the single producer body.
It yields exactly one `hydrate`, then tails the event log from that frame's
`watermark.event_offset` (`_resume_offset`, `:305`) emitting `patch`, full-core
`delta`, and `heartbeat` frames. **An unknown resume position is not byte 0**:
`_resume_offset` returns `None` rather than folding a missing watermark key and
an explicitly-unknown one into `0`, because tailing from `0` replayed the entire
event log as fresh activity at the root of every Mission Control surface
(`:883-889`).

**Freshness backstop.** Every store mutation is supposed to append an event; a
write that slips the rule would freeze watermark-gated consumers forever, since
they drop same-offset re-hydrates. At heartbeat cadence the loop fingerprints
the scope/catalog state no evented store guards, and a fingerprint change with
no offset advance appends a synthetic `state.reconciled` that flows out as an
ordinary full-core delta (`_scope_fingerprint`, `:1194`;
`_append_state_reconciled`, `:1346`). SLO: staleness ≤ 2× heartbeat interval.
Every `state.reconciled` names a producer bug to fix at source.

| Frame | Builder | `schema_version` | Carries a core? |
|---|---|---|---|
| `hydrate` | `hydrate_frame` (`:223`) | 1 | yes — the full snapshot under `core` |
| `delta` | `delta_frame` (`:376`) / `delta_batch_frame` (`:393`) | 1 | yes — ONE core per batch |
| `patch` | `patch_batch_frame` (`:456`) | 2 | **no** |
| `heartbeat` | `heartbeat_frame` (`:328`) | 1 | no |
| `running_work` | `running_work_frame` / `running_work_section_frame` (`stream/frames.py`) | 1 | **no** — the `running_work` section alone (un-sequenced overlay, or sequenced for a `running_work_section` room) |
| `persona_chat_turn` | `persona_chat_turn_frames` (`stream/frames.py`) | 2 | **no** — one chat root's turn sections |

The chat lane's per-request protocol-v2 frames (`turn.start`, `segment.*`, `tool.*`,
`reasoning.summary`, `turn.end`, then `chat.final`) are not stream frames and have no row here;
their one additive turn-end pair — `reasoning_tokens` / `reasoning_ms` on `turn.end` and
`chat.final`, and on each history-replay `thinking_summary` message carried in the core's
operator-channel conversation — is doc 05 §2b. Every `segment.delta` carries `t_ms`: an int,
milliseconds since that turn's emitter started (`ChatProtocolV2Emitter._started_at`, monotonic),
stamped at emit, so a consumer can tell which hop bunches streamed text (launcher `MC-STREAM-CHOPPY`).

`persona_chat_turn` (plan h-turn1 §2 C1/C2) replaces the demote core of a batch
made ONLY of chat-turn events (`batch_turn_roots`: the three `persona_chat.*`
publishes and the chat-trace `run.*`; anything else in the batch, including
`gateway.peer.updated`, keeps today's core) for a subscriber that declared the
`persona_chat_turn` capability token (`patch_coverage.PERSONA_CHAT_TURN_CAPABILITY`).
One frame per root, chained: `base_offset` / `watermark` exactly as `patch`
carries them, so the client consumes the batch with it behind its gap gate. It
carries the root's `persona_chat_history` row (`null` with `omitted: true` when
the core's 50-row bound leaves the root out — `only_session_ids` narrows AFTER
that bound; the bound ranks by activity with every instance's bound chat pinned,
and emits the kept rows in creation order, `HistorySummary.activity_key`), its `operator_channel`, its `persona_instance` row
and `running_work`, each built by the core's own section builders over the full
instance list, so each equals the row a full core would carry. Not
`prompt_observability`, not `events`: they wait for the next core. A mixed room
gets the overlay and the demote core in one `fold_variants` envelope; the two
subscribers of one launcher share one read through `turn_section_reuse`
(position-keyed, as `demote_core_reuse`). A read that fails demotes the batch
as before. Receipt: `turn_section reason=<start|end|trace> root=… source=<built|reused> … executor=<worker|in_process|-> worker_pid=…`.

Every frame chat-history row (core and overlay, `persona_chat_frame_history`) carries `clarify_token`:
the chat's waiting question's token, or `null` (row `RT-FU-THE-AGENT-LIST-SAYS-WHICH-CHATS-WAIT-FOR-YOUR-ANSWER`).
A chat with a waiting question is always pinned into the frame, so a chat the frame lacks waits for
nothing; the question itself stays in `conversation.read` (titles only). A turn that asks or answers
moves it on its own overlay; a dismissal (`runtime.chat.clarify.dismiss`) appends
`persona_chat.metadata_updated` with `change_kind: clarify_dismissed`, a turn-batch metadata kind
beside `auto_title_updated`, so that root's overlay clears it.

With the resident snapshot worker bound, the sections are read IN the worker
(`snapshot.turn_section`, `turn_section_read.read_turn_sections`) on their own
thread beside any build; the serve keeps `running_work` and sends its chat-runtime
registry as an export (`runtime_registry.export_runtime_observations`), so a
worker-built history row (overlay or core) carries the serve's `runtime_state`.
A lost worker reads in process under `snapshot_turn_yield`, as before.

A new chat's open (the instance's `state.patched` upsert, never `created`, plus
`persona_instance.chat_opened`, beside the new root's turn) rides the overlay
only for a subscriber that ALSO declared `persona_chat_open`
(`patch_coverage.PERSONA_CHAT_OPEN_CAPABILITY`); every frame may carry
`evicted_roots` (absent when empty) — the top-ranked roots the history bound now
omits, one per root the batch names — which that client removes.

`hydrate` carries `core`, `identity_map`, `watermark`, and the parity envelope's
`completeness` / `drops` / `parity_warnings`. With the patch lane on it also
carries `delta_patches: true` — the signal to RETAIN this frame's raw core as
the patch base — and the ACCEPTED `fold_entities`, sorted (`:291-293`). Both are
absent when the flag is off, so a flag-off hydrate stays byte-identical.

`delta_batch_frame` carries the SAME core exactly once per drained batch — the
old loop shipped one `build_snapshot()` per event, a ~9MB rebuild per append.
Its shape is strictly ADDITIVE over the single-delta shape: `watermark`/`seq` at
the FINAL offset so a `>`-only sequence gate applies the batch once,
`entity`/`op` still the LAST event for pre-batch consumers, `events` +
`coalesced_count` the additions (`:396-412`). Cap `_DELTA_BATCH_CAP = 256`.

`patch_batch_frame` carries op-based wire patches and **no core**. `base_offset`
is the watermark the batch applies FROM — the client folds only when its held
watermark equals it, and a mismatch is a sequence gap → checkpoint resync;
`watermark.event_offset` is the post-batch offset the fold advances to
(`:456-510`). **A frame that advances a watermark must carry the state that
justifies it**, which `batch_carries_patch_rows` (`:424`) guards: coverability is
decided per event, so a covered domain event whose paired `state.patched` never
arrived is coverable ON ITS OWN, and the frame that used to ship was
`{"type":"patch","patches":[],…}` — the client advanced its watermark having
folded nothing, with no downstream gate able to see it. Five producer paths
reach that case, so the guard sits at the drain, and `patch_batch_frame` refuses
to BUILD it too (`:493`).

`heartbeat` is liveness only. `offset=None` is the honest heartbeat of a stream
that could not read the log's tail and must not be stamped `0`, which every
watermark-gated reader would take as a real cursor at the head of the log
(`:337-341`). A heartbeat whose offset is AHEAD of the consumer's last applied
state-bearing frame proves a frame was missed: keep the applied watermark and
rehydrate.

`running_work` (2026-10-01) is shipped by `StreamSession.flush` BEFORE the
batch's own frames whenever the batch carries a `persona_chat.turn_ended` —
one per batch, never per event, and not counted toward `max_frames`. Its
fields: `as_of_offset` (the drained offset the section was read after; `null`
is "unknown", never 0) and `running_work` (the same shape as the core's
`running_work` section). It carries NO `watermark` on purpose: it is an
overlay of one section on the held core, applied only when `as_of_offset` is
past the held core's offset and replaced by the next core, and it must never
move a consumer's sequence. Why: a turn-end batch can never promote (the event
is uncovered), so the finished turn left `running_work` only with the next
full core — 16.6 s after `turn_ended` measured live, a 10.2 s build queued
behind another. The office sink skips it (`_NON_OFFICE_STATE_FRAME_TYPES`).

Since 2026-10-19 (row `RT-EMIT-RUNNING-WORK-CHAT`, plan `archive/p10-turn-2026-10-19.md` §2) the
overlay also ships for a batch carrying a terminal process's `running_work.process_started` /
`running_work.process_ended` (`stream/frames.py::batch_changes_running_work_presence`; the old
`batch_changes_chat_turn_presence` name is an alias for one release). The pair is appended by
`agent_runtime/running_work/running/process_presence.py` from the additive upstream seam
`tools/process_registry.py::ProcessRegistry.add_lifecycle_listener` (spawn and FIRST finish, after the
checkpoint write; a held PR row in `planned/upstream-footprint-ledger.md`), installed by the plugin's
`register(ctx)` in every hermes process. A batch made ONLY of those events (and watchdog reconciles
whose `families == ["running_work"]`, `stream/frames.py::batch_is_running_work_only`) is expressed
whole by the section, so a room where EVERY subscriber declared the sixth token
`running_work_section` (`patch_coverage.RUNNING_WORK_SECTION_CAPABILITY`) is handed ONE
`running_work` frame carrying `base_offset` / `watermark` exactly as `patch` does (and
`coalesced_count`, no `as_of_offset`) instead of the demote core
(`stream/build.py::_turn_batch_frames`); the client folds the section whole and advances its sequence
on it. Some or none declared, or the read failed → today's demote core; there is no split. The
un-sequenced overlay still ships first from `StreamSession.flush` either way. Announced builds stay on
the full-core lane (RULED 2026-10-16: their writer is not hermes).

The section carries `pending_approvals`: each approval a chat turn of this process is waiting on, as
`runtime.operator.conversation.approvals` answers it (`id`, `command`, `description`, `choices`,
redacted) plus its `session_id` (`running_work/approval_presence.py`, row
`RT-FU-A-PENDING-APPROVAL-ARRIVES-AS-AN-UPDATE`). Raising one (the root's gateway notify,
`session_controls._notify_root`) appends `running_work.approval_raised`; its settle by any path (the
additive `tools.approval.observe_gateway_settle`) appends `running_work.approval_settled`. Both are
running-work events: alone they ride the section frame above; inside a turn batch they name no root
(`_turn_event_roots` answers `()`), so the turn's overlay, which ships the whole section, carries them.
Process-local like `live_turns`: a section read outside the serve lists none. The one-shot
`conversation.approvals` read stays.

The console method `runtime.operator.conversation.approvals` also accepts the
disjoint request `{scope: "install", install_id, client_scope}`. A paired caller's
account comes from the authenticated connection. The answer carries `scope`,
`install_id`, a serve-epoch `read_revision` reserved before collection and
`approvals`. Each authorized card has the existing safe fields plus `session_id`,
`persona_instance_id`, `persona_id` and `workspace_id`. Only observed native chat
queues are candidates. Foreign and unresolved identities are omitted. An
authorized queue failure gives `approval_inventory_unavailable`. The existing
size refusal applies to the whole answer. Room approvals keep their task and
generation checks on the discussion route.

Subscribe to `runtime.lists.changed` with `runtime.lists.subscribe`. A raise or
settlement announces `kind: chats`, `change: approvals_changed` to the chat's
readers. Refresh on that notice and reconnect. Discard earlier reads after a
notice or account change. Respond only on the exact chat via
`runtime.operator.conversation.approval.respond` with its `approval_id` and
choice. An expired request gives no evidence of who answered it.

`_delta_op` (`:1375`) is a four-arm table — `run.tool.*` / `run.progress` →
`chat.trace.appended`, `incident.*` → the source type verbatim,
`persona_assignment.*` → `instance.upserted`, everything else →
`event.appended`. `_redaction_safe_json` (`:1426`) makes payloads JSON-safe:
lists truncated to 200 items, secrets rewritten via the single-homed
`redaction.ENV_SECRET_ASSIGNMENT_RE`.

## 4. Patch frames and the fold negotiation

The producer half is the `agent_runtime/state_patches/` package. With
`read_model.delta_patches` on, a store chokepoint mutating a keyed entity
appends a `state.patched` event carrying a **wire-level op** — `upsert` (with
`changed`), `remove`, or `refresh` (`:96-98`). The projection is hermes': at
emit time the changed entity goes through the exact per-entity projection
`snapshot.py` uses, so the launcher folds projected fields verbatim and never
re-derives. One authority, no per-field allowlist (`:1-32`).

The lane ships ON — `SHIPPED_DELTA_PATCHES = True`
(`agent_runtime/store/runtime_config.py::SHIPPED_DELTA_PATCHES`). A config FAULT lands on
`FALLBACK_DELTA_PATCHES = False` (same module), off AND loud, because "emit a new
class of event from every store chokepoint" is not what a runtime should infer
from silence it could not read. Sizing is capped by
`EVENT_PAYLOAD_LIMIT_BYTES = 4096`: an oversized `changed` value becomes an
accounted `{"oversize": true, "bytes": N}` marker, and if the payload still
overflows the patch degrades to `op: "refresh"` — accounted, never a partial
merge the client cannot vouch for (`PATCH_VALUE_BUDGET_BYTES`, `:115-116`).

**Capability negotiation.** A consumer's fold is only as wide as its own entity →
core-section table, and a `patch` for an entity it cannot fold is strictly WORSE
than the `delta` it replaced — the consumer pays the patch and then a whole core
anyway. So it declares: `hermes harness stream --fold-entities a,b`
(`hermes_cli/harness_parts/parser/machine.py::add_stream`, parsed by
`agent_runtime/patch_coverage.py::parse_fold_entities_option`)
or `{"op":"subscribe","lane":"stream","fold_entities":[…]}`.
Rules, all in `agent_runtime/patch_coverage.py`:

- **Omitting the declaration means `HISTORICAL_FOLD_ENTITIES = {persona_instance,
  incident}`, not the empty set** (`:355`) — absence is what every fielded client
  sends and that set is exactly today's wire, so defaulting to empty would have
  demoted every connected client to full cores forever. An EXPLICIT empty
  declaration is honoured as empty (`normalize_fold_entities`, `:363`).
- **The shared producer accepts the INTERSECTION**, never the union
  (`accepted_fold_entities`, `:380`): one producer fans every frame to every
  subscriber, so a promotion must be safe for everyone in the room.
- **The accepted set is echoed, not assumed** — on the `subscribed` ack
  (`serve.py`) and again on the hydrate (`agent_runtime/stream/build_policy.py::log_stream_attach`). A client can be
  honoured for strictly less than it asked for.
- **A malformed declaration is REFUSED**, not read as absent (`subscribe_denied`
  / `invalid_fold_entities`, `serve.py`) — a client that meant to
  narrow and was silently widened back would get patches it cannot fold.
- A batch naming any undeclared entity is demoted IN FULL to a core-bearing
  frame; there is no partial patch frame (`_batch_frames_with_liveness`,
  `agent_runtime/stream/session.py::stream_frames`). The demotion bills `snapshot_build reason=demote`
  (`BATCH_REASON_DEMOTE`, `:64`), which makes a foldable update that paid for a
  whole snapshot greppable.

Negotiation makes a new entity POSSIBLE; it does not enable one. The producer
still emits `state.patched` only for entities its chokepoints cover.

**Frame-gating tokens** ride the same declaration channel and are intersected the same way, but gate
a FRAME rather than a patch row: `persona_chat_turn` (the fourth), `persona_chat_open` (the fifth,
a widening of the fourth) and `running_work_section` (the sixth, 2026-10-19, §3 above: a
running-work-only batch rides a sequenced `running_work` section frame). Every mixed pair degrades to
today's wire: an old client never declares a token and keeps its core; an old runtime ignores the
string.

**The `scope` entity, and the demote a pointer flip no longer buys
(2026-09-01, instant-workspace-switching WS1/WS4 — hermes `ffd540bf73`).**
`workspace.activated` / `realm.activated` are now covered:
`WorkspaceStore.set_active` / `RealmStore.set_active` append a paired
`state.patched` for entity `scope`, op `upsert`, whose payload is BOTH
pointers (`{active_workspace_id, active_realm_id}` — always both, because a
realm activate can move the workspace and two half-patches are two chances to
disagree). Before this, the cheapest possible state change demoted every batch
it rode in to a full O(world) core — measured launcher-side at p50 **8.76 s**
before the `active` flags flipped (doc 08 carries the figure). The coverage is
honest by a pinned audit: `snapshot.py` reads `active_id()` in exactly seven
places, all derivable from the two pointers, and
`test_scope_patch_coverage.py` (deleted with the frame's patch rows in `0c0eb2b031`) enumerates them by normalized source text so an
eighth reader fails with instructions rather than making the patch a lie. Skew
needs no flag: an undeclaring subscriber takes `span_not_foldable` → the
demoted core, per-subscriber. There is no `replace` op —
`FOLDABLE_PATCH_OPS = {upsert, remove}`, and a complete-row `upsert` IS the
replace. The same lane's WS4 gave the switch its accept verbs:
`runtime.workspace.use` / `runtime.realm.use` on the method lane, gated by
`call_authorization.LOCAL_CONSOLE_METHODS` — evaluated before every other
arm, so a paired device of ANY tier (including `console`) is refused; that
membership set, not the tier equality, is what enforces "a remote viewer
never parks the harness pointer" (the launcher plan's R-B). Both verbs share
one implementation with the argv CLI (`agent_runtime/workspaces/manage/scope_activation.py`);
neither joins `PEER_METHOD_ALLOWLIST`.

`runtime.workspace.assign_realm` (`console` tier; RT-WORKSPACE-REALM-ASSIGN-VERB) homes a realm-less
workspace: params exactly `workspace_id`, `realm_id`; the answer is the workspace row (`realm_id` now set)
plus `assigned` (false when that realm already owned it whole; a missing forward entry is healed and
answers true). It writes the workspace's `realm_id` back-reference, then the realm's `workspace_ids`
forward entry (lifting a delete-ledger entry for it), under one lock
(`agent_runtime/workspaces/manage/workspace_create.py::assign_workspace_realm`). Refusals ride `error.data.reason`:
`invalid_request` (-32602), `workspace_not_found` / `realm_not_found` (4001), and `workspace_archived`,
`realm_archived`, or `workspace_owned_by_other_realm` (4090). An archived destination leaves both ownership
records unchanged. An ownership conflict carries `owner_realm_id`: the workspace’s `realm_id` or another
realm’s `workspace_ids` already identifies its owner.

`runtime.realm.set_default` (`console` tier; RT-ACCOUNT-DEFAULT-REALM; argv twin `harness realm default <id>`)
chooses the account's default realm — where a workspace created with no realm lands. Params exactly `realm_id`;
the answer is the realm row plus `default_realm_id` (the resolved default after the write) and `changed` (false
when the pointer already named it). The pointer is one file beside the active one (`default_realm.json`) and the
write moves no active pointer. Refusals ride `error.data.reason`: `invalid_request` (-32602), `realm_not_found`
(4001), `realm_archived` (4090). The snapshot's top-level `default_realm_id` and both create doors read ONE
resolver (`agent_runtime/realms/membership/default_realm.py::default_realm_id`): the stored pointer while it names a live
(present, unarchived) realm, else `realm_default`, else the active realm, else `null`. `runtime.workspace.create`
and `harness workspace create` with no realm land in it (the row's `realm_id` says where); the conversations
workspace stays realm-less.

`runtime.realm.archive` and `runtime.realm.unarchive` (`console` tier; RT-REALM-ARCHIVE-RESTORE; argv twins
`harness realm archive <realm_id>` / `harness realm unarchive <realm_id>`) put an empty realm away and bring it
back. Params exactly `realm_id`; the answer is the full realm row (`archived` true / false) plus `changed` (false
when it already was — nothing checked, nothing written). Archive refuses, in this order, on `error.data.reason`:
`invalid_request` (-32602); `realm_not_found` (4001); and at 4090 `realm_server_bound` (`server_id` — the realm
comes from a server and is every member's: leaving the server is how it is removed), `realm_is_active` (switch to
another realm first), `realm_is_default` (the resolved account default — choose another first) and
`realm_not_empty` (`workspace_ids` — the workspaces in it that are not archived; archived ones do not block).
Unarchive refuses only `invalid_request` and `realm_not_found`; the realm's archived workspaces stay archived
until each is restored. Neither moves a pointer or touches a workspace; the write is `realm.archived` /
`realm.updated` (`change: unarchived`). `archived` is this machine's flag: realm sync neither publishes it nor
adopts it ([01 — System architecture](01-system-architecture.md) § "The realm ledgers on a pull"). The rules live
in `agent_runtime/realms/membership/realm_manage.py` (owner 2026-11-12: "realm must be empty", "same with the server realms", "you
need to remove yourself from the server to get rid of it").

`runtime.workspace.unarchive` (`console` tier; RT-WORKSPACE-UNARCHIVE; argv twin `harness workspace unarchive
<id>`) is archive's reverse: params exactly `workspace_id`; the answer is the full workspace row (`archived:
false`) plus `restored` (false when it was not archived — nothing is written). A restore lifts the workspace off
its realm's delete ledger and heals a missing `workspace_ids` entry, so a copy realm sync archived
(`workspace_tombstone_archived`) is not archived again by the next pull; it moves no active pointer. Refusals
ride `error.data.reason`: `invalid_request` (-32602), `workspace_not_found` (4001), `realm_archived` (4090, with
`realm_id` — the owning realm is archived). One implementation, `agent_runtime/workspaces/manage/workspace_manage.py`.

`runtime.workspace.move_realm` (`console` tier; RT-WORKSPACE-MOVE-REALM, RT-WORKSPACE-MOVE-OUT-OF-SERVER-REALM;
argv twin `harness workspace move-realm <workspace_id> <realm_id> [--confirm-leave-realm <id or name>]
[--credential-file <path>]`) moves a workspace into another realm — what `assign_realm` refuses as
`workspace_owned_by_other_realm`. Params `workspace_id`, `realm_id`, and optionally `confirm_leave_realm` (a
string) and `credential` (the launcher-brokered object the `runtime.realm.*` verbs take); the answer is the
workspace row (`realm_id` now the target) plus `moved` (false when that realm already owned it whole),
`from_realm_id` (the realm it left, null for a realm-less one), `active_workspace_id` (the pointer after the
reconcile) and `publish_owed` (the server-bound realms the move changed, in the order to publish them: the target
first, then the source — so the workspace is never absent from both remotes; empty for a move between local
realms). Writes under the assign lock: the workspace's `realm_id`, then the leave into every source realm — local
or server-bound: off `workspace_ids`, onto `deleted_workspace_ids`, so the player's other machines and a later
re-join keep the move ([01 — System architecture](01-system-architecture.md) § "The realm ledgers on a pull") —
then the target's entry in (lifting its delete-ledger entry). When the moved workspace was the ACTIVE one and the
active realm is not the target, the realm pointer stays and the workspace pointer falls to that realm's next
workspace (`reconcile_active_workspace_to_realm`), so the two pointers never straddle realms.

**A move OUT of a server-bound realm removes the workspace for the team** (owner 2026-11-12: build it, behind a
confirm that names the realm). Every member of the source realm who is not also in the target loses the workspace
at their next pull (their copy is deleted — kept archived when it owns local goals — and an edit they made to it
after the move is not kept); a member of both realms has it in the target. Two gates, nothing written when either
refuses: the caller may publish to the source realm (realm sync's own publish gate with `credential`, asked first
when a credential is sent), and the caller named the realm it leaves (`confirm_leave_realm` = the source realm's id
or its name, case aside). The move writes the leave into the source realm the way a delete does (off
`workspace_ids`, onto `deleted_workspace_ids`, a live lift superseded), and the pull keeps the mover's workspace
([01 — System architecture](01-system-architecture.md) § "The realm ledgers on a pull"). Moving it back lifts the
ledger. Moving INTO a server-bound realm needs neither gate.

**What waits for the publish is on the status read** (RT-REALM-STATUS-MISSES-A-WAITING-WORKSPACE-LEAVE).
`runtime.realm.sync.status` carries `workspace_changes`: one row per workspace file this machine's next publish of
the realm adds, rewrites or removes against the team's copy in its sync clone — `{workspace_id, name, change,
realm_id, realm_name, to_realm_id, to_realm_name}`, `change` one of `added` (new here, moved in or restored),
`changed` (a rename, an archive, its agent list), `left` (moved to the realm `to_realm_id` / `to_realm_name` name;
the team loses it at the publish) and `deleted` (the two `to_*` keys are null except on `left`). A row lights
`unpublished_changes`. A realm this machine has never published has no rows. The rows are the
publish's own set (`artifacts._workspaces_for_realm`, the delete ledger already subtracted) compared file by file
with the clone's realm subtree — `agent_runtime/realms/sync/realm_sync/workspace_changes.py`; both keys are additive and
absent-tolerant.

**What a pull would change is on the status read too** (RT-FU-A-REALM-STATUS-SAYS-WHAT-A-PULL-WOULD-CHANGE).
`incoming_artifact_counts` counts, by kind, the realm artifacts the team's copy (`@{u}`, refreshed by the status's
own fetch) holds differently since the clone's merge base with it — added, changed and deleted — each path classified
by the one path table (`families._kind_for_sync_path`), the paths the pull refuses (`is_secretish_path`,
`_is_hard_excluded_path`) left out and a skill counted once per package. Counts only, never a remote path.
`artifact_counts` stays the whole realm, for the sheet. No upstream or no merge base answers `{}`; a clone holding an
unadopted team commit (`behind` 0) answers `{}` too. Additive and absent-tolerant
(`agent_runtime/realms/sync/realm_sync/status.py::_incoming_artifact_counts`, the git port's `changed_between`).

`store_adopted` (RT-REALM-STATUS-READS-AN-UNADOPTED-PULL-AS-UNPUBLISHED) says whether this machine's store has adopted every commit its sync clone holds for the realm (`realm_sync/adoption.py`: the clone commit the last finished pull or the last publish's own commit recorded, against the newest commit touching the realm's subtree). False means the clone moved ahead of the store — a pull whose appliers did not finish, or a clone a read made before any pull — so `state` reads `behind` even when git's `behind` is 0, `unpublished_changes` is false, a workspace row that would read `unpublished` reads `behind`, and `publish` refuses `sync_not_adopted` until a pull adopts it.

`publish_changes` is the backstop under every family (RT-REALM-SLOTS-ADDED-WAIT-UNSEEN-UNTIL-A-HAND-PUBLISH): the
subtree-relative paths the next publish would add, rewrite or remove, by the publish's own compare of what it
would write against the clone (`realm_sync/publish.py::publish_set_changes`), sorted. Any path lights
`unpublished_changes`, so a family no row names — the workspace slot documents were one — still says it waits.
A family the status already compares by content in its own rows (boards, office, agents and their definitions,
canvases, skills, levels, maps, prefabs, Lens recipes, workspaces) is left to those rows: a member's pulled rows
differ in bytes only by `updated_by: realm_sync`. The realm record waits only when pulling the team's copy would
not leave this machine's record as it is (the pull keeps the authority fields, `sync_manifest_ref` and
`archived` local); the publish never lists a workspace on the record's own delete ledger, the rule the pull
applies (RT-REALM-MEMBER-TOLD-UNPUBLISHED-OVER-A-WORKSPACE-NEVER-SHARED). A slot document that differs only in a
machine's `machines.<id>` report is left out (owner RULED 2026-11-16: a re-probe alone stays in sync; the reports
ride the next real publish). A realm this machine never published has none. Additive and absent-tolerant.

Refusals ride `error.data.reason`: `invalid_request` (-32602); `workspace_not_found`, `realm_not_found` (4001);
and at 4090 `realm_archived` (`realm_id`), `workspace_archived` (restore it first), `realm_default_workspace`
(`realm_id` — a realm's default workspace and the reserved `ws_default` never leave),
`workspace_move_confirm_required` (`owner_realm_id`, `owner_realm_name` — the workspace is in a server-bound
realm and `confirm_leave_realm` is absent or names another realm; the client shows its confirm with that name and
re-sends), and the source realm's publish gate with `retryable`: `sync_auth_failed` (no credential, or one for
another realm), `role_insufficient`, `membership_denied`, `realm_revoked`, `sync_remote_unreachable`. The rules
live in `agent_runtime/workspaces/manage/workspace_manage.py::move_workspace_realm`; a client draws the refusal, it never pre-judges
one.

## 5. Attachment receipts

`log_stream_attach` (`agent_runtime/stream/build_policy.py::log_stream_denied`) writes ONE line per attachment to the
shared producer, at subscribe time, into the serve child's own `agent.log`.
Three call sites attach a reader to the same producer, and until this line
existed the log named none of them:

| Caller | `op` / `purpose` | Site |
|---|---|---|
| socket/stdio op lane | `subscribe` / `stream_lane` | `serve.py` |
| RPC office lane | `runtime.office.subscribe` / `office_patch` | `agent_runtime/serve/socket/office_subscription_registry.py` (`OfficeSubscriptions.subscribe`) |
| argv CLI | `harness_stream` / `cli_stream` | `runtime_commands.py:607-608` |

`op` is the call as the client made it, `purpose` is what the attachment is FOR
— neither implies the other. `pid` rides LAST here and on both build families
(`snapshot_build`, `snapshot_build_core`), so an attachment and the builds it
paid for join on one key instead of on wall clocks (`agent_runtime/stream/build.py::_is_one_shot`). It
never raises — an instrument must not be why a subscribe fails.

**Who paints the boot's one stale core is a property of the ROOM**, so
`stream_frames(wants_stale_first=…)` is stated by the caller —
`serve.py::_room_wants_stale_first`  reads the hub's two subscriber
tables at producer-build time, `_cmd_stream` (`runtime_commands.py:690`) states
`True`, default `False`. It cannot be re-derived inside the producer: the
subscriber attaching FIRST at boot is the RPC office lane, whose sink discards
every non-`office_actor` row, and measured 2026-08-18 two boots in three handed
the stale paint to that sink (`agent_runtime/stream/build.py::_build_with_liveness`).

## 6. The office push lane is a re-envelope, not a second derivation

`agent_runtime/serve/socket/serve_office_subscriptions.py` registers with the SAME
`StreamHub` every stream client uses, under a sink re-wrapping the frames it
cares about as JSON-RPC notifications. It adds no derivation, and three
consequences followed: one producer, so a patch cannot exist on one lane and not
the other; an RPC subscriber COUNTS as a subscriber, so the hub does not stop
producing under it; backpressure and drop accounting inherited whole (`:1-24`).
What crosses is decided by `state_patches.office_patch_scope`, the ONE authority
for "is this row in this workspace" — single-homed because it was not, and the
fork cost a silent drop when `office_surface` became promotable with a BARE
workspace id that failed the private "id under `<workspace_id>/`" restatement
(`:26-45`). A `hydrate` or `delta` means the batch was not patch-coverable, so it
becomes a resync notification; an UNKNOWN frame type takes the same branch
deliberately. Drops are typed, never silent: a subscriber outrunning its bounded
buffer gets `subscription_dropped` naming which of the two bounds tripped —
frame count or bytes — then is unsubscribed (`serve.py`).

## 7. The PUSH-vs-RPC boundary, and the fork boundary

**The 2026-08-13 ruling stands: this fork owns the better PUSH lane; upstream
owns the better CALL lane.** The push half is live-on-by-default —
`SHIPPED_DELTA_PATCHES = True`, the hub lane advertised on every greeting, the
launcher gating on `subscribe_lanes`. The call half deliberately mirrors
`tui_gateway`'s JSON-RPC 2.0 shape and error codes rather than minting a third
convention, and sits BESIDE the argv lane: a frame is claimed by the method lane
only when it names `jsonrpc` or `method`, neither of which an argv request has
ever carried (`serve.py`).

**A CLI verb reaches the live serve through ONE route** (cli-serve-route plan,
2026-10-16): `agent_runtime/serve/socket/serve_socket/cli_route.py::relay_argv` dials the
root's socket target, says hello with the root token, sends `{id, argv}` and
reads that request to its end, returning a typed `RelayOutcome` (`served`,
`no_serve`, `unreached`, `refused`). Whether a failure may run the verb in the
asking process is decided once, by `RelayOutcome.runs_locally(FallbackPolicy)`:
`READ` (`harness query`) falls back on anything; `WRITE` (`harness serve
settles rearm`) runs locally only with no live serve, and a live serve that is
unreachable or fails the request is a non-zero exit, never a second write;
`TURN_HANDOFF` (`mission-chat message`) runs locally only while nothing was
sent. Inside the serve the request id is bound (`current_serve_request_id`),
so the relayed argv runs store-direct there with no extra flag.

**The fork boundary is the reverse of the natural assumption: `agent_runtime/`
is not in upstream at all.** The check that proves it is a path filter, not a
judgement call — `git diff --name-only <baseline>..HEAD` minus
`^(agent/|agent_runtime/|hermes_cli/harness)` and minus
`^tools/(agent_chat_tool|mission_goal_tool)\.py$` — and anything it surfaces
needs a ledger row. Archived doc 17 carries the rows; doc 18 carries the merge
rehearsal that priced them — 59 conflicted files in its first table, 63 on the
same-day re-rehearsal (`:151-153`), and only one named by doc 17 either way, so
the next sync is not a two-file merge. One transport-relevant row:
`scripts/generate_agent_runtime_stream_fixtures.py` is fork-created and
fork-only by construction, and sat in upstream-owned `scripts/` with no row
until it was filed.

## 8. The launcher-side consumer contract

`tests/fixtures/stream_frames/` holds fourteen manifest-pinned files. The
EterniaLauncher repo commits **byte-identical copies** under
`test/fixtures/harness_stream/` and parses them through its real decode +
read-model pipeline (`mission_stream_contract_fixture_test.dart`). Verified
2026-08-22: the two `MANIFEST.sha256` files are identical. Seven are generated
by `scripts/generate_agent_runtime_stream_fixtures.py` from a **seeded isolated
runtime root** through the current production builders, never from a live store;
the rest are hand-maintained and validated by shape + live-classifier agreement
(`tests/agent_runtime/test_stream_patch.py`) because they demonstrate fold
semantics over entities the seeded root does not contain. `patch_remove.json` is
un-emittable today — the `incident.closed` remove fold, de-registered with its
last writer, kept classifying by
`patch_coverage.HISTORICAL_COVERED_DOMAIN_EVENT_TYPES`.

**Update rule: these fixtures change only in a cross-stack change that lands
hermes AND the launcher together** — regenerate, copy bytes, update both
manifests in the same change. Membership AND ORDER are compared before bytes by
the launcher's `tool/test_quality/check_producer_contracts.py` (that checker
lives in the LAUNCHER repo, invoked with `--hermes-root`), so a new row goes in
at the same position on both sides.

**The additive-only wire rule — why `sections_ms`-style keys must never ride the
parity envelope.** `sections_ms` rides the parity envelope, which rides the
hydrate frame, which is byte-pinned by these goldens AND by the launcher's
mirror. Two keys there for an observability nicety would be a cross-stack
fixture landing, and a hermes-only half of one is exactly the failure this repo
already paid for: hermes green, the launcher's byte-compare red on every push.
So the readiness-split attribution went to a LOG RECEIPT (`sections_top` on
`snapshot_build_core`) and `agents_readiness` kept its exact span, meaning and
key (`agent_runtime/snapshot/sections.py`). The same discipline keeps
`correlation_id` an UNREGISTERED optional payload key — the contract hash
derives from the registry rows alone, so registering it would shift
`decision_contract_hash` inside every generated core.

## 9. Delivery directives — a name that no longer describes a transport

`agent_runtime/running_work/dispatch/delivery_directive.py` is 222 lines with no wire surface. Its
transport-shaped half — a directive DECLARED on a goal-create request, stored on
the `Task`, executed at terminal settle by `ArchiveStore.archive_tasks` — went
with the mission lane; S24 swept the executors, the declaration path, and the
delivery-time patch capture that had no producer left. What remains is
`reap_orphan_worktrees` (`:38`), a capture-then-reap janitor driven by
`hermes harness worktree reap` and `harness doctor --fix`. Nothing is deleted
with an uncaptured diff: dirty candidates go to `<store_root>/wt_reaped_patches/`
under collision-proof exclusive-create names (`:162`). One registered event,
`worktree.orphans_reaped`.

## 10. MCP transport

MCP tool registration (`tools.mcp_tool.discover_mcp_tools`) is wired to the CLI
entry points that host a model turn against the operator's full MCP surface —
bare `hermes` / `chat` / `acp` / `rl`, plus `cron run|tick`, `gateway run`,
`mcp serve`. **`hermes harness …` is deliberately excluded and must stay
excluded**: the harness lane is a fast, deterministic control plane and cannot
pay an MCP connect budget on every command (`agent_runtime/mcp/lane.py:1-20`).
Admission is therefore per-RUN and per-PERSONA via
`register_mcp_servers({name: cfg})` over an explicitly resolved subset, and two
transport facts follow. Registration is **single-flight**, because
`tools.registry` and `tools/mcp_tool._servers` are process-global while a serve
process is multi-persona (`ThreadPoolExecutor(4)`) — interleaved admissions are
refused as `mcp_admission_lane_busy` rather than raced. And **the registry scope
lives with the transport session and the admission content, while the call budget
belongs to the run** (D1.01, owner ruling 2026-10-10, superseding R2's per-run
teardown): `agent_runtime/mcp/admission/resident.py` keeps an admitted server's
tools registered between runs while its session, its listed tools and its admitted
config are unchanged; `release_mcp_admission` unbinds the run's budget at every
admitted run's end and `drop_resident_scopes` is the explicit removal. Isolation
between personas is `resolve.py::scope_toolsets_to_admission`
(`agent_runtime/mcp/admission/resolve.py::resolve_mcp_admission`). Admission POLICY belongs to the
chat-lane doc. Relay hops are gated by `agent_runtime/running_work/dispatch/relay_policy.py` — one
authority, so in-process tool relay, CLI and serve transport get the same depth
/ cycle / budget answer from explicit envelope data rather than inference.

## 11. Wire value contracts — what a value MEANS (owner rulings 2026-10-15)

The launcher decodes one wire fact in several files; where those readers disagreed the
disagreement was a per-file policy with no hermes contract behind it. These rules are that
contract. Producer halves were pinned in `tests/agent_runtime/test_wire_value_contracts.py`, deleted with the frame's
patch rows and its `stream_frames` fixtures in `0c0eb2b031`; a rule here that outlived the frame is an
UNCOVERED SEAM until a test builds its producer again.

**11.1 Integers are strict (RT-WIRE-FACT-DECODES-DIFFERENT).** Every integer hermes puts
on the wire is a JSON integer: never a numeric string, never a float, never a bool. A
reader may refuse anything else and must not round or truncate a number into one. A value
hermes does not know is ABSENT (or `null`), never a sentinel it invents; a value a tool
reported is passed through as reported, so a tool's `exit_code` of `-1` (upstream's
terminal and code-kernel spelling of "no process exit") is `-1` on every lane, not absent
on one and `-1` on another. Gate: every integer-named key in a built hydrate frame and in
every committed stream golden is a JSON integer.

**11.2 An empty realm-adopt reply is a failure (RT-TWO-RESOLVERS-ANSWER-HARNESS).**
`harness realm adopt` succeeds with exit 0 and a non-empty `kind: list` envelope, even
when nothing was adopted (`count: 0`); it fails with a non-zero exit and an error
envelope. A reply with exit 0 and no payload, or a null payload, is therefore never
success, and every reader of the verb treats it as a failure. Gate: a successful adopt
of nothing still answers the list envelope.

**11.3 An absent status word is `unknown` (RT-MISSIONAGENTLOGSTATUS).** Hermes writes
a `state` on every persona-instance row (a `WorkerSessionState` value, `idle` by
default) and does not emit agent-log rows at all (the launcher derives them). So no
hermes row ever omits its status word, and a reader that finds none has no evidence of
anything: it reads `unknown` on every door, never `idle`.

**11.4 Local llama operation offers and settings.** `runtime.local_llama.status` answers
`offers` for `start`, `stop` and `config.set`, plus `models[].offers` for `load` and `unload`.
Each entry is `{offered, reason, detail}`. An open offer has two nulls. A refusal carries
the RPC's `error.data.reason` and `error.message`. A receipt lookup still gives current offers.

An offer describes admission of a fresh request with current guards. Load uses the saved
preset without replacement consent. A `replacement_required` refusal asks the caller to
name the resident model in `replace_model_id`. Overrides and explicit replacements are
checked on submission. A queued operation can still fail, including when applying a
configuration edit. Read the receipt for its outcome.

`runtime.local_llama.config.get` returns `constraints` keyed like `config`. Follow `items`
for lists and `fields` for objects. Bounds are inclusive unless marked exclusive.
`alternatives` adds literal values to an integer range. `less_than` refers to a load field
of that preset. The V cache's `requires` applies unless the selected value equals `unless`.
`values` describes what can be saved. Where present, `load_values` narrows that set for
loading and supplies `capabilities.supported_values`. The RPC checks live in
`tests/agent_runtime/test_local_llama_offers.py`.

## Invariants

1. **Parse per line, branch on `type`, ignore unknown fields.** Hub-vs-argv
   parity is a property of the DECODED frame, not the line — `harness stream`
   writes compact separators, `_FrameWriter` json's defaults
   (`test_serve_stream_lane_parity.py`).
2. **Every wire addition is additive**; byte-pinned frames move cross-stack.
3. **Observability never adds a key to a BYTE-PINNED surface** — an operator's
   number belongs on an `agent.log` line, not on the parity envelope the stream
   goldens and the launcher's mirror compare byte-for-byte. Additive keys on
   surfaces that are NOT byte-pinned are the deliberate exception: `phases` on
   the create RPC's result and on the turn record are both client-visible and
   both allowed (`agent_create_phases.py:14-21`).
4. **Absence and emptiness are different statements** — for `fold_entities`, for
   `watermark.event_offset`, for a heartbeat with no position. Collapsing either
   pair has cost a live incident each time.
5. **A frame that advances a watermark carries the state that justifies it.** No
   empty `patches` list, ever.
6. **A shared producer promotes on the INTERSECTION of its room's declarations**
   and echoes what it accepted; widening it may only name entities every
   fielded client already folds.
7. **The harness lane never registers MCP globally.** Admission is per-run and
   single-flight; the admitted scope stays resident between runs, scoped out of
   every run that did not admit it.
8. **`agent_runtime/` is fork-only.** Any edit outside
   `agent/ | agent_runtime/ | hermes_cli/harness*` needs a boundary-ledger row.
9. **A listener beyond loopback is opt-in per install, forever**; it is TLS-only
   (a certificate that cannot be minted means the lane does not open — never
   that it opens in the clear); and it accepts only per-device credentials. The
   loopback lane's host is not a knob and does not become one: widening exposure
   is a different listener with a different credential story, not a different
   value in `SOCKET_HOST`.
10. **A credential appears in exactly one frame, once** — the `hello_ok` that
    redeemed the pairing code that minted it. It is absent from
    `SocketConnection.payload()`, from every log line, and from `DeviceRecord`,
    which has no field for it by construction.

### Provider sign-in deadline projection

`provider_signin._Session.view` adds nullable `provider_started_at` and
`provider_expires_at`, both UNIX seconds, to `runtime.provider.signin.*` results.
`provider_browser_login.run_browser_login` forwards the same fields in an optional
NDJSON `expiry` event. The original registry `started_at` stays session creation;
its 15-minute cap is not advertised as the provider's code lifetime.

Optional `on_expiry` callbacks on the existing Nous/xAI/MiniMax/Codex helpers
report their provider response expiry. Codex browser login reports its actual
loopback callback timeout. Missing device expiry and Anthropic paste-code expiry
stay null. `tests/hermes_cli/test_provider_signin_expiry_downstream.py` proves the
deadline through each machine driver and the registry, plus unknown/invalid values.

### Provider account display projection

`provider_account._usage_view` and `providers/usage_lanes/serialize._serialize_usage_lane` emit
the same additive `account` block: `email`, `organisation`, and `plan` are each
string or null. Unknown stays null; account IDs and provider labels are never
substituted for account identity. Legacy `plan` remains available.

`provider_account_metadata.nous_usage_snapshot` reuses the existing portal report's
email/organisation and usage plan. `usage_snapshot` reads existing Codex credentials
without refresh and uses `upstream_doors.codex_account_claims` only when their
principal matches the usage snapshot identity. Codex email comes from that JWT's
profile claim; organisation stays null when not reported. The current Anthropic
OAuth usage reader provides no identity or plan; these remain null until a trusted
report supplies them. No new account endpoint or auth flow is introduced.

`provider_account_view.account_view` is pure; credential reads remain in fetch
code. `tests/agent_runtime/test_provider_account_metadata.py` proves transport
parity, nulls, secret exclusion, existing Nous projection and Codex account matching.

### Provider usage/reset contract

Two doors carry account usage, and both read upstream's own fetchers. Every
window is `{label, used_percent, reset_at|resets_at, scope}`: `scope: account`
means exhausting it exhausts the login, `model` caps one model family only
(upstream `AccountUsageWindow.scope`). Usage is a percent; no upstream fetcher
reports an absolute used/limit pair, so none is invented.

- `runtime.provider.usage` (`provider_account._usage_view`): one provider's
  provider-wide snapshot, fetched on call.
- The model facts (`session_model_catalog.session_model_facts`, so both
  `runtime.operator.conversation.models` and the native conversation reads) carry
  `provider_usage: {provider_id: usage}` — upstream `hermes_cli.inventory`'s
  `usage` block verbatim, cache-only with a queued refresh: `{windows}` for a
  single-account provider, `{accounts: [{id, label, windows, state, resets_at}]}`
  for a multi-entry credential pool (`state` ready/limited/unknown/unavailable;
  `resets_at` the latest exhausted account window or live cooldown). A provider
  with no fresh snapshot is absent. `test_session_model_catalog_usage` pins it.

Session token totals (`usage` beside it) are a different meaning: cumulative
counters of the session lineage, not quota and not per turn.

## Open rows

- **Single-transport collapse is half-done** — the hub lane is primary and
  gated; the argv backstop's deletion waits on an observation window
  ([archive/single-transport-collapse.md](archive/single-transport-collapse.md)).
- **Correlation-id coverage is partial** — the office lane and
  `runtime.agent.create` carry the token, the remaining argv capability lanes do
  not, and the one-grep acceptance was never scripted
  ([planned/correlation-id-coverage.md](planned/correlation-id-coverage.md)).
- **The remote gateway SHIPPED (stages 0–8, 2026-08-27/28), and the live gaps
  this row carried are CLOSED (re-read 2026-09-06).** The socket lane became
  the gateway lane: `gateway.listen`, install identity, TLS-only bind beyond
  loopback, device pairing, the peer ceremony, cross-install
  `agent_chat_send`, and the two-verb media family. The row said until
  2026-09-06 that no physical second machine had exercised the LAN bind and
  that cross-install media was unbuilt; both were stale — the Mac paired both
  ways on 2026-09-04, the cockpit switched to it with a live stream on
  2026-09-05, console chat to a Mac agent rode the method lane on
  2026-09-06, and cross-install media landed as P4 (`ed3c6a11aa`). What is
  genuinely open is enumerated in
  [09 — Multi-device runtime](09-multi-device-runtime.md) § Open rows (R12/R13
  unruled, the broker appendix unstaged, the A→B→A cycle, the `unknown_device`
  read, D12's launcher half). The staged history stays where it is:
  `EterniaLauncher/docs/archive/mission_control/universal-remote-gateway.md` and
  [archive/remote-gateway.md](archive/remote-gateway.md), the hermes-half
  pointer.
- **`serve.py` says the RPC registry holds "currently eight" methods; ten
  are registered.** That same docstring warns "a docstring that copies a
  register starts lying the first time the register moves" — it has.
- **Two module docstrings cite doc paths that moved into `archive/`** —
  `delivery_directive.py:8` → `delivery-directive.md`, `serve.py` →
  `harness-serve-design.md`. Both pointers are dangling.
- **`tests/fixtures/stream_frames/README.md` describes thirteen of its fourteen
  pinned files** — `patch_office_actor.json` has no row in the origin table.

## Two persona-chat event properties and the patch-lane saving (verified 2026-10-28)

- **The auto-title runs after the chat-root lease releases.** The settle step
  publishes `persona_chat.projected` and emits the terminal frame inside the
  lease, then only PACKAGES the auto-title
  (`agent_runtime/chat_turn/engine/turn_pipeline/chat_turn_commit/settle.py::_defer_auto_title`);
  the caller runs that thunk once the `persona_chat_root_lease` block has
  exited, and it publishes `persona_chat.metadata_updated` only when the title
  actually moved. So for one turn the two events are separated by a whole
  auxiliary-LLM round trip, and the root accepts the next send in between (the
  2026-08-09 incident: 46 s of `chat_busy` while the answer sat on screen).
- **`persona_chat.send_refused` never carries the message text.** Operator text
  has two sanitising chokepoints — chat persistence and the live-log mirror —
  and both sit inside the lease a refused send never took; the event carries
  `client_message_id`, `error_kind` and the identity keys, and `lease_owner`
  reduced to pid / kind / acquired_at
  (`agent_runtime/chat_turn/engine/persona_chat_events.py::publish_persona_chat_send_refused_event`).
- **The patch lane's saving is a mechanism with one historical figure.** A fully
  coverable batch ships as a v2 `patch` frame of op-based wire patches and no
  core (`agent_runtime/stream/frames.py::patch_batch_frame`), under the 4 KB cap
  `patch_coverage` sizes against. The figure quoted for it — 486 bytes where the
  full core was 822,671, ~99.96% — is a 2026-07/08 measurement repeated in the
  code comments (`agent_runtime/patch_coverage.py`, `agent_runtime/store/config/schema.py`,
  `agent_runtime/doctor/probes.py`); it was not re-taken and is that
  vintage's number, not a benchmark of today's core.

## Supersedes

`planned/agent-placement-verb.md` — **deleted 2026-08-27 by the S10 fold-in
commit** (sha `1295212f2e`, in the history folded before the 2026-09-15 `main`, so not
reachable from `main` or any remote ref). Its wire half is above and in 06: `runtime.agent.create` gained an
optional `position`, a `skills` param and four ack keys, and
`runtime.agent.retire` joined the `rpc` roster — all of it additive, with
`RPC_CONTRACT_VERSION` never moving, which is the set-plus-integer discipline
§2 states and the reason a set of ten could become a set of ten with one name
swapped in without a contract bump. Its D12 rollout gate — the launcher reading
`runtime.agent.retire`'s PRESENCE as "this serve accepts an absent `position`" —
is the only place in this canon where a method name is used as a capability
proxy for a PARAMETER; it is recorded as a named risk, not as a pattern to copy.

All others under `archive/2026-08-22-pre-consolidation/`:

| Archived doc | Where it went |
|---|---|
| [`mission-control-stream.md`](archive/2026-08-22-pre-consolidation/mission-control-stream.md) | primary source for §3–§5 |
| [`harness-serve-design.md`](archive/2026-08-22-pre-consolidation/harness-serve-design.md) | the 2026-07-08 settled design behind §1 |
| [`delivery-directive.md`](archive/2026-08-22-pre-consolidation/delivery-directive.md) | removed contract; §9 is the live half |
| [`17-upstream-boundary-ledger.md`](archive/2026-08-22-pre-consolidation/17-upstream-boundary-ledger.md) · [`18-upstream-merge-rehearsal-20260730.md`](archive/2026-08-22-pre-consolidation/18-upstream-merge-rehearsal-20260730.md) | summarised in §7; still the authority for their own detail |
| [`SINGLE_TRANSPORT_COLLAPSE_PLAN_2026-08-16.md`](archive/2026-08-22-pre-consolidation/SINGLE_TRANSPORT_COLLAPSE_PLAN_2026-08-16.md) | landed stages → §2/§5; open half → `archive/single-transport-collapse.md` |
| [`CORRELATION_ID_PLAN_2026-08-16.md`](archive/2026-08-22-pre-consolidation/CORRELATION_ID_PLAN_2026-08-16.md) | landed stages → §8; open half → `planned/correlation-id-coverage.md` |

## Console history: reviewed Redo

Console Redo extends the existing authenticated history operation, not the
native Work task system. Its endpoint and recovery contract is recorded in
[Reviewed Console Redo](../downstream/console-redo-2026-10-13.md); Undo status,
recovery and pending discovery serve both directions.

## Native Work methods

**Two things share the `runtime.work.` prefix, and they are named apart** (owner 2026-11-12,
`RT-WORK-WORD-MEANS-TASKS-AND-RUNNING-THINGS`). A **Task** is a row of a workspace board: the methods
of this section (`runtime.work.list`, `.claim`, `.done` …, `agent_runtime/serve/rpc/serve_rpc/work_tasks.py`), keyed
`(slot, ID)`. What is **running now** — a terminal process, a build, a sub-agent, an agent request, a chat turn, a tool
call — is the `running_work` projection: `runtime.work.cancel`, `runtime.work.restart`,
`runtime.work.background.promote` (`agent_runtime/serve/rpc/serve_rpc/work.py`) and the argv family
`harness work list|peek|cancel|restart`, keyed by a `<kind>:<id>` running-now id. The id spaces are
disjoint and each method takes only its own kind, so nothing misroutes; the method names stay for wire
compatibility, and fork-owned text says "task" for the first and "running now" for the second. A
promoted tool call's `bg:<id>` handle is a running-now handle too: not a process session id
(`process_manage` cannot poll it) and not a task id. An agent may hold both `schedule_manage` (a
message delivered later to an agent's chat) and upstream's `cronjob_manage` (a standalone cron job);
upstream's tool descriptions are left as they are.

`agent_runtime/work/` serves Work on the workspace todo boards (plan
[work-on-markdown-2026-10-18.md](archive/work-on-markdown-2026-10-18.md) §2, §5, §6.2). Hermes owns workspace and personal boards. A workspace can keep its
local default brain alongside the queue notes in its bound repo slots. Discovery is passive.
The explicit setup door is `runtime.work.create_brain`. Each row is identified by install, owner, slot,
note and ID. Hermes reads the queue notes in its Git worktrees and the writer commits a reviewed
set of changes together. A link references a board without copying its rows.
Upstream's kanban is not read or written. All methods are console-tier and deferred through
`spawn_reply`; replies carry `version: 2`, `install_id` and (owner calls) `owner`; a refusal is error 4090
`{"reason", "detail"}` with `reason` a `agent_runtime/work/boards/work_store/reasons.py::Reason` word. Phone bundles
omit the module and never advertise the methods.

| Method | Input beyond scope | Result | Typed refusals |
|---|---|---|---|
| `runtime.work.capabilities` | `observe?` (true: local inventory and recorded brain state only, no create/promote or GitHub offer lookup, and an empty slot_brains map — both modes report `missing` without provisioning) | `owners[] {owner, workspace_id, kind, label, operations}` (one `kind: workspace` owner per workspace, then the `kind: personal` board — the operator's own brain, machine-local until the person asks for a remote (`create_brain {promote: true}` on this owner makes the fixed private `eternia-work-personal`, RT-PERSONAL-BRAIN-PROMOTE); `workspace_id: personal`), `board_kinds[]` (`workspace`, `personal`, `agent`), `personal_board {state: present \| missing \| unavailable (+ `reason`) \| remote (+ `clone_url`) \| remote_refused (+ `reason`, `retry_after`)}` (the default brain's words; its offer names `repo_name: eternia-work-personal`), `slot_brains {ws: {slot: {state: remote (+ `clone_url`) \| present (+ `reason`: `not_a_repo` (no such folder; a folder with no git is offered, `branch: main`, the one the press would make) \| `worktree_dirty` \| `invalid_request` (detached HEAD) \| `needs_git_account` \| `remote_offered` (+ `git_account`); the last two + `repo_name`, `branch`)}}}` (each Project checkout bound on this machine: what `create_brain {slot, promote: true}` would create and push, read with the press's own checks before any press, RT-SLOT-BRAIN-OFFER-NAMES-REPO-AND-BRANCH), `default_brain {ws: {state: present \| missing \| unavailable (+ `reason`) \| remote (+ `clone_url`) \| remote_pending_declare (+ `clone_url`, `slot`) \| remote_refused (+ `reason`, `retry_after`)}}` (`present` carries `reason: needs_git_account` while no GitHub credential answers, and `reason: remote_offered` + `git_account` + `repo_name` (the login a press would use, and the name it would create: the first of `eternia-work-<slug>`, `-2` … `-9` the login does not already have, RT-BRAIN-REMOTE-OFFER-NAMES-A-FREE-REPOSITORY) once one does — an offer, never an automatic remote), `limitations[]`, `chat_scopes`, `execution_identity_guard`, `observe[]` (the operations taking `observe: true`) | `scope_denied`, `work_unavailable` |
| `runtime.work.context` | `client_scope`, `conversation` | `scopes`, `agent_profile`, `assignee`, `can_start` | `invalid_request`, `work_owner_changed` |
| `runtime.work.list` | `kind?` (`workspace` / `personal` must match the owner; `agent` needs no `owner` and answers the AGENT VIEW: `assignee` (or the operator conversation's instance) → `{kind: agent, assignee, assignees[], owners[] {owner, workspace_id, kind, label, boards[] …, stale} or {…, boards: [], refused}, read_at, stale}` — the rows assigned to the instance or its persona across its workspace's boards and the personal board; every workspace for a runtime-global instance or a bare persona id), `slot?`, `status?` (`READY` / `BLOCKED` / `DEFERRED` / `NEEDS PLAN` / `TAKEN`), `group?` (a row group slug `[a-z0-9][a-z0-9.-]*`, exact match: only the rows whose `group:` segment names it; each row carries `group`, null when it names none), `assignee?` (`persona:<token>`), `view?` (`all` / `conversation`), `stale_ok?`, `observe?` (true: read the existing worktrees as they are — no normalization, sync, fetch or write; a board with no worktree has `readable: false` and no queues; `stale` unless every worktree is at its local tip) | `boards[] {slot, label, brain_dir, board_default, checkout, bound_here, local, is_default, default_branch, committed_at, readable, refused, queues[] {note, program, title, rows[]}}` — one board per live slot of the workspace's slot document, keyed by its slot (`board_default` the workspace's `boards`-category slot, listed first; `checkout` THIS machine's path, as `slots.show` discloses; the workspace absorbed Projects, RT-WS-ABSORB-RETIRE-PROJECT), grouped per brain, then per domain (one queue note each; `program` from its frontmatter; every row carries `slot` and `program`), `cursor: null`, `read_at`, `stale`. A board whose sync refuses (a git reason: `fetch_failed` without `stale_ok`, `index_locked`, `worktree_failed` …) is listed with `readable: false`, no queues and `refused: {reason, detail}` (null on every readable board) while every other board reads as usual — one board never fails the list (RT-WORK-LIST-ONE-BOARD-REFUSAL). A slot whose checkout holds no brain is read from hermes's worktree of it when that holds one, so a brain `create_brain` just made lists at once (RT-WORK-LIST-READS-CREATED-BRAIN) | `work_owner_changed` |
| `runtime.work.inspect` | `kind?` (must match the owner), `slot`, `task_id`, `observe?` (as `list`; an unread board refuses `no_brain`) | `task` or null; `ending {commit, at, subject, body}` (the deleting commit) when null | `work_owner_changed`, `slot_unbound` |
| `runtime.work.start` | `request_id`, `title` (≤160), `body?` (≤50,000), `slot?`, `note?`, `assignee?`, `group?` (a slug, written as the row's first segment after its lead: the row is a SUBTASK of that group's task; with no `group` the row is a new TASK — `task: <slug>` in the same place, the slug the title's words, lower-case and dash-joined, with the tail of the minted ID added when a visible task or group already has it — and its title is held to the task-title rule: ≤100 characters, no path, no row ID, refused `invalid_request` with the reason in `detail`; RT-WORK-START-WRITES-A-TASK-ROW), `conversation?` | `task`, `disposition: accepted`, `receipt` — a minted `WORK-<6>` row, `READY <date>`; a non-empty body is its brief note. Start never claims, from a conversation or anywhere: the conversation's instance is the default `assignee` only — taken when `assignee` is omitted (or empty), while an explicit `assignee: null` writes the row with no assignee, for anyone, from a conversation too (`RT-WORK-START-FOR-NOBODY-FROM-A-CHAT`) — and `runtime.work.claim` or a batch takes the row (`RT-WORK-START-NEVER-CLAIMS`) | `invalid_request`, `no_brain`, `slot_unbound`, `assignee_unknown`, `push_contended`, the git reasons |
| `runtime.work.assign` | `request_id`, `slot`, `task_id`, `assignee` (or null to clear) | `task`, `receipt` | `row_gone`, `assignee_unknown`, git reasons |
| `runtime.work.claim` | `request_id`, `slot`, `task_id`, `who?` (`persona:<instance_id>`, default the context's assignee) | `task`, `receipt`, `parent_task` — null for a row with no `group:`; for a subtask `{group, task_id, task_status, checked}`: the task that owns the group (its slug or a dotted prefix) in any brain the workspace's boards read, or `task_id: null, checked: false` with a `detail` when none is visible and the claim went through unchecked (`agent_runtime/work/boards/store.py::parent_task`, launcher plan `QUEUE_TASKS_AND_SUBTASKS_2026-11-09` D3) | `row_gone`, `already_taken`, `assignee_unknown`, `task_not_ready` (a subtask whose task holds its subtasks back — DEFERRED, NEEDS PLAN, a DECISION, or BLOCKED on an owner reason of its own; a task BLOCKED on other work or on one of its own subtasks holds nothing, `agent_runtime/work/boards/work_store/tasks.py::task_holds_subtasks`; `detail` names the task, `task_id` / `task_status` ride beside it), git reasons |
| `runtime.work.release` | `request_id`, `slot`, `task_id`, `status?` | `task`, `receipt` | `row_gone`, `not_claimant`, git reasons |
| `runtime.work.set_status` | `request_id`, `slot`, `task_id`, `status` (a full status segment) | `task`, `receipt` | `row_gone`, `grammar_invalid`, `not_claimant`, git reasons |
| `runtime.work.move` | `request_id`, `slot`, `task_id`, `to` (`READY` / `BLOCKED` / `DEFERRED` / `NEEDS PLAN` / `LIVE CHECK` / `DECISION`), `reason?` (the status body; `BLOCKED` needs one starting with a blocked-reason word, `DECISION` needs one — the question), `revision?` (the card's `revision`, from `list` or `inspect`), `line?` (the row's raw line as a board drew it off the user's checkout, which never holds `revision`; one trailing CR is ignored; RT-WORK-MOVE-LINE-GUARD) | `task`, `receipt`, `unchanged` — the Work board's drag between status columns: the serve dates the status, a TAKEN row is released, a drop on the row's own column with nothing to change is `unchanged: true` with `receipt: null` and no commit (`agent_runtime/work/boards/store.py::move`) | `row_gone`, `row_changed` (with `task`, the row as it is now: a stale `revision`, or a `line` hermes's worktree row does not read), `grammar_invalid`, `invalid_request`, git reasons |
| `runtime.work.answer` | `request_id`, `slot`, `task_id`, `answer` (≤900, one line; backticks, `*` and `·` become `-`), `line` (required: the row's raw line as the board drew it; one trailing CR is ignored) | `task`, `receipt` — the owner answers an owner decision from its pill (RT-WORK-ANSWER-VERB, launcher `MC-BOARD-ANSWER-FROM-PILL`): ONE write puts `RULED <date>: owner — <answer>` before the status, replaces `DECISION <date>: …` (or the earlier `BLOCKED <date>: owner decision — …`) with `READY <date>` and drops its `Recommend:` (`agent_runtime/work/boards/store.py::answer`, `agent_runtime/work/boards/work_store/grammar/edits.py::_answer_line`) | `row_gone`, `row_changed` (with `task`, the row as it is now), `invalid_request` (no `line`, an empty answer, or a row that is neither a DECISION nor BLOCKED on an owner decision), `not_claimant`, git reasons |
| `runtime.work.pull` | `request_id?`, `slot` | `slot`, `pulled`, `behind`, `head`, `receipt` — fast-forwards the slot's OWN checkout (the user's repo) to its upstream, only when clean, and rewrites `brain_paths.json` with the new `behind`; the remote check never moves a slot checkout, this is the user's ask (`agent_runtime/work/boards/work_store/checkout_remote.py::pull_checkout`) | `slot_unbound`, `not_a_repo`, `remote_missing` (no upstream), `fetch_failed`, `worktree_dirty`, `remote_diverged` |
| `runtime.work.done` | `request_id`, `slot`, `task_id`, `result` (≤4,000, one paragraph) | `ending`, `receipt` — the row is deleted; the commit body carries the result | `row_gone`, `not_claimant`, git reasons |
| `runtime.work.close` | `request_id`, `slot`, `task_id`, `line` (required, as `answer`), `words?` (≤300; default `done`), `result?` (≤4,000, one line in the archive) | `ending` (`outcome: CLOSED`, `words`, `result`, `archive_note`, `commit`), `receipt` — the owner marks a row done themselves (RT-WORK-OWNER-CLOSE-VERB, launcher `MC-BOARD-MARK-DONE-FROM-PILL`): ONE write archives the row to its queue's month file with `CLOSED <date>: owner — <words>` and an optional `result:`, as `scripts/work_row.py close --owner` does; a claimed row closes too (the operator's override) (`agent_runtime/work/boards/store.py::close`) | `row_gone`, `row_changed` (with `task`), `invalid_request`, `grammar_invalid` (the close breaks the task rules), `not_claimant` (a non-operator caller on a claimed row), git reasons |
| `runtime.work.create_brain` | `request_id`, `kind?`, `slot?` (omitted: the default brain), `promote?` (`true`: promote the default brain to a private GitHub remote — the only way one is made, doc 06 § The todo board) | `board`, `receipt`, `created` (default ensure), `promotion?` (`{outcome: promoted \| already, url, declaration}`) | `slot_unbound`, git reasons; with `promote`: `needs_git_account`, `remote_exists`, `commit_failed` (`{slot, promote}` on a folder with no git first runs `git init -b main` and a first commit — `.env*` never staged, a `.gitignore` for it written when the folder has none, an empty folder an empty commit, the person's git identity else hermes's own — undone when it does not finish; RT-SLOT-PRESS-SETS-UP-GIT), `git_host_unsupported`, `token_scope`, `host_unreachable`, `remote_diverged`, `url_mismatch` |
| `runtime.work.lend_skills` | `request_id`, `slot`, `task_id`, `skills` (non-empty list of slugs), `mode?` (`lend` default: the union with the row's set; `revoke`: the difference) | `task`, `receipt` — the row's `skills:` segment rewritten (removed when empty); a write verb (RULED 2026-10-18) | `invalid_request`, `skills_not_loadable` (+ `rejected_skills {slug: reason}`; nothing written), `row_gone`, `not_claimant`, git reasons |

**Work Board, contract 1 revision 11.** Use the owner from capabilities and the authenticated
`client_scope`. The console methods below run on the Work worker lane. Read the installed manifest
for the full parameter sets. A missing method disables its feature.

| Method | Input beyond scope | Result | Typed refusals |
|---|---|---|---|
| `runtime.work.board_links` | `workspace_id`, optional `credential` | `workspace_id, revision, limit, linked, available` | `workspace_not_found`, `scope_denied`, `realm_publish_denied`, `link_authority_unavailable` |
| `runtime.work.link_board` | same plus `request_id, revision, board` | current links and `changed` | `links_changed`, `board_unavailable`, `board_already_linked`, `board_link_limit` |
| `runtime.work.unlink_board` | same as link | current links and `changed` | `links_changed`, `board_not_linked` |
| `runtime.operator.conversation.targets` | operator `conversation`, optional `slot, cursor, limit` (1–100) | `source, targets, cursor` | `target_unavailable`, `cursor_invalid`, `work_owner_changed` |
| `runtime.work.copy_spec` | `board_kind` (queues or owned) | spec and template revisions, title, workspace, section, source, columns, filters, brains and defaults | `copy_not_allowed`, `copy_source_unavailable` |

A link entry names `board {install_id, owner, slot}`, labels, local availability, reason and link/unlink
offers. Hermes checks both owners and publication rights. A transaction enforces a limit of eight,
revision and request identity per account and destination. Sessions share the serving installation.
Independent installs have separate stores. Unlinking a missing board removes only its reference.

The target page lists opaque IDs and display labels. Submit the chosen `target_id` with the same
conversation and scope to `runtime.work.start`, plus `request_id, title` and optional body and group.
Hermes rechecks the account, session, instance, workspace reach, binding and queue before appending.
Changed authority refuses `target_changed`. A task starts READY and assigned. No chat message is sent.

Capabilities advertises `passive_discovery`. Ensure the personal board with its owner,
`kind: personal` and `request_id`. Concurrent ensures return the same board with one creator.
The version 1 copy spec names `mission-board` over `work-rows` or `work-board` over `owned-work`.
Personal owned output has a null workspace. Eternia saves the document through GeneratedRepository.

List and inspect accept `board_kind` and optional `history_month` (YYYY-MM). List adds counts,
month coverage and per-board sync evidence. A row's `board` contains its exact ref, guard, placement,
progress, holder, question, hosts, action offers, drop choices and verified running-work IDs.
Inspect gives the expanded subtasks and drop targets. Partial coverage is marked incomplete.
Archived rows carry an ending and refuse writes. An offer is `{offered, reason, detail}`.
Use the returned running-work ID for Stop. A chat turn refuses restart.

Guarded edits include the exact note and guard. A drop supplies `drop_id` and `revision` instead
of `to`, plus the requested persona instance or question. A close can use `intent: complete_children`.
Hermes checks the reviewed set again on each synchronized tip and commits it once, returning
`affected`. A changed set refuses `row_changed`. Unsupported moves refuse `drop_not_allowed`.
The sync guard binds a reviewed pull to the checkout and upstream evidence. A changed comparison
refuses `sync_changed`. Reusing a committed request key with different inputs refuses
`idempotency_conflict`.

Scope is `install_id` plus the opaque `owner` returned by discovery. Every call
re-derives the owner set and a missing or changed owner refuses. The idempotency key is `request_id`
(the commit body's `request_id: <rid>` line at the tip): a repeat returns the recorded receipt
(`replayed: true`). The operator's console writes as `who: operator` and may release or re-status a row
another claimant holds; a paired device writes as `device:<id>` and may not borrow the operator's name.
The git reasons are `slot_unbound`, `git_unavailable`, `machine_identity_unavailable`, `worktree_failed`,
`remote_missing`, `fetch_failed`, `branch_missing`, `worktree_dirty`, `index_corrupt` (hermes's worktree
index stayed unreadable after the writer moved it aside once and retried the reset — `work.index_healed`
logs each move), `index_locked` (hermes's worktree `index.lock` is held by a live git; one older than
300 s — longer than any writer git call — is moved aside once, logged `work.index_lock_healed`; the detail
names the lock file), `note_missing`, `grammar_invalid`, `commit_failed`, `push_refused`, `push_contended` —
one per failure branch of the plan's §5 step table.
A local board's write moves its branch THROUGH the worktree that has it checked out (the user's checkout,
or the default brain's own directory): a `merge --ff-only` there, so its HEAD, index and files move together
and every unrelated local change stays; a change in the fast-forward's way, or the branch mid-rebase, is
`worktree_dirty` naming that checkout, with the branch unmoved. A branch no worktree holds moves by
compare-and-swap `update-ref` (`agent_runtime/work/boards/work_store/checked_out.py`, RT-CREATE-BRAIN-MOVES-CHECKED-OUT-BRANCH).
Every write logs one receipt line `work.row_<op>` (`agent_runtime/work/boards/work_store/receipts.py`); the serve log
is the receipt log.

A session that races the writer on the same queue note re-applies its op by ID with
`scripts/work_row.py` in its own checkout (never a text merge).

A row's `skills: `<slug>`[, `<slug>`]` segment (ADR 0011 amendment 2026-10-19) lends skills to whoever
works it: every projected task carries `skills: [..]`; the engine's and the batch planner's `Assignment.skills`
are DERIVED from it (a batch lane takes its rows' union, `Lane.skills` on the wire), and the persona-turn
executor queues them for the run's turn through `queue_skills_for_next_turn` before it queues the turn (an
unloadable skill refuses the run `skills_not_loadable`); an `UNTIL_DONE` continuation re-queues them.

### Chat goal methods and `UNTIL_DONE` Work runs

`runtime.chat.goal.set | status | pause | resume | clear` (`agent_runtime/serve/rpc/serve_rpc/chat_goal.py` over
`agent_runtime/chat_turn/engine/chat_goal.py::OPS`) drive upstream's goal engine, `hermes_cli/goals.py::GoalManager`, on a
chat root named by `session_id` (dispatcher plan
[dispatcher-and-libraries-2026-10-18.md](archive/dispatcher-and-libraries-2026-10-18.md) §5). `set` takes
`goal`, `max_turns?`, `contract?` (`outcome`, `verification`, `constraints`, `boundaries`, `stop_when`) and
`gates?` (shell commands); every verb answers `{"goal": {status, goal, turns_used, max_turns, contract,
gates[], paused_reason, last_verdict, last_reason, status_line, run}}` (`status: none` when the root holds
none; `run` the Work request that owns it). Console tier, deferred through `spawn_reply`. Refusals:
`invalid_request` (-32602), `no_goal` (4001).

A Work assignment with `goal_mode: until_done` (`work_store/goal_turns.py`) sets the root's goal from the
brief (objective; acceptance as the contract's outcome; one gate per `Brief.tests` command, on by default)
and binds the root to the run (`<store_root>/chat_goal_bindings/<root>.json`). Every terminal QUEUED turn
on a bound root reaches the after-turn hook (the queued-send runner's `on_settle`): gates then judge run
in the persona's workdir; a continuation is forged as the run's next queued send, never a direct turn; an
operator send already waiting wins the slot (the run holds and is judged again after it). A `work_report`
of `blocked`/`stopped`, a failed turn, or a judge decision other than continue ends the run; the goal is
paused and the root unbound. Receipts: `work.goal_arm | goal_continue | goal_hold | goal_end`. A judge `wait` parks the goal on upstream's barrier; the Work engine's tick
(`goal_turns.wake_parked`) continues it when the barrier lifts — a bound run from its binding, a chat goal
no run owns from the settled turn's arguments its `wait` recorded (`<store_root>/chat_goal_parks/<root>.json`).

A persona claim starts such a run: `runtime.work.claim` with `goal_mode: "until_done"` (an unknown word is
`goal_mode_unsupported`; the reply echoes `goal_mode`) keeps the mode BESIDE the claim
(`work_store/until_done.py`, `<store_root>/work/<ws>/claim_goals/`, honoured only for that claimant, forgotten
on release and when the run closes) — kept BEFORE the claim is written and put back if the claim is refused,
because the engine starts a TAKEN row the moment it reads it (RT-RUN-UNTIL-DONE-RUNS-ONE-PASS, 2026-11-12) — and the engine's run of that row is `UNTIL_DONE`; a `run_task`
schedule's `goal_mode` takes the same path. Done is judged against the task's text — title and body are the
objective — and its tests: every code span on a `Test:` / `Tests:` line of the body is a goal gate. A run
takes at most `chat_goal.MAX_PASSES` (20) passes of 30 minutes each. `runtime.work.capabilities` answers
`until_done_runs: true` and `until_done_max_passes: 20`. While a pass runs, its `chat_turn` running-work row
carries `work_request` and `goal: {pass, max_passes}` and is `cancellable`: `runtime.work.cancel` on it marks
the run stopping and interrupts the pass (`{status: cancelled, ends: now, stopped: work_run}`; `cancel_requested`
/ `ends: after_pass` when the pass runs in another process), and the run's own pass settling `stopped: true`
ends the WHOLE run `STOPPED — operator stop`, never one pass. The conversation's own Stop
(`runtime.operator.conversation.stop` naming a pass by its client message id or its turn id — the running one
or an earlier one of the same run) does the same thing through the same mark: a pass holds no admission
receipt, so the door answers for it itself — `{turn_request_id, outcome: stop_requested, admitted: false,
stop_requested: true, owner_observed: <the pass's agent was interrupted>, stopped: work_run, work_request,
ends: now | after_pass, dependent_dispatches}` — and the run ends `STOPPED` however that pass then settles
(a plain reply included); a pass queued but not begun is taken off the root and the run ends at the engine's
next tick. `runtime.operator.conversation.status` on such a pass reads `stop_requested` until it settles.
Until 2026-11-12 the door refused a pass's Stop `execution_not_admitted` and the run went on
(RT-UNTIL-DONE-CHAT-STOP-DOES-NOT-END-RUN).

Every other turn the runtime starts for itself is stopped by the same door (RT-STOP-ON-RUNTIME-STARTED-TURN-IS-REFUSED,
2026-11-12): a helper's or background command's result coming back (`bg-completion-…`), a dispatch reply
delivered, a schedule's fire, a single Work pass, a goal's next turn, a leftover steer, a platform message. None
holds an admission receipt, so `runtime.operator.conversation.stop` naming one — by its client message id or by
its turn id, the spelling its `chat_turn:<turn id>` running-work row carries — is answered from the live-turn
table: a turn running in this serve FOR THAT CONVERSATION is interrupted and the door answers
`{turn_request_id, outcome: stop_requested, admitted: false, stop_requested: true, owner_observed: true,
dependent_dispatches}`; `runtime.operator.conversation.status` then reads `stopped` (or `finished`) off the turn
journal under either spelling. A stopped delivery turn settles `ok` with `execution_state: stopped`, so its
result counts as delivered and is not forged again. An id that names no running turn of that conversation keeps
`execution_not_admitted`. An ADMITTED send that waited for its busy root is run by the queued-send runner, not a
serve request; its Stop now reaches it the same way (`owner_observed: true`) instead of only setting the receipt's
`stop_requested`.

Every running `chat_turn` row says whether a steer sent now lands in that turn: `steerable`, true or false
(RT-CHAT-TURN-ROW-SAYS-WHETHER-IT-TAKES-A-STEER, 2026-11-12). It is true exactly while that turn's steer
watcher is up — an operator's streaming send and a Work turn (a wave lane's, a single pass, an until-done
pass) from the moment the agent is built until the turn's cleanup — and false for a turn that starts none
(a forged result delivery, a dispatch reply, a relay, a schedule's fire, a platform message), for a turn
written ahead whose agent is still being built, and for a crashed turn still listed in flight. A late
steer's own turn (`steer-next-…`) typed at an until-done pass is queued with the send of that pass, so it
takes a steer when that pass did; any other is the operator's own ordinary message (below), so it takes a steer
exactly when an operator's send does — while it streams.

An until-done run checking a pass that ended (its goal judge's model call, made before the pass's queue entry
is removed, so the chat stays held) is listed as a running `chat_turn` row of the run: the ended pass's id,
`phase: "checking"`, `title` "Checking whether the task is done", `work_request` and `goal`, `steerable` false,
`cancellable` true — its Stop ends the whole run, as a pass's does (`running_work/running/lanes_chat_turn.py::checking_row`
over `chat_goal.GoalBinding.checking_since`; RT-CHAT-HELD-BETWEEN-UNTIL-DONE-PASSES-LISTS-NOTHING-RUNNING,
2026-11-12). A turn's row carries no `phase`; a client that does not read it shows the run's pass as running.
The row and `runtime.chat.steer` read ONE record
(`agent_runtime/chat_turn/engine/mission_chat_steer.py::steer_taking_turn`), so a steer sent while the row says true is
admitted and one sent while every row of the conversation says false is refused `no_active_turn`; a client
never infers it from the turn's kind or its id. A turn can still end between the read and the steer: the
refusal is then `no_active_turn` and the client's fall-back to a new message stands.

Every `dispatch` row (an agent request) says where it runs: `target_address`, the target instance's
address as the send routed it (`machine:…/namespace:…/persona-instance:…`; null when the send named a
persona and no instance), and `target_machine_name`, the paired machine's announced name (null on this
machine). Both are recorded on the dispatch store row at send time (`agent_runtime/running_work/dispatch/agent_chat/detached.py::_where_it_runs`)
and ride the lean row of `runtime.work.running.scoped` (`running_work/scoped.py::KIND_LEAN_KEYS`), so they
count in its `revision`; neither ticks (RT-FU-RUNNING-WORK-SAYS-WHERE-AN-AGENT-REQUEST-RUNS-AND-WHETHER-ITS-SENDER-WAITS,
2026-12-04; no sender waits, so there is no `waited`).

### Batch methods

`runtime.batch.plan | start | status | stop | land | approve` (`agent_runtime/serve/rpc/serve_rpc/batch.py` over
`agent_runtime/work/boards/batch/dispatcher.py::BatchDispatcher`; dispatcher plan
[dispatcher-and-libraries-2026-10-18.md](archive/dispatcher-and-libraries-2026-10-18.md) §3) plan the
workspace's READY rows into thick lanes (one per `Domain(slot, note, heading)`, sized by the files the rows
name — 65 rows only a ceiling — a lane sharing a file with an earlier one sequenced after it, one landing
lane), claim them `persona:<instance_id>` (the rows' assignee, else the roster instance whose role is the
slot's `context.role`, else the operator names it: `start` `personas {lane: instance}`), run each lane as
ONE executor assignment, and write every row's ending back by ID. Scope, tier, deferral and the 4090
refusal shape are Work's; replies carry `version: 1`, `install_id`, `owner`.

| Method | Input beyond scope | Result | Typed refusals |
|---|---|---|---|
| `runtime.batch.plan` | `rows?` (`[[slot, note, id]]`: plan ONLY those rows — the Work board's chosen set, `RT-BATCH-PLAN-ROWS`; omitted: every READY row) | `plan {id: BATCH-<6>, lanes[], landing, budget, asks[]}` — writes nothing; the id is still the lanes' rows' hash | `plan_refused` (`nothing_ready`, `mixed_assignees`), `invalid_request` (a ref that is not a READY, unclaimed row of the workspace, named in `detail`) |
| `runtime.batch.start` | `batch_id` (the plan's id), `personas?`, `rows?` (the same set `plan` was given: start re-plans it to detect a moved board) | `batch` | `idempotency_conflict` (the board moved), `persona_unresolved`, `not_owner_machine`, git reasons |
| `runtime.batch.status` | `batch_id?` | `batches[] {…, lanes[], landing, marks {slot/ID: who \| status \| gone}}`, `automation`, `machine` — each lane (and `landing`) carries `worktrees` (absolute paths, from its RUNNING line), `claimed_at` / `running_at` / `settled_at` (the manifest lines' `at`; null before that state) and `usage` (its run's turn record's `provider_usage` totals `{input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, total_tokens, cost_usd, priced}`, priced at read time by `turn_audit`'s pricer — `cost_usd` null and `priced: false` when it could not; `usage` null with no record) (`RT-BATCH-LANE-WORKTREES-AND-USAGE`); `rows` is what the lane CLAIMED (empty before its CLAIMED line) and `planned_rows` the plan's exact refs (`[slot, note, id]`) while the lane is still `PLANNED`, empty after — a Stop of a started wave reviews `planned_rows` for PLANNED lanes and `rows` for the rest (`RT-BATCH-PLANNED-STOP-SCOPE`); `execution` is the owner machine executor’s current queued/running/settled/stopped state or null when unconfirmed, independent of manifest `state`; `session_id`, `persona_id` and `turn_work_id` identify only the recorded attempt and existing conversation (RT-BATCH-LIVE-EXECUTION-READ); each batch carries `offers {land, approve, abort}` and each lane (and `landing`) `offers {stop}`, each `{offered, reason, detail}` — `reason`/`detail` are the typed refusal the verb would answer now (`state_transition_invalid`, `not_owner_machine`, `landing_in_progress`, `gate_not_green`), null when offered; the verbs refuse through the same check (`machine.py::batch_refusal` / `lane_refusal`), so a client draws its actions from `offers` and keeps no transition table (revision 3, RT-FU-A-WAVES-STATUS-READ-NAMES-THE-MOVES-EACH-BATCH-AND-LANE-OFFERS-NOW) | `batch_missing` |
| `runtime.batch.release` | `batch_id, review_id, request_id, client_scope` | reviewed batch, `disposition: released` | `batch_not_quiescent`, `batch_claims_unresolved`, `batch_scope_changed`, `batch_has_work`, `not_owner_machine`, `state_transition_invalid` |
| `runtime.batch.stop` | `batch_id`, optional review with `review_id, request_id, client_scope`, `lane?` (omitted: abort the batch) | `batch` | `state_transition_invalid` (also a lane whose stop is already asked), `batch_missing` |
| `runtime.batch.land` | `batch_id`, `persona?` | `batch` | `not_owner_machine`, `state_transition_invalid`, `landing_in_progress` (checked in that order) |
| `runtime.batch.approve` | `batch_id` | `batch` (`LANDED`, `landing_sha`) | `state_transition_invalid`, `not_owner_machine`, `landing_in_progress`, `gate_not_green` (no green code-run gate receipt for the landing HEAD), `push_contended` (the tip moved since the merge: land again), `worktree_dirty`, `push_refused` |

Status adds `review_id, scope, pending_stops, unresolved, disposition` and a distinct Release offer.
Lane-less stop remains Abort. Release only retires a stranded STARTED batch on its owning machine,
with all lanes stopped, no pending stops, no live executions, no unresolved claims and no landing work.
It appends one terminal manifest event without touching any row or executor. Normal automatic
completion records `nothing_to_land`. Refresh and reconfirm if the review has changed.

A batch is its manifest note, `<default brain>/50 — Agent Handoffs/batches/<BATCH-id>.md` (frontmatter
`type: batch`, `owner_machine`; one appended line per lane per state), its lane briefs beside it, and its
rows' claim marks — no other store; every call folds it afresh. The default brain is the board
`ensure_default_brain` returns (the first bound repo brain, else the machine-local one). `stop` on a
running lane WAITS for the turn (`STOP_REQUESTED`; the settle ends it `STOPPED`, rows released
`DEFERRED`); `approve` is the only edge to `LANDED`. `batch_automation` (`off | plan | start`, default
`off`) is the frontmatter of `batches/settings.md`; it gates only a scheduler fire, and `land`/`approve`
are never automated. The W3 engine skips a row a live batch lane holds. Receipts: `batch.planned |
started | lane_refused | waiting_box | lane_settled | stop_requested | ready_to_land | landing |
awaiting_approval | landing_red | landed | aborted`. Phone bundles omit the module.

Lanes run in worktrees (B5, `agent_runtime/work/boards/batch/lane_executor.py::BatchLaneExecutor` over the persona-turn
executor, `lane_git.py` for the git). A work lane of slot `S` works in `<clone's parent>/.worktrees/<clone
name>-<batch>-<lane>` on `q/<batch>/<lane>`, cut from the fetched tip (or from the branch of the same-slot
lane it is sequenced after); its brief (the playbook's skeleton, ≤ 40 lines with the `work_report` ask) is
written to the `-scratch` directory beside it and sent as the persona's turn, which runs there
(`run_workdir`, on top of the workdir ladder; a `run_workdir` this machine cannot use refuses the turn —
`invalid_request`, `reason: run_workdir_unavailable` — never falls back to the ladder). The settle reads the lane's commits from git (`base..branch`).
`land` cuts `land/<batch>` per slot the batch touched and merges each `REPORTED` lane `--no-ff` in order (a
conflict is aborted and named in the landing brief). When the landing turn settles, the executor runs the
landing gate itself, off the settle's thread, in each slot's landing worktree (`gate.py::GateRunner`) and
records one code-run receipt per slot — `{slot, command, exit_code, summary, sha, seconds}`, `sha` the HEAD it ran on —
in the manifest's batch line (`gate_receipts`; `Batch.gate_receipts`). Those receipts alone decide
`AWAITING_APPROVAL`; the persona's `work_report` verdict is advisory (`advisory`; row RT-BATCH-GATE-RECEIPT,
owner ruling 2026-10-18). `approve` refuses `gate_not_green` without a green receipt per slot, and
`lander.py::GitLander` checks every slot (clean, the fetched tip an ancestor, a green receipt naming that
HEAD) before it pushes each landing HEAD fast-forward. `land` and `approve` hold
`locks.batch_landing_lock` (one landing per machine). Receipts: `batch.lane_site`, `batch.gate_started`,
`batch.gate`.

Which command runs per slot (row RT-BATCH-GATE-PER-SLOT-COMMAND, owner ruling 2026-10-19): the plan's
`landing` lane carries `gates {slot: [command…] | null}`, one entry per slot its lanes touch, read at plan
time by `gate.py::slot_gate` in this order — (1) the slot declaration's `context.gate` (a list of non-empty
command strings set through `workspace.slots.declare`, refused `invalid_declaration` when one carries a
credential; `[]` is "declared none", a red receipt); (2) `GATES_BY_TOOLCHAIN_KIND[toolchain.kind]`
(`python`/`hermes` → `bash scripts/run_tests_bundled.sh tests`, `flutter` → `dart tool/heavy_run/run.dart --
dart tool/run_tier.dart`, `django`/`backend` → `bash scripts/test.sh`, `brain` → `:`); (3) the default brain:
`:`, a green receipt `no code to test: brain-only slot` without a subprocess; (4) `null`: a RED receipt
`no gate declared for slot <name>; set context.gate`, never a skip, so `approve` refuses `gate_not_green`. A
manifest written before `gates` existed folds to `{}` — every slot red; that batch is stopped and planned
again.

### Workspace slot methods — this machine's fill and the default clone folder

`runtime.workspace.slots.show {workspace_id}` (`agent_runtime/serve/rpc/serve_rpc/workspace_slots.py` over
`workspace_slots.py::show`) answers `{document, here, shared_chats}`; `here.<slot>` is THIS machine's view of each
live slot: `{bound_here, path, folder_missing, unknowns, fill, default_clone_path}`. `default_clone_path` (row
RT-SLOT-DEFAULT-CLONE-FOLDER, for Eternia `MC-SLOT-JOIN-ONE-PROMPT-SETUP`, owner ruling 2026-11-13) is an absolute
path string, or null when the slot is bound and ready here (`bound_here`), is local-only (`repo.local`) or declares
no clone URL: the folder the Harness offers as "Clone into", `<namespace>/repos/<realm folder>/<slot>`
(`agent_runtime/workspaces/slots/workspace_slot_clone_home.py`). `<namespace>` holds the store (`agent-runtime/`); the realm folder
is a filesystem-safe form of the realm's display name fixed per realm id the first time one is given
(`<store>/realm_repo_folders.json`, so a renamed realm keeps its clones; a second realm with the same folder name
takes `-2`, `-3` …; a workspace in no realm uses `local`). Within a realm a repository (normalized clone URL, the
ssh and https spellings alike) is cloned once: when a slot of any workspace of the realm is bound here to that
repository under `repos/<realm folder>/`, its path is the default — it exists, so the client binds it
(`runtime.workspace.slot.bind`) rather than clones — and two unbound slots of one repository get the same path. A
`<slot>` folder bound to another repository, or on disk non-empty and not a checkout of this one, is suffixed
`<slot>-2`, `-3` …. Reading it writes only the realm folder mapping; nothing is cloned. Additive: a client that
does not read the key is unchanged.

`default_context_files` (bound rows only, row `MC-A-FOLDER-SLOT-CHOOSES-WHICH-RULES-FILE-ITS-AGENT-READS`, owner ruling
2026-11-20) is the list of the slot's files that load for an assigned instance with NO pick of its own: the
declaration's `context.files`, else the ONE file the default rule picks (`AGENTS.md` with content of its own, else
`CLAUDE.md`; `persona_slots.default_context_files`, the same loader and rule the turn uses), `[]` when neither
exists. The folders sheet's CLAUDE.md / AGENTS.md switch shows it while no pick is set; a pick is written through
`runtime.persona.instance.slots.set`'s `context_files`. Additive.

Sample (`<namespace>` stands for the absolute namespace folder on the machine):

```json
{"here": {"launcher": {"bound_here": false, "path": null, "folder_missing": false, "unknowns": [], "fill": null,
                       "default_clone_path": "<namespace>/repos/Team-Alpha/launcher"},
          "backend":  {"bound_here": true, "path": "<this machine's checkout>", "folder_missing": false, "unknowns": [],
                       "fill": null, "default_clone_path": null, "default_context_files": ["CLAUDE.md"]}}}
```

`runtime.workspace.slot.clone {workspace_id, slot, dest_path, issued_at}` (local console) clones into `dest_path`
(absolute; absent or an empty directory) and creates its missing parent folders first, so the default above can be
passed as it is; any other absolute path the client chooses behaves as before.
On a device that starts no process (`realm_sync.git_backend: dulwich`, the bundled phone) the clone runs IN
PROCESS through the realm-sync port on a thread of its own (`workspace_slot_setup._clone_in_process`); its run row
is the same one, with `in_process: true` and `work_id: null` (there is no terminal row to open), it binds on
success, and a run whose serve restarted mid-clone settles `lost`. It clones the remote's default branch.

`runtime.workspace.slot.create {workspace_id, slot, issued_at}` (local console; Eternia row
`MC-PHONE-FILES-A-PHONE-KEEPS-PROJECT-FOLDERS-IN-ITS-NAMESPACE`) makes a LOCAL slot's (`repo.local`) folder at
`<namespace>/repos/<realm folder>/<slot>` (suffixed `-2`, `-3` … past a folder that holds anything or that another
slot binds here), makes it a git repository through the realm-sync port and binds it; it answers what
`slot.bind` answers. The Harness picks the folder: no path is read from the caller. Refused `slot_has_repository`
for a slot with a clone URL (Clone sets that up), `slot_already_bound` when bound here, `git_unavailable` when this
device's git backend cannot be read. On a phone this is how a project is made: a real folder in the app's own
storage that the agents, git and Eternia all open directly (owner ruling 2026-11-21).

The checkout probe behind `slots.report` and every bind reads `origin` through the same port
(`workspace_slots_probe._origin_url`), so a phone reports its clones `matches` with no `git` program.

### Schedule methods — the serve's scheduler

`runtime.schedule.arm | disarm | list | pause | resume` (`agent_runtime/serve/rpc/serve_rpc/schedule.py` over
`work_store/schedule_ops.py::OPS`) drive `work_store/serve_scheduler.py::ServeTickScheduler`, the desktop
runtime's scheduler (dispatcher plan §2.3, §4; upstream cron is not run or loaded: `work_store/schedule_clock.py`
reads `every` minutes and a five-field `cron` spec in its `tz`, the same on every platform). `arm` takes `key`, `trigger` (`{kind: manual|at|every|cron|when_idle,
at, minutes, expr, tz, root, settle_ticks}`) and `action` (`{type: persona_prompt,
persona_instance_id, prompt}` | `{type: run_assignment, assignment}` | `{type: run_task, workspace_id, slot,
task_id, note?, persona_instance_id, goal_mode: none|until_done}` | `{type: start_batch, workspace_id,
plan_id}`), joins an existing key — or, with `replace: true`, overwrites the record under it (an edit) — and
answers `{"schedule": <record>}`; `list` answers `{"schedules": [<record>], "supports": [<word>]}`
(`schedule_ops.SUPPORTS`: `run_task`, `replace`, `pause`, `ends`, `skip_while_running`, `last_result` — a
client shows a control only when its word is there); `disarm` `{key, disarmed}`; `pause` / `resume` take
`{key}`, flip `enabled` and answer `{"schedule": <record>}` (a resume computes `next_fire` from now; a key
nothing is armed under is `schedule_not_found`, 4001). `arm` also takes `ends` (`{after_fires: <int ≥ 1> |
null, until: <aware ISO time> | null}`) and `skip_while_running` (default true for a `run_task`). A record is `store/schedules/<key>.json` (`{key, trigger, action,
next_fire, last_fire, enabled, owner_machine, armed_at, armed_by, idle_ticks, held_since, ends, fires,
skip_while_running, missed}`) — the files are the whole state; every answered record also carries `last_result`
(`{verdict: done|blocked|stopped|failed|skipped|refused, at, detail, run_id, missed}` or `null`), kept in its own
file `store/schedules/results/<key>.json` because the scheduler (a skipped or refused fire) and the Work
engine (the fire's run settling) both write it. `fires` counts fires that started a run; a schedule whose
`fires` reached `ends.after_fires`, or whose next fire falls after `ends.until`, is removed with a
`schedule.ended` receipt; an edit (`replace`) keeps `fires` and `last_result`. Console tier, deferred through `spawn_reply`. Refusals: `invalid_request` /
`schedule_invalid` (-32602), `automation_off` (a `start_batch` while the workspace's `batch_automation` is
not `start`) and `machine_identity_unavailable` (4090).

The serve ticks it every 60 s beside the Work engine (`queued_turns.start_serve_scheduler`); nothing fires
during a drain, and only the owning machine fires a record. A fire is a QUEUED send on the instance's
chat root (`PersonaTurnExecutor.queue_prompt` / `start_from`), its origin naming `schedule: <key>`; at most
`agent_runtime.scheduler.max_parallel` (root config, read each tick; default 4, `0` unlimited) scheduled turns are in flight (an over-cap fire stays due and logs `schedule.queued`, its fire carries
`waited_s`); an `every` / `cron` record due while no serve ran fires ONCE and counts its next fire from now,
and the slots that fire stood in for (up to 1000) are its `missed`, which that fire's `last_result.missed` carries
(`0` on a result older than the record's `last_fire`; a resumed pause counts from now, so it misses nothing);
`when_idle` fires after `settle_ticks` consecutive idle ticks or gives up after 15 minutes.
A new or replaced `run_task` pins the repo-relative queue `note`. When omitted, `ServeTickScheduler.arm`
reads the specified workspace and slot and requires a unique live ID. Joining a key never changes its pin.
At execution `WorkEngine._locate` checks the entire slot again through `board.RowTargets` before matching
the note. A duplicate ID (even within one note), a different note or an assignment ambiguous across
workspaces refuses `row_changed`. A stored task without a note refuses `schedule_invalid` and needs
re-arming. The writer checks uniqueness again on every claim attempt after sync. These refusals start
no run and leave `fires` unchanged. A final refused fire for these reasons stays paused so its
`last_result` remains readable.
A `run_assignment` fire is the Work engine's (`WorkEngine.adopt`): its one row is claimed
`persona:<instance_id>`, recorded and started, so its settle is written back like any engine run; a fire
on a row another claimant holds is refused `already_taken`, a multi-row assignment `schedule_invalid`.
A `run_task` fire is the engine's too (`WorkEngine.adopt_task`), under the request id `<key>:<fire stamp>` (a separator the board writer accepts; `@` was refused, RT-SCHEDULE-TASK-RUN-NEVER-STARTS):
the assignment is built at EACH fire from the row as it then reads (title, body, pointers, lent skills) for
the agent and goal mode the action names; a run of an `every` / `cron` schedule that ends DONE RELEASES the
row instead of archiving it, so the task is open and unclaimed for the next fire; a fire that finds the row
gone removes the schedule (`schedule.abandoned`, `reason: row_gone`), a fire while the task's last run is
live is SKIPPED when `skip_while_running` (advances `next_fire`, counts nothing, `last_result.verdict:
skipped`, receipt `schedule.skipped`) and refused `already_taken` when not, and a board that cannot be read
just then refuses that one fire. A repeating `run_task` whose row asks the owner a question (`DECISION`, or
`BLOCKED … owner decision` — an earlier run's) is skipped the same way until it is answered (`last_result.detail:
"the task is waiting on your answer"`, `run_id: null`, receipt `schedule.skipped` `reason: waits_on_owner`). A refused fire writes `last_result.verdict: refused`; a run's ending writes
its verdict when it settles (a `persona_prompt` fire starts no run and writes none).
The persona tool arms a `run_task` as well (`run_task: {…}` in place of `prompt`), the same record.
The persona tool is `schedule_manage`, in the opt-in `schedule` toolset (never `harness_core`). Receipts:
`schedule.arm | disarm | fire | queued | abandoned | pause | resume | ended | skipped`.

### Messaging methods — the headless persona gateway (p10-messaging)

`runtime.messaging.*` (`agent_runtime/serve/rpc/serve_rpc/messaging.py::register`, registered lazily by
`serve_rpc/registry.py::_ensure_messaging_methods` only where `agent_runtime.messaging.platforms` ships — both bundle
manifests switch it off). `status` (read) answers `{enabled, default_persona, platforms: {telegram:
{credential: present|absent, bindings, operators, lane: {state: running|off|draining, reason}}}}`; the token
itself is never on a reply, a receipt or a log. Console: `binding.set|clear|list` (a platform chat POINTS AT a
persona instance; the session is always the instance's current chat root), `operator.allow|revoke|list`
(unknown platform users are dropped fail-closed), `refused.recent` (`{platform?}` → `{refused: {<platform>:
[{user_id, display, chat_id, at}]}}` — the last ≤10 strangers the bridge dropped as `unknown_operator`,
newest first, one row per user, a user allowed since left out; `messaging/refused.py`), `credential.set|clear` (also `LOCAL_CONSOLE_METHODS`: a
paired device never writes the bot token), and `platform.enable|disable` (`{platform?}` → `{platform,
enabled, lane}`), which write `plugins.entries.eternia-harness.settings.messaging_enabled` through
`hermes_cli.config.save_config` and wake the running serve's lane, which converges within one tick — read
`status` for the result. Saving or clearing a credential also wakes the lane. If the effective token
changes while the bot is running, the lane replaces the listener with one using the new token.
Refusals: `invalid_request` / `unknown_platform` / `token_invalid` (-32602),
`unknown_instance` (4001), else `messaging_unavailable` (-32000), each with `data.reason`.

`runtime.messaging.status.subscribe {}` (read) returns the `status` baseline plus `subscribed: true`.
Later `runtime.messaging.lane.changed` JSON-RPC notifications carry `{platform, lane: {state, reason}}`
with the same lane shape as the baseline. A later transition may reach the wire before the reply.
`status.unsubscribe {}` (read) cuts off queued delivery to the calling connection and returns
`{subscribed: false}`; a write already in flight can still arrive. A caller with no push channel gets
`no_push_channel`. Re-subscribing while an older write is in flight returns `subscription_busy`.
Each connection has a bounded queue. Disconnect, a failed write or a full queue releases the
subscription. A new subscribe gets a fresh baseline.

The bridge is a serve lane (`agent_runtime/messaging/platforms/serve_lane.py::start_messaging_bridge`, started by
`queued_turns.start_serve_work_engine` after the scheduler, on the same executor): a platform runs while the
setting is true, its token is present and no drain has begun, else it is `off` with a typed `LaneReason`
(`disabled`, `credential_absent`, `start_failed`, `not_serving`) — a missing token is reported, never raised.
An inbound message is a QUEUED send (`PersonaTurnExecutor.queue_inbound`, cmid `msg-<platform>-<update_id>`,
origin kind `messaging`), so it shows as a `running_work` row of kind `messaging_turn` and its settle carries
the reply; an exec approval on any bound root becomes a platform card answered through
`respond_operator_approval`, the launcher's own resolve. Receipts: `messaging.inbound | queued | replied |
refused | bound | lane | approval_card | approval_answered`. Plan and remaining stages:
[p10-messaging](planned/p10-messaging-2026-10-19.md).

### Lens accounts and subscriptions

Every `runtime.lens.*` call, including recipe calls and `subscribe`, accepts
`client_scope`. A paired device acts for its bound account. An unscoped local operator
can administer all monitors. Send the signed-in scope on every read and write, including
draft creation, series reads and subscriptions. Replace the watch and discard cached
data and revisions on account change. The Eternia release pin depends on
`MC-FU-LENS-USES-THE-SIGNED-IN-ACCOUNT-ON-EVERY-CALL-AND-SUBSCRIPTION`.

The first durable draft records its creator. Edits and seals preserve that account.
An unattributed monitor and its episode chats remain operator-only. Workspace selection
narrows the result. Child ids resolve through their monitor before reads and effects.
Scoped revisions count only visible writes and shared shelf edits. Shelf publication
shares the portable manifest. Adoption, local state, credentials and changes to the
adopted copy stay private. Only a local publisher or the operator may replace or
withdraw a publication. Workspace defaults and listener binding require the operator.

A sign-in belongs to one owner, reference and destination. A targeted operator write uses
the monitor's owner. Specify a monitor and revision when several owners use a reference.
Legacy unscoped sign-ins remain operator-only. Re-enter account credentials and replace
legacy routes for attributed monitors after upgrade. Stop older writers before upgrading
a shared home. Scoped previews and polls refuse local commands, local SQL, private network
exceptions and Kubernetes proxy access.

### Lens ingress — the push door

`runtime.lens.ingress.*` (`agent_runtime/serve/rpc/serve_rpc/lens.py`, tier console) owns the Lens L3 push door, an
in-serve stdlib listener (`agent_runtime/lens/ingress.py::IngressListener`) bound loopback by default, a
private address only through `ingress.bind`, and only while a route exists. `POST /lens/<route_id>`; a
refusal is a bodiless 4xx (`REFUSAL_STATUS`). A refused request cannot write a reading or a gap.

A route records its **auth mode** (`ingress_routes.IngressAuth`), chosen at `ingress.register {monitor_id,
kind, mapping?, auth?}`:

- `hmac` (default): `X-Lens-Signature` HMAC-SHA256 over `"<ts>:" + body` with `X-Lens-Timestamp`, or Svix.
  A 5-minute timestamp window and a ring of the last 1024 nonces guard replay.
- `bearer` (owner ruling 2026-10-19, `RT-LENS-ALERTMANAGER-UNSIGNED`; Alertmanager's `webhook_config`
  cannot sign a body): `Authorization: Bearer <the route's same secret>`, compared with
  `hmac.compare_digest` (`ingress.py::verify_bearer`). A bearer route takes bearer only, and an HMAC route
  ignores a bearer header (`AUTH_VERIFIERS`, keyed by the route's mode). With no timestamp, replay is guarded
  by a timestamp-free ring of body digests (`BEARER_REPLAY_WINDOW`, 5 minutes, at most `NONCE_RING`
  entries): the same body to the same route within the window answers 409 `replay`. The ring is listener
  memory and **survives nothing**: a restart or a rebind forgets it, so a body replayed across a restart is
  accepted once more. Only `kind: alertmanager` may take bearer (`BEARER_KINDS`; `bearer_not_for_kind`),
  and only while the bind is loopback or private (`is_local_bind`): register refuses
  `bearer_needs_local_bind`, `ingress.bind` refuses every public or unspecified host for every route
  (`bind_host_not_local`), a hand-edited `lens/ingress.json` naming a host that is not local (or a port
  outside `1024..65535`) is read back as loopback on the default port with the log receipt
  `lens ingress bind refused` (`ingress_routes.ingress_address`), and a listener constructed on a bind that
  is not local answers a bearer route 403 `bearer_public_bind`.

Every route on the wire (`register`, `list`, `revoke`) carries `auth` and `weaker` (`true` for bearer: the
secret travels on every request); the Console labels a weaker route. The secret is in `register`'s answer
once and never on a list, a receipt or a log line; the refusal log receipt is `lens ingress refused:
route=… auth=… reason=…`. Stores written before `auth` existed gain the column on open
(`store.py::_add_route_auth`) and read their routes as `hmac`.

### Conversation-scoped Work

`agent_runtime/work/boards/context.py` resolves optional `conversation` references through the operator
conversation authority (a `native` reference named a retired profile-scoped conversation and is refused
`invalid`). An operator reference is `{kind: operator, workspace_id, persona_id,
persona_instance_id, session_id}`; it passes `validate_operator_conversation`, and its persona instance
IS the assignee: `context.assignee = persona:<persona_instance_id>`, the default `who` of a claim, the
default `assignee` of a `start` (a row started there for that instance is written `TAKEN` by it), and the
`conversation` view lists the rows that instance holds (`in_conversation`).

**Lending skills to a worker (p10-work S2).** The gateway worker's `eternia.skills.{list,detail,history}`
(`conversations/worker_skills.py`) take the `eternia.subagents.*` child address — `owner_scope`,
`worker_generation`, `child_ref`, all three or none (a partial address is 4090 `invalid_request`). With it,
the read is the CHILD's (`subagents/native.py::child_record`: its agent's cwd, its own `valid_tool_names` for
`can_load`, its own `session_id` for history) and `list` adds `lent: [..]`; a stale generation or a replaced
worker is the subagent refusal (4602 `subagent_reference_stale`), never a parent read.
`eternia.skills.lend` `{session_id, owner_scope, worker_generation, child_ref, skills, mode: lend | revoke,
request_id}` is the worker half of lending (a write verb, RULED 2026-10-18; a task's half is
`runtime.work.lend_skills`, and `lend` without a child says so): every lent skill is resolved first
(`skills_not_loadable` + `rejected_skills`, nothing written), then the record
`<store_root>/skill_lends/child_<subagent_id>.json` `{target, owner_session, skills, lent_at, lent_by, pid}`
(`agent_runtime/agents/subagents/skill_lends.py`), then the child's `_chat_lane_compact_skill_categories` = the parent's
compact set ∩ compact(lent) (an unscoped parent stays unscoped; nothing lent restores the unscoped child),
then a steer (`Skills lent: …` / `Skills no longer lent: …`). Reply `{target, skills_lent, effective:
"next_turn", steered}` — a body already loaded is not unloaded mid-turn. The `eternia.subagents.list` roster
row carries `skills_lent`. The record lives as long as its child: the dispatch drain's orphan cadence
(`dispatch_delivery/drain.py::sweep_skill_lends`) and every lend drop a record whose child this process no
longer registers, and another process's record once that process is dead.

## Optional Console follow-up suggestions

`agent_runtime/serve/rpc/serve_rpc/console_suggestions.py` advertises contract 1 through the
existing authenticated Console method lane. `runtime.console_suggestions.settings`
owns `get`, `set`, `subscribe`, `unsubscribe`; `runtime.operator.conversation.suggestions`
owns `read`, `subscribe`, `unsubscribe`, `dismiss`, `request`. Each family pushes `.changed`
notifications through the existing connection. The Launcher uses the same notification
dispatcher on local serve and paired LAN routes; an older manifest has no capability.

Settings require `install_id`; writes use `expected_revision` and only changed fields:
`mode` (`off`, `manual`, `auto`), legacy `enabled` and `cooldown_seconds`; the draft runs on the
chat's own model (upstream's next-prompt prediction), so there is no route or context-window field. The sole writer
is `agent_runtime.console.drafts.settings._write_plugin_configuration`, with managed-key
enforcement and upstream's plugin-state and config locks (`upstream_doors.plugin_config_write_lock`). Defaults are off / 3. Missing, malformed or invalid
configuration never enables generation; invalid optional tuning remains repairable.
With no saved mode, legacy enabled false/absent maps to Off and true maps to Auto,
without writing on read. A mode write also sets the legacy flag true only for Auto,
so an older runtime cannot turn Manual into background generation. The response's
`enabled` projects any non-Off mode for observation and guarded insertion.

Manual observation and source/turn notifications invalidate display state but never
enqueue generation or read suggestion context. `request` requires the exact subject,
`expected_policy_epoch`, Manual policy and this connection's live chat subscription.
It returns contract 1, `accepted` and `policy_epoch`; normal `.changed` snapshots carry
generating (queued or running) and terminal results. The existing bounded scheduler, cooldown
and durable per-source attempt receipt own the work. Duplicate clicks
share the existing pending/running work or receipt. Queue tickets capture the policy
epoch and trigger kind; changing mode before dispatch refuses that ticket, and changing
policy during inference discards the result through the existing epoch fence.

Chat methods use the existing exact operator subject: install, workspace (nullable),
persona, instance, session and client_scope. Native membership and account ownership
are checked before context/inference. Disabled read/subscribe returns without history,
cache initialization or worker startup. Settings metadata subscriptions survive disable.
Invalid arguments use -32602; stale identity/revision uses 4090 with a sanitized reason.

Responses carry `contract`, exact subject, `policy_epoch` and state. A ready entry has
`entry_id`, `entry_revision`, `source_turn_id`, `source_revision`, and free-form `text`.
A durable generation failure uses `unavailable`, the same identity, and a sanitized
auth/rate_limit/timeout/storage/provider reason without draft text. Usage includes the
actual resolved provider/model and token/cost facts from the host facade, separately
from the primary turn. Dismiss compares entry id/revision, and is idempotent.

Subscription replies establish sequence zero; client buffers pre-ack pushes and applies
the newest complete snapshot. Coalesced notifications intentionally permit sequence gaps:
each is a complete state, not a delta. Reconnect creates a fresh authorized subscription.
Use always performs a fresh exact-source read before the existing draft owner inserts.

### Work completion archive

`runtime.work.capabilities.guarded_row_edits: true` permits optional `expected_raw` and exact `note` on `set_status` and `assign`. The writer compares the full row revision again on every replay and refuses any claimed row, even for the operator. A stale note/revision answers `row_changed`; a claimed row answers `already_taken`. Clients must require the capability before using these fields. Legacy calls retain their existing behavior. This guard neither starts nor releases execution.

`guarded_task_edits: true` additionally permits `runtime.work.edit`: the normal owner envelope plus `request_id`, `slot`, `task_id`, exact `note`, required `expected_raw`, `title` and full `body`. It returns `task` and `receipt`. The same replay and unclaimed-row guards apply. Title and a content-addressed brief pointer change in one Git commit, so a brief-only edit also changes the guarded row revision. Earlier brief files remain intact. Task identity, status and assignment are preserved; this operation does not claim or run work.

Native Work and batch completions use the existing writer’s `Op.CLOSE`: one commit removes the live row and appends its immutable monthly archive outcome with a result summary (up to 300 characters); the full result remains in the commit body (up to 4000 characters). `runtime.work.inspect` returns archive `ending` fields `outcome`, `date`, `commit`, `result`, `archive_note` and available Git provenance. A historical deletion with no archive is explicitly `outcome: "unrecorded"`; absence never implies Done. Delivery uses the first recorded valid commit, otherwise the closing commit (`here` in the archive).
