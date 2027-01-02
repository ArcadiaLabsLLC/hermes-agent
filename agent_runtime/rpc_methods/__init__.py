"""The RPC methods (fork feature ``rpc-methods``): answers each Eternia call: checks its params, calls one feature
door and shapes the answer.

The serve (``agent_runtime.serve``) carries the calls: its method lane's protocol, ``@method`` registry, dispatcher
and manifest. This feature is the wiring above it (the fork extraction runbook, "RPC methods are the wiring"): each
verb family registers its handlers with the serve's registry when it loads, and this door imports every family in
the original registration order, so ``method_names()`` and ``manifest()`` are the same table. The serve process
imports this feature at start-up (``agent_runtime.serve_process``); nothing else imports it, so the door publishes
no names.

Modules (verb families and their shared helpers):

- ``account_fence``: declares whose facts every read-tier method answers and hides a workspace's facts from an
  account that may not read that workspace, answering as if missing.
- ``identity``: the shared reply for agent edits (create, duplicate, delete, portrait, character) that turns the
  ``agents`` door's refusals into error frames.
- ``office_read``: ``runtime.office.get/subscribe``: reads and watches a workspace's office, and logs
  every office write.
- ``office_actor_writes``: ``runtime.office.upsert/remove``: adds, changes or removes one actor row in the office.
- ``office_surface_writes``: ``runtime.office.resolve_conflict``: resolves a conflicting office write.
- ``level``: ``runtime.level.get/set/clear``: reads, saves and clears a workspace's level document.
- ``map``: ``runtime.map.list/get/set/clear``: lists, reads, saves and clears map documents.
- ``prefab``: ``runtime.prefab.*``: lists, reads, saves and clears a profile's prefab shelf.
- ``agent``: ``runtime.agent.*``: creates, places, retires, duplicates, deletes and previews edits to agents, and
  lists templates and the agent directory.
- ``chat_send_params``: reads ``peer.agent_chat.execute`` and channel message params into the chat turn's typed
  sends.
- ``chat_refusal_codes``: the wire code of a chat verb's refusal, by its reason.
- ``chat_verbs``: a chat's standing rule and its turns' audit.
- ``chat_goal``: ``runtime.chat.goal.*``: sets, reads, pauses, resumes and clears upstream's goal engine on a chat.
- ``artifact_readers``: who reads what a chat or a workspace holds, taken from the request's connection.
- ``channel``: ``runtime.channel.message``: takes one inbound message from the owner's own external gateway
  (Telegram and the like) into an agent.
- ``client``: ``runtime.client.capabilities``: records which server-to-client requests a connected client can
  answer.
- ``operator_inspection``: a conversation's models, settings, controls, memory, permissions, skills and approval
  answers, without running a turn.
- ``operator_history``: a conversation's checkpoints and undo/redo history: preview, apply, restore and recover.
- ``operator_subagents``: lists and inspects a conversation's child agents and sends them commands.
- ``console_operations``: the Agent Console's agent settings: model, profile, context, skills, permissions,
  toolsets, flows, prompt context and skill sync.
- ``console_suggestions``: the suggestion setting, read, written and watched.
- ``instance_history``: ``runtime.mission.list``: the account's native conversation directory.
- ``running_work_scoped``: ``runtime.work.running.scoped``: what is running now in one chat, agent or workspace,
  polled by revision, and which dispatches settled.
- ``work``: ``runtime.work.cancel/restart/background.promote`` and running lists: stops, restarts, backgrounds and
  lists what is running now.
- ``work_tasks``: ``runtime.work.<operation>``: the board Task operations, run off the reader lane.
- ``batch``: ``runtime.batch.*``: plans, starts, watches, stops, approves and lands a dispatcher batch of board
  rows.
- ``schedule``: ``runtime.schedule.*``: arms, disarms, lists, pauses, resumes and moves the serve's clock that starts
  agent turns.
- ``scope``: ``runtime.workspace.use`` and ``runtime.realm.use/create/set_default/archive/unarchive``: switches
  the active workspace or realm and manages realms.
- ``workspace``: ``runtime.workspace.*``: creates, renames, archives, unarchives and deletes a workspace, moves it
  between realms and lists its conversations.
- ``workspace_slots``: a workspace's repo slots, recipes, category, artifacts and chat share/fold, and
  an agent's slots and recall.
- ``workspace_reads``: reads workspaces, realms, operator channels and an agent's steering, fenced to the
  asking account.
- ``read_frames``: the read-tier calls' shared frame: their honoured params, id and scope readers, the account
  fence's refusal and the list and detail answers.
- ``agent_reads``: ``runtime.persona.instance.list/subscribe/resolve`` and ``runtime.persona.list/get``: a
  workspace's agents as lean rows and their watch, agent templates and alias resolution.
- ``agent_removals``: ``runtime.persona.instance.removals``: who took an agent off the map, fenced to the reader.
- ``chat_reads``: ``runtime.persona.chat.get``: one chat by its id.
- ``list_watch``: ``runtime.lists.subscribe``: watches every list Eternia reads by call and pushes which one moved.
- ``prompt_reads``: ``runtime.skills.installed.list/get``: the installed skill catalog.
- ``realm``: ``runtime.realm.sync.*``, ``.agents.*``, ``.adopt``, ``.publishing.push``: syncs, publishes and
  adopts a realm through the realms door.
- ``media``: ``runtime.media.index/get``: lists and streams media by handle, in chunks shared with the peer lane.
- ``project_files``: ``runtime.files.status/diff``: git status and one file's diff in this device's project
  folder.
- ``agent_files``: ``runtime.agent.files.*``: browses, reads, searches and writes an agent's roots as one confined
  file tree.
- ``device_copies``: ``runtime.device_copy.*``: keeps a copy of a phone's agents and chats on its owner's computer and
  hands it back.
- ``peer``: the ``peer.*`` calls one install serves another: ping, agent chat run and cancel, media, announce,
  roster and thread read.
- ``gateway_peers``: lists and watches paired installs and their rosters, and reads and sets this machine's LAN
  listen and access settings.
- ``peer_roster``: asks a paired install who is on it, on this install's behalf, and caches the answer
  (``runtime.gateway.peers.roster``'s body).
- ``gateway_actions``: ``runtime.gateway.id/introduce/peers.join/devices.list``: this install's
  identity, pairing and device list.
- ``reverse_lane``: ``runtime.gateway.reverse.*`` and ``.call.*``: phone grants, offers and accepts, and dialing,
  listening for and hanging up device calls.
- ``provider``: ``runtime.provider.*``: model providers: catalog, models, sign-in, keys, usage, refresh and
  sign-out.
- ``provider_agent_scope``: answers a provider read for one agent, under that agent's profile, the way its turn
  would run.
- ``default_model``: ``runtime.default_model.set/get``: reads and saves the serve profile's default model and
  provider.
- ``profile_identity``: ``runtime.profile.identity.get``: which profile this serve runs, beside the one a terminal
  ``hermes`` would edit.
- ``profiles``: ``runtime.profiles.avatar`` and ``.avatar.set``: reads and saves a profile's avatar image; ``.faces`` reads
  its faces.
- ``speech``: ``runtime.speech.*``: speech model status, load and unload, streaming recognition, synthesis and
  call settings.
- ``text``: ``runtime.text.summarize``: one short summary through the user's own auxiliary model.
- ``local_inference``: ``runtime.embed.texts``: text embeddings from a small local ONNX model.
- ``local_models``: ``runtime.local_models.readiness``: whether this Hermes could run a model, before its download.
- ``admission``: ``runtime.admission.*``: lets another Hermes process reserve, release and read the shared
  local-model memory budget.
- ``health``: ``runtime.health``: the same health block ``harness health`` prints.
- ``build_status``: ``runtime.build.status``: whether this serve runs the code that is installed.
- ``characters``: ``runtime.characters.*``: lists and reads character sheets and runs their generation steps
  (compose, rows, turnaround, reroll, recolour).
- ``character_assignment``: reads, sets and restores an agent's character, its appearance and portrait, with
  revision checks.
- ``pets``: ``runtime.pets.thumb``: a pet's portrait, bytes inline.
- ``lens``: ``runtime.lens.*``: Eternia Lens: create, list, watch, episodes, proposals, receipts, budget, ingress
  and undo.
- ``lens_recipes``: ``runtime.lens.recipe.*``: lists, shares, withdraws and adds a workspace's shared Lens
  recipes.
- ``skill_modes``: ``runtime.skills.mode.set``: sets one skill auto (an agent may change it) or manual (only you).
- ``skill_grants``: lists, adds and removes a workspace's own skills, and lists and shares a realm's folder
  skills.
- ``events_after``: ``runtime.events.after``: Lens and agent-turn events after a durable cursor, for a webhook
  source catching up.
- ``journal_cursor``: an event-log cursor as text, ``<journal id>:<logical offset>``, written and read back.
- ``discussion``: ``runtime.discussion.*``: the discussions feature's calls and its change feed.
- ``messaging``: ``runtime.messaging.*``: the agents' bots on chat apps, who may write to them and their tokens.
- ``first_call``: a feature's function named to a family and loaded when it is first called, so the greeting's list of
  calls loads no feature.
- ``lazy_families``: registers the families that load on first ask, where the profile ships them (local LLM,
  discussions, Work tasks, batch, messaging).

Stores written: none directly; every write goes through the owning feature's door.
"""

from __future__ import annotations

from agent_runtime.rpc_methods import (
    character_assignment,
    office_read,
    office_actor_writes,
    office_surface_writes,
    level,
    map,
    prefab,
    agent,
    channel,
    operator_history,
    operator_inspection,
    console_suggestions,
    operator_subagents,
    console_operations,
    running_work_scoped,
    instance_history,
    scope,
    workspace,
    workspace_slots,
    work,
    media,
    project_files,
    agent_files,
    device_copies,
    peer,
    gateway_peers,
    gateway_actions,
    reverse_lane,
    provider,
    default_model,
    profile_identity,
    speech,
    text,
    local_inference,
    local_models,
    admission,
    health,
    build_status,
    chat_verbs,
    chat_goal,
    schedule,
    realm,
    client,
    characters,
    pets,
    profiles,
    lens,
    lens_recipes,
    skill_modes,
    skill_grants,
    events_after,
    agent_reads,
    agent_removals,
    chat_reads,
    list_watch,
    prompt_reads,
    workspace_reads,
    lazy_families,
)

__layer__ = "lanes"

__all__: list[str] = []
