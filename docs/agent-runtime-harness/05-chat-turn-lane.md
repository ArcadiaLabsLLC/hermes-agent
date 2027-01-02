# 05 — The chat turn lane: one turn, end to end

Every chat's turn runs on upstream's session owner (`gateway/`): one per runtime root, serving every profile in
it (`agent_runtime/serve/lifecycle/gateway_attach.py`). Hermes adds its own rules at one seam: `gateway/run_turn_runner.py::TurnRunner.run_sync` enters
`agent_runtime/turn_run/authority_policy.py::authority_turn`, which binds the agent's tools, MCP servers, approvals,
prompt, folder and limits, or refuses the turn before a model call. No rule is skipped with a warning.

The calls and events a client uses are in [03](03-transport-and-wire.md); starting and stopping the owner in
[04](04-boot-and-lifecycle.md).

## One turn, from the message to the reply

1. **Accepted.** `prompt.submit` writes one row in the owner's queue table (`session_admissions`) under the sender's
   `submission_id`. The same id sent again is the same admission; another text under it is refused
   (`admission_conflict`). A sender that is no person goes through
   `agent_runtime/turn_requests/authority_client.py::AuthorityClient`.
2. **Queued.** A busy chat keeps the message in order. Waiting messages of one sender run as one turn
   (`gateway/session_queue_batch.py`); one with a model of its own, a command, and one no person typed
   (`authority_client.submit_alone`) run alone.
3. **Checked.** The door refuses, with words the chat shows as a notice: a profile two agents share
   (`profile_shared_by_agents`), a chat that records no agent or account under the Launcher (`chat_without_owner`),
   settings that do not read (`chat_unreadable`), a removed agent copy (`retired_persona_instance`), no model
   (`model_unset`), a local model that is not loaded, a used-up sign-in, and a profile whose `eternia-harness` tool
   guard is not loaded. A plain profile no agent owns runs as upstream runs it, but not under the Launcher.
4. **Prepared.** The person's own message makes this chat the agent's current one; another sender's does not. Then
   the lane is composed: model, tools (§4), MCP servers (§5), folder, instructions, limits (§7).
5. **Run.** The gateway's own agent answers. Tool calls pass the plugin's `pre_tool_call` guard, the terminal
   envelope (§6) and upstream's approval gate.
6. **Ended.** One facts line is written and sent, then upstream publishes `message.complete`.

### Who sent it

The prefix of the submission id names the kind: `sched:`, `work:`, `lens:`, `dispatch:` (another agent's request),
`delivery:` (its answer), `msg:` (an outside gateway), `run:`, `discussion:`. The one list is
`agent_runtime/chat_turn/engine/turn_attendance.py::SUBMISSION_KINDS`; a new sender adds its row there, and until then
its turns count as sent by no person. The prefix counts only as far as the admission's proven sender may use it: a paired
device's message is a person's whatever its id says (`authority_turn_facts._origin`).

A *lent* kind (all of these but `delivery:` and `discussion:`) writes a run record first
(`agent_runtime/turn_requests/run_record.py::submit_lent_run`): its folder, skills, wall, and the chat its approvals
follow. A lent turn without its record is refused.

What a turn's tools may do is decided by who started it. This computer's person acts for the account the chat records;
a paired device for the account its pairing bound; anyone else for none (`authority_policy._turn_account`).

### Approvals and questions

Both wait inside the turn, in the owner, and are answered with `approval.respond` and `clarify.respond`.

- Nobody can answer a turn no person sent. There a dangerous call is decided at once, by `approvals.cron_mode` for a
  schedule and `approvals.unattended_mode` for the rest; both deny by default. The Developer Edition does not hold such
  calls (`turn_attendance.DEVELOPER_HOLDS_DANGEROUS_CALLS`).
- A request another agent sent follows the approval mode and deny list of the chat it came from, and its wait has no
  expiry. A paired install's request names no chat here, so it asks.
- "In this chat" is offered only in a person's own chat with one agent and holds until that chat's mode is set again.
  "Always" is not offered, and the profile's `command_allowlist` does not count
  (`agent_runtime/chat_turn/engine/standing_answers.py`).
- In a lent run `clarify` does not wait: it records the question and ends the turn with it
  (`agent_runtime/turn_run/mission_chat_clarify.py`). The question stands on the facts line as `clarify_request` and
  the chat's next message answers it. `turn_requests/clarify_waiting.py::open_clarify_tickets` lists every open question
  of both kinds; one is closed when a turn runs in its chat or the person goes on with that agent elsewhere.

### Words added to a running turn, and Stop

`session.steer` puts the text in the running agent's steer buffer; a turn that has no agent yet gets it when the agent
is adopted. `agent_runtime/upstream_doors/steering.py::PendingSteer` keeps each part's origin, so a machine notice is
never wrapped as the person's words. What nobody read, because the person stopped the turn or it ended before its first
step, comes back on the facts line as `unread_steers`.

`session.interrupt` stops exactly the generation it names. With `hold_queue` the messages waiting behind it stay queued
until the person resumes the queue or writes again (`gateway/session_queue_hold.py`); an owner restart lifts the hold. A
Stop of a run's turn also clears the goal that run was sent for (`run_record.stop_run`). One tool call can be stopped or
sent to the background without ending the turn (`turn_requests/owner_calls.py`).

A turn whose owner died is `unknown` and is never run again. A person's message then waits for the person to resolve it;
Eternia's own kinds settle as interrupted, except `run:` and `discussion:` (`agent_runtime/turn_run/lost_automation.py`).

### Helpers' and background results

A helper's result, a background command's exit, a finished long call and an MCP job come back to their chat as an
`automation:` admission of the owner's and are a turn of their own, watched or not. It has its own file changes and its
own Branch here. Results that waited beside a person's message join that message's turn; the stored row shows the person
only their own words (`authority_turn_facts.own_words`).

- `terminal(background=true)` reports its end unless the call says otherwise
  (`agent_runtime/turn_run/background_completion.py`).
- A call still running after 45 s, or 5 s for a tool declared long-running, moves to the background
  (`agent_runtime/long_tool_calls/long_tool_calls.py`). A restart kills it; the owner's next start tells its agent it was
  `lost` (`sweep_orphaned_rows`), and the same for an MCP job.
- The session owner steers and stops a helper and shows its output. Hermes makes that reach every helper the chat's list
  shows, also when the agent that started it has left memory (`agent_runtime/subagents/reach.py`).
- `runtime.operator.conversation.subagents.settings` and `.settings.set {expected_generation, expected_revision,
  changes}` read and write the profile's `delegation` keys (`subagents/settings.py::DELEGATION_FIELDS`). The value shown is
  what the next helper gets; `null` deletes the key. Refusals: `subagent_setting_managed`, `subagent_reference_stale`.
- A run upstream starts beside a chat (`/bg`, a preview restart) is refused in an agent's profile: it would not pass this
  door (`agent_runtime/turn_run/side_runs.py`).

### The facts line

`agent_runtime/turn_run/authority_turn_facts.py` appends one line per turn to
`<profile home>/turn_facts/<first chat id>.jsonl`, for a refused turn too, and sends it as
`plugin.eternia-harness.turn.facts`. The RPC `plugin.eternia-harness.turn_facts` reads the lines back and adds one for
each message that waits or runs. It holds who sent the turn (`origin`), what answered (`model`, `provider`,
`reasoning_effort`), `usage` without prices, `run_budget`, `checkpoint`, `plan_progress`, `clarify_request`,
`unread_steers`, `reply_added`, `notices`, and `turn_outcome`: tests run, commits made, files written. The module's
docstring defines each field. Text a person or a command wrote is masked for secrets.

It is a record, never state: no turn is decided by it. It goes when its chat is deleted, not when it is archived.

In `turn_outcome` failed calls count too, a verdict comes from the exit code alone, `pushed` is `true` or `null`, never
`false`, and files come from successful `write_file` and `patch` calls. Absent means "not recorded": a Codex app-server
turn fires no `post_tool_call`.

### What Eternia lends one message

Skills picked in the composer, text an app surface adds (at most 4,000 characters) and a course grant are handed over
first with `plugin.eternia-harness.submission.lend` and stay in the owner's memory until that message's turn takes them
(`agent_runtime/turn_run/submission_lends.py`). They reach the model in the request and are never stored. A message lent
skills or text has an id starting `lent:`; if what was lent is gone, the turn is refused.

## 1. A request from an agent, a paired install or an outside gateway

All run on the target chat's own owner and are found again by their submission id, so none runs twice.

| Sender | Submission id | Code | What it may reach |
|---|---|---|---|
| an agent here | `dispatch:<id>`, answered by `delivery:<id>` | `agent_requests/on_owner.py` | chats of the target its own account may read, or a new one owned as the asking chat is |
| an agent on a paired install | `dispatch:<install>:<request id>` | `agent_requests/from_peer.py` | only chats that install made, questions asked of it, and its own turns |
| an outside gateway | `msg:channel:<id>` | `messaging/upstream_gateway/channel_turns.py` | its own conversations with the bound agent |

An agent's request leaves one note until its answer is in the asker's chat, so a killed owner or serve loses none; the
serve settles the notes about once a second (`on_owner.settle_requests`). Stopping the asking turn stops the request. A
turn lost with its owner is told as "may have run" and never sent again.

A person who writes to an agent's own bot is no row here: upstream's gateway takes the message, in a chat of that person's
own with the agent, which Eternia lists beside the others (`agent_runtime/messaging/platforms/chats.py`).

An outside gateway cannot be pushed to: it asks again with the same `turn_request_id` and hears how the turn stands.

A request to an agent here opens a new thread unless it names one, answers a question or says `new_session: false`
(`agent_runtime.mission_chat.dispatch_session_policy`, `new_per_dispatch` as shipped). An agent names another by address, `machine:…/namespace:…/persona-instance:…`; a bare name reaches this machine only
(`agent_requests/agent_request_route.py::route`).

### Cross-install continuity

- **The session id crosses.** It is the name the far install gave the thread and is needed to read it:
  `agent_chat_open` on a far address without `session_id` is refused `remote_session_required` before any dial. A send
  without one goes on in the newest thread this install made with that agent there, else opens one.
- **A question's id crosses to the machine that asked.** It is the request's own submission id. Only an answer from the
  install that sent the request is taken; an unknown id and another peer's both refuse `clarify_token_foreign`, so a peer
  learns nothing of questions that are not its own.
- **The far read is guarded like the local one.** `peer.thread.read` and `agent_chat_open` share
  `agent_runtime/devices/peer_directory.py::read_chat_lane_tail`; a chat outside that agent's lane is `foreign_session`,
  and an agent marked machine-local is not offered at all.

A picture in a far reply stays on the far disk; its handles are kept beside the chat's facts
(`authority_turn_facts.keep_far_pictures`).

## 2. Text on its way to the store

The owner's store is upstream's. Hermes changes three things on the way in.

**Secrets are masked.** `agent/session_persistence.py` calls
`agent_runtime/chats/sessions/native_persistence.py::project_native_message` for an agent's chat, which runs
`persona_chat_continuity/wire.py::native_wire_row` and writes the result back into the live message, so the next request
and the stored row are the same. It masks `content` and `tool_calls[].function.arguments`, and the metadata listed in
`persona_chat_continuity/content.py::NATIVE_METADATA_REDACTORS`. `project_native_sidecar` does the same for `api_content`
last.

Signed or encrypted reasoning, media bytes and unknown provider keys pass unchanged. Do not scrub or drop them: a signed
block that changes is refused by its provider. So this is no promise that no secret is ever in provider state; a new
carrier needs its own entry in that list.

**Nothing else is cut.** Upstream sizes tool results and compresses context. The one bound here is on a stored user row
that carries envelopes (`bounds.py::bound_composed_user_content`): the person's text whole, then the runtime context up to
32,000 characters, then the skills in what is left of 262,144.

**The queue table is masked after the turn.** A queued message must run as typed, so
`agent_runtime/chats/sessions/settled_input_text.py` masks its text once its turn is over, and at the owner's start what
the last owner left. The digest stays, so a repeat is still recognised. Left as sent: a queued, running or unknown
message, and those of a group chat and the HTTP API. `secure_delete` keeps no copy in the database file; its `-wal` file
can hold one until it is overwritten.

A paired install's message is at most 64,000 characters, counted as Unicode code points, and is refused above that, never
cut (`agent_runtime/chat_media/operator_message.py::normalize_operator_message`). The method manifest advertises the
number to composers.

## Existing operator conversations

A program an agent's turn starts gets the bound home as `HERMES_HOME`, with `HERMES_PROFILE_PINNED=1`
(`terminal_backends/local.py::_apply_profile_home`), so a child `hermes` keeps that home instead of following the sticky
`active_profile` (`hermes_cli/main.py::_apply_profile_override`).

`runtime.operator.conversation.level` reports a chat's level and the replies lifted from it. It neither activates the
chat nor spends a bounded grant.

A group chat (`agent_runtime/discussions/`) runs in rooms of its own. Each member's turn is a turn of that agent's
profile on its owner (`authority_members.py`), apart from the agent's own chats.

## 3. Model selection

A turn runs on what its chat's policy in the owner says. Highest first:

```
picked for this one message  >  picked in the chat  >  the agent copy's own  >  the agent's profile  >  the install's default
```

- A pick in the chat is `session.mutate`'s; Hermes teaches it the install's providers, saved local models and "use the
  agent's default" (`agent_runtime/chat_verbs/session_picks.py`).
- A chat made with `follow_profile_config` reads the agent's model anew each turn. Eternia's chats and the threads an
  agent's request opens are made so; such a thread takes no model picked in another chat.
- A copy's own model and thinking level (`runtime.persona.instance.set_model`; owner 2026-12-20: above the profile's,
  which every copy shares) come in at one place, `agent_runtime/chat_settings/agents_own_model.py`, for a chat the session
  owner opened and for a messaging app's.
- An agent's profile takes the model, providers and fallback models it does not name from the install
  (`agent_runtime/agents/identity/agent_records.py::agent_profile_config`, `install_fallback.py`).

`agent_runtime/chat_settings/persona_chat_session.py::next_turn_model_selection` answers which model and effort the next
turn uses and why; it writes nothing. For a chat not made yet it reads the copy's own model. For a chat the owner has
not opened yet it reads the older override in the chat's row (`mission_control_chat_model_override`).

`api_mode` belongs to the provider it was chosen with: a pick onto another provider derives its own
(`agent_runtime/providers/api_mode.py::turn_api_mode`).

`agent_runtime.mission_chat.compaction_threshold_tokens` (150,000; `0` is no cap) can only make a chat compact earlier
than its model's own threshold (`turn_run/profile_runner/chat_compaction_cap.py`).

## 4. Tool access: unbounded by default, narrowed by exception

Two questions, answered together by `agent_runtime/chat_tools/tool_permissions.py::permission_options_for_chat`:

- **The standing mode** is `agent_runtime.tool_permissions.default_mode` in the ROOT config, shipped `unbounded`. A config
  that does not load gives the bounded mode.
- **What was set for this chat** is its record in `ChatToolPermissionStore`: `talk_only`, `bounded`, `read_only` or `unbounded`, with an
  optional number of replies or expiry. A stored `profile_default` is no opinion. An unknown stored mode, and a
  record that does not read, allows no tool.
- **A chat nobody set one for** is on the standing mode. A story has what `talk_only` allows of it, and so has a chat that
  cannot be read (`chats.is_story`).
- **Two limits at once** (one for some replies over a standing one, a branch held within another mode) allow what both allow:
  `vocabulary/permission_modes.py::both_allow`. `talk_only` and `read_only` together leave the search of past chats.
- **How the chat remembers** is its setup's `memory`: on `automatic` and `off` a turn runs as one of an agent whose profile
  memory is off (no saved notes, no `memory` tool, no outside memory) and has no `session_search`, on every level
  (`turn_run/talk_only.py::remembers`). An agent whose profile memory is off has no notes whatever it says.
- **`talk_only`** has those two tools at most, sent themselves and never behind tool search. Skills, workspace guidance, the
  folder's files and the tool servers leave the turn with the tools, and a stored system prompt is made again once. The look
  back after a turn may keep notes and no more, asks again at each save, and is off where it would run on another model.
- **`/review` and `/refine`** work beside the chat with all tools, so they are refused in words where the mode names its
  tools, and `/refine` where the chat keeps no notes (`turn_run/side_runs.py`).

What the lane then ships (`agent_runtime/chat_tools/chat_lane_scope.py`):

- **Toolsets** start from the declaration (§4c). `agent_chat`, `board` and `clarify` are always added, and the Launcher's
  app functions once a Launcher has listed them. A bounded chat loses what the cost policy cuts;
  `agent_runtime.personas.<id>.chat_lane_restore_toolsets` gives it back. `unbounded` skips the cost policy, never the
  declaration. MCP toolsets the turn was not admitted are taken out last.
- **Blocked tools** (`chat_tools/personas.py::persona_blocked_tools`) apply to a bounded chat only, `clarify` excepted.
  The registry-hygiene names in it (kanban, feishu) are kept off every lane when the agent is built.
- **`read_only`** keeps what the chat has without it, less every tool that does not say it only reads: the built-in ones
  say so in `chat_tools/tool_names.py::READING_TOOLS`, an app function by the Launcher's `read_only: true`, an MCP tool
  by the admission's read-only list. It is cut for cost only where the install's default is bounded. A skill's
  ``!`command` `` lines are text there, also in a skill loaded in front of the message, and a model that is a program with
  tools of its own (Codex's app server, ACP, any `external_process` provider) is refused with `model_has_own_tools`
  (`chat_tools/other_shells.py`).
- **Deferred tools** (`agent_runtime.personas.<id>.chat_lane_defer_tools`, root config) leave the tool list for the
  `tool_search` listing in every mode and stay callable. Deferring is never a grant.
  `tools.tool_search.never_defer` keeps more names in the list; it cannot take out a built-in one and grants nothing
  (`chat_tools/never_defer.py`): messages to agents, the board, schedules, the plan, `skill_search` and three
  `launcher_qa` verbs, which an agent must see without a search.
- A toolset a person switched off for the agent is gone from every run of it, on every edition; on the bundled one those
  the install holds back are off too, until granted (`install_roots/withheld_toolsets.py`, written by
  `chat_tools/bundled_toolsets.py`). Without the shell, what else runs programs is held as well
  (`chat_tools/other_shells.py`, `namespace_admin/namespace_config_guard.py`). `clarify` cannot be switched off.

A `tool_call` that names a tool already in the list runs it instead of being refused, and a search names such tools under
`directly_available` (`chat_tools/bridge_rebinds.py`). Nothing the session did not already offer is reachable that way.

`hermes harness persona tool-diff <id>` shows what a turn ships and what was taken out
(`apply_chat_lane_tool_scope`, `chat_lane_capability_drops`).

### The tool list has one owner

`agent_runtime/chat_tools/chat_lane_tool_form.py` assembles the agent's `tools` when the agent is built and again before
each turn's first request. Both steps are memoized on content, never on `registry.generation`, which moves without the
content. The list is published, and the session's pin rewritten, only when its bytes changed, so the provider's prompt
cache holds. One log line per turn: `tool_form_receipt`. Upstream's MCP refresh between turns is off for these agents
(`turn_run/operator_agent_build.py`).

Every tool goes out with a one-sentence description and shortened parameter texts; `tool_describe` returns the full text
(`chat_tools/downstream_schema.py`).

### The Launcher's app functions

- Each Launcher connection lists its own functions once. The registry holds the union; a turn sees its own Launcher's
  entries, with that Launcher's schema (`agent_runtime/app_functions/launcher_app_functions.py`).
- `always_loaded: true` keeps an entry in the tool list past every defer. It is a discovery preference, not a grant, and
  holds only for the connection and reach that declared it.
- An entry's one-line `guidance` is in the prompt only while that tool is in the session's list. The Launcher owns when and
  how a function is used; do not repeat it in a prompt or skill here.

### Blocked terminal results

A blocked terminal result carries `block_class` (`agent_runtime/tool_guards/terminal_block_class.py`), and the prompt says
what each asks of the agent. The runtime never retries by itself.

- `fixable`: the command named a folder through a variable the guard could not read. The agent spells it out, once, in the
  same turn.
- `unanswered`: nobody answered its approval. The command did not run and is not retried, reworded or replaced by another
  that makes the same change; the rest of the task goes on, and what it would only have read may be read another way.
- `final`: it stays blocked. The agent says what and why.

In a turn no person sent, a refusal tells the agent to report it, not to look for another way.

### Generated-document paths in host file tools

Eternia's generated documents have paths under `/doc`, `/runtime` and `/ref`. An agent that gives one to an ordinary file
tool is told which Launcher tool to use; Hermes never calls it for the agent
(`agent_runtime/chat_tools/generated_tree_teach.py`). A read or search is taught only after this computer said the path does
not exist. A write or patch is blocked only when the file tools write to this computer and it has no such top-level folder.
Both need the turn's own Launcher to offer the tool that would be named; else upstream's answer stands.

### Context, memory and skills an agent starts with

`runtime.persona.set_context` sets two switches of an agent, both off by default: `core_context_files` (the project's context
files, a fixed cost on every turn) and `profile_memory` (its profile's `MEMORY.md` and `USER.md`). The reply states the cost
of each that is on (`agent_runtime/agent_edits/settings.py`).

An assigned skill whose own manifest does not list this lane's surface or mode is left out in every permission mode and named
under `skills_dropped`, with the manifest key to change (`chat_lane_toolsets.py::chat_lane_skill_drops`).

`runtime.operator.conversation.skills` with `operation: history` lists proven loads only: skills preloaded with a message and
successful `skill_view` calls (`agent_runtime/skills/activity.py`). Its `list` marks the ones loaded every turn
(`requiredEveryTurn`). A `list` with no `session_id` answers for an agent that has no chat yet, with the agent's own rights,
to whoever may read that agent (`agent_runtime/rpc_methods/operator_inspection.py::skills`). `detail` and `history` need a chat.

### Which hand-off an agent picks

An agent that has both `delegate_task` and `agent_chat_send` is told: a helper for a bounded side job whose result this turn
needs, a message to a teammate who keeps their own context and answers later
(`turn_context/prompt_guidance.py::DELEGATION_HANDOFF_GUIDANCE`). With only one of them the line is left out.

### 4c. The declared toolset

An agent's toolsets are the `toolsets:` list of its bound profile, read by
`agent_runtime/chat_tools/persona_profiles.py::declared_lane_toolsets`. The answer carries its source:

| Profile | Result | `source` |
|---|---|---|
| its own list | that list as written; unknown names are reported | `profile_config` |
| none, or only upstream's default `["hermes-cli"]` | `harness_core` | `lane_default` |
| a config that does not read | `harness_core` | `profile_config_unreadable` |
| no resolvable home | `harness_core` | `profile_unresolved` |

`harness_core`'s members are `agent_runtime/chat_tools/harness_toolset.py::HARNESS_CORE_INCLUDES`.

### 4a. One visibility resolve per turn

`agent_runtime/chat_tools/chat_lane_bundle.py` resolves what a chat may use once and keeps the answer until one of its
inputs changes: the agent's record, the chat, its permission, the root and active `config.yaml`, the runtime root, the
lane, and the registry's content. MCP tools admitted for a run are left out of that content. A down backend still loses
its tools when the agent is built. `invalidate_chat_lane_bundles()` is the explicit reset. A result with a faulted part
serves its one turn and is not kept.

### 4d. Folder and instructions

The turn's folder and files are resolved once (`agent_runtime/turn_context/mission_chat_workspace_context.py`). The folder
is the one the person or a project chose for the chat, else the primary slot's, the agent's `repo_scope`, or the chat's
own folder. A lent run's folder outranks all.

Each assigned repo slot loads its files, each under its own heading (`workspaces/slots/persona_slots.py`): the agent's own
pick (`CLAUDE.md`, `AGENTS.md`, one custom `.md`), else the slot's declared `context.files`, else ONE file, `AGENTS.md`
when it has content of its own and otherwise `CLAUDE.md`. That one-file default is the owner's ruling.

These sections are part of the system prompt. A chat keeps the prompt of its first turn; when a file changed since, it is
rebuilt once (`turn_context/authority_given.py::refresh_changed_instructions`).

When the agent also loads core context files, a slot section that upstream's own chain for the folder carries whole is
dropped (`slot_context_for_prompt`). A file too long, blocked by the injection scan, or replaced by an
`AGENTS.override.md` is kept.

What belongs to the turn alone (skills to preload, the runtime situation, the limits) is a note beside the message, which
the model reads and the person's stored words do not show.

## 5. MCP admission: the profile declares the server

`agent_runtime/mcp/admission/` admits servers per agent. It is off until `agent_runtime.mcp_admission.enabled` is set in
the ROOT config.

1. **The profile's declaration is the only authority**: the servers its profile configures and those it requires. A role
   neither narrows nor widens it.
2. **`unbounded` never crosses the declared set.** `scope_toolsets_to_admission` runs after the mode is resolved and takes
   out every `mcp-*` toolset this turn was not admitted.
3. **One admission at a time, and bounded.** The next one waits within its own budget (20 s by default), else
   `mcp_admission_lane_busy`; a slow server is `mcp_admission_timeout`. Admission never fails a turn: it goes on without
   those tools.
4. **`read_only` admits a named list only** (`agent_runtime/mcp/vocabulary.py::READ_ONLY_INCLUDED_TOOLS`), so a tool the
   server adds later stays out. A server with no such list admits nothing (`mcp_read_only_subset_unknown`).

The owner starts every agent's servers beside its own start (`admission/start_search.py`). A person's turn waits for one
until it has had 10 s from its own start, and at most 30 s; a turn nobody watches waits the whole 30 s. The chat says which
servers it waits for, and Stop ends the wait.

Admitted tools stay registered while the server's connection, its tool list and the admitted config are unchanged
(`admission/resident.py`); isolation between agents is the scope in 2, not a teardown.

The agent is told what it did not get, in one line of its turn note (`outcomes.py::render_mcp_admission_line`), and by a
notice when that is known only after the note was made. `mcp_sdk_unavailable` means this runtime has no MCP client: install
the `mcp` extra and restart Hermes, which looks for it once, at import (`tools/mcp/connection.py::_MCP_AVAILABLE`);
nothing about the server needs changing.

`MCP_OPERATING_SKILLS` names the manuals that belong to a server. An agent that was admitted the server and granted the
skill has it in its skill index.

**A stdio server's environment**, a later one winning (`tools/mcp/transport.py::_build_safe_env`): a safe baseline, values
of an external secret source, `HERMES_HOME`, the server's `env` in the config, `HERMES_MCP_ENV_<SERVER>_<KEY>` of the
process (server name in capitals, every other character run an `_`), and `--env KEY=VALUE` of `hermes mcp test`, which is
never saved and of which only the key is printed.

### 5a. MCP progress

A server's `notifications/progress` becomes a `tool.progress` event (`tools/mcp/handlers.py`, `tools/context.py`).

### 5b. A provider retry wait

A turn that waits out a refused or failed provider call tells its viewers once per wait: `plugin.eternia-harness.retry_wait`
with `wait_seconds`, `attempt`, `max_attempts` and `code`
(`agent_runtime/providers/retry_wait.py::emit_provider_retry_wait`).

Each wait is at most 600 s. When the provider's reset lies beyond all the waits left, the turn ends at once: the fallback
first, else a refusal that names the reset (`reset_outlasts_retries`).

## 6. Terminal envelope grants

`agent_runtime/tool_guards/terminal_envelope/` decides whether a command may run in an agent's chat. Four classes are
gated: `git_push`, `destructive_git`, `recursive_delete`, `network_egress`. Either of two grants lets one run:

- `agent_runtime.terminal_envelope.grants.<role>.<lane>` in the ROOT config, denied by default. A profile cannot grant
  itself.
- the chat's mode being `unbounded`, which grants all four. As that is the shipped default, every class runs unless
  somebody narrowed the chat. The owner ruled this: a command is recorded instead of prevented.

So every decision must reach `record_envelope_decision`; a granted command without a receipt breaks the ruling.
`envelope_decision` returning `None` means "not governed", never "allowed": the older block in
`tool_guards/terminal_policy.py` then decides.

## 7. Limits

A person's message has no wall clock unless its agent sets `max_wall_seconds`; the step cap, the stream's stall retries
and Stop bound it. A lent run has one: what its sender named, else `agent_runtime.mission_chat.default_max_seconds`
(240 s).

The last `max(60s, 15%)` of the wall is kept for a closing reply: the agent is told, its remaining steps are taken away and
it writes one last answer (`turn_run/profile_runner/budget.py::WallBudgetCheckpoint`). The hard wall behind it ends the
turn. An agent's `max_api_calls` and `max_total_tokens` are checked after the run and count one turn.

`agent_runtime/turn_run/run_budget.py` only records what bounded the turn; it decides nothing.

The agent hears its limits, its capabilities and the MCP line in the part of the turn note that is written fresh every turn
(`turn_context/turn_pieces.py`), never in the part that may be sent as "unchanged".

## 8. Session scope and continuity

Each agent's chats are in the store of its profile home. `agent_runtime/chats/sessions/chat_session_scope.py` is the one
authority for which `state.db` a chat id is read from. Highest first:

| Source | What it is |
| --- | --- |
| an instance stamped `chat_head_kind == "per_profile"` | that agent's own profile home; if it is gone, `chat_head_missing` and no store is opened |
| `RELAY_CONTEXT` | the head of the operator that started a nested turn; not where its target's chats are, so it stands below the row above |
| `ENV_HEAD_HOME` | `HERMES_HEAD_HOME`, which the Launcher sets |
| `INSTANCE_RECORDED` | the instance's `chat_head_home`, only for a named chat |
| `SHARED_ROOT_POINTER` | `<store root>/chat_head_home.json`, written by a process with an explicit head |
| `CONFIG_DECLARED` | `agent_runtime.head_home` in `config.yaml` |
| `AMBIENT_HOME` | the current home: a guess, not authoritative |

An instance's first chat stamps it `per_profile`, unless its profile's home is the process's own or the process's store
already holds a chat of it; then it stays with the process (`chat_binding/chat_heads.py::first_bind_chat_head`).

Never fall back from a missing per-profile home to another store: that writes a chat where nobody reads it.

However a chat is deleted or pruned, in the app or from the command line, no agent names it as its current chat any
more, and its turn facts go with it (`plugins/eternia-harness/__init__.py::forget_deleted_chats`, on upstream's
`on_session_delete`). An archive fires the same hook and changes nothing: the chat can come back.

A chat from before the session owner may have a file in `mission_chat_turns/`; it is read for when its agent was last
used, and nothing writes one.

## 9. The agent create path

`runtime.agent.create` makes the agent, its chat and, in a workspace, its desk in one call
(`agent_runtime/agent_lifecycle/perform.py::perform_agent_create`). `runtime.agent.place` puts one more copy of an existing
agent on a desk by the same steps. Every lock on the path is a file lock, so it is correct without a serve beside it.
Retiring is [06 — The inverse](06-office-and-board.md#the-inverse--one-call-takes-an-agent-off-the-level-and-says-what-left).

**One press makes one agent, and nothing is undone.** In order:

1. who calls, the request itself, the workspace and the right to add there are checked;
2. under the key's lock, the same key with another request is refused (`idempotency_conflict`), and a recorded answer is
   given again with the desk re-read;
3. the seat's lock is taken, so two keys cannot make the same seat;
4. whatever could still be refused is asked: a seat or agent that stands (`placement_conflict`), and the desk, by a dry run
   of the real write. A refusal up to here made nothing and leaves no receipt;
5. the receipt is written, then the agent, its chat and its desk, each only if missing. A place asked
   `without_chat` makes no chat: a saved one is moved onto the copy next, by Eternia or, for a chat on an agent's
   bare name, by `chat_binding/current_chat.py`.

A create that was cut short is finished by the same key. If the desk fails after the agent was made, the agent stays, the
refusal says `rolled_back: false`, and the same key gives it its desk.

**A new agent has its own identity and its own profile** (`agent_lifecycle/independent.py`), and needs a name
(`agent_name_required`, `agent_name_taken`); the runtime never invents one. From its source agent it takes the prompt
(`SOUL.md`), the skill list, the model and a named endpoint. No key, sign-in, chat, memory or folder comes along, and a source
whose prompt holds something shaped like a credential is refused. Its ids come from the placement or the create key, so the
same press finds the agent it already made. `runtime.agent.duplicate` copies memory and skill files too, never a sign-in
(`agent_duplicate.py`). An unknown source agent is `persona_not_found`, kept apart from `persona_roster_unavailable`: one is
the caller's mistake, the other passes.

**What Hermes writes into an agent's `config.yaml`** (`agents/create/persona_seed_defaults.py`), when the profile is made
and again at a start: the agent's own `HERMES_HOME` for each stdio MCP server, `least_used` for each provider with pooled
sign-ins, and `agent.clarify_timeout: 0`, so a question waits until somebody answers. These only where the key is missing.
It also adds the skills an agent chat cannot load to `skills.disabled`; `seed_receipt.json` beside the file remembers which
names are ours, so a person's own entry stays and a skill that fits again comes back.

`correlation_id` is the caller's: it is carried to the desk's event and echoed on the answer, never minted here.
`agent_create_phases.py` logs where the time of `instance_ms` went (`agent_create_phases` in the log).

## Invariants

1. **One id per message, chosen by its sender.** Nothing mints another; nothing joins on time.
2. **The profile's declaration is the sole MCP admission authority**, and no mode crosses it.
3. **A config fault narrows**, and every harness-wide setting is read from the ROOT config, never the active profile's.
4. **Whatever cannot hold refuses the turn before the model is asked.**
5. **The facts line records and never decides.**

## Opt-in follow-up drafts

After a turn the owner can suggest the person's next message: upstream's prediction (`agent/prompt_suggestion.py::predict`),
one text-only request on the chat's own model with the finished turn's prompt, tools and transcript, so it reads the warm
prompt cache. `agent_runtime/turn_run/owner_suggestions.py` holds it to Eternia's setting,
`plugins.entries.eternia-harness.settings.console_suggestions_mode`:

- `off` (the default): nothing is predicted, so nothing is spent;
- `auto`: after a person's turn, unless the last one was asked for within `console_suggestions_cooldown_seconds`; it arrives as
  `prompt.suggestion`;
- `manual`: the turn is kept in memory until the person asks with `plugin.eternia-harness.suggestion.request`; asking again
  gives the same answer.

A turn no person sent, one that failed and an older turn get none. The last 32 chats' turns are kept.
