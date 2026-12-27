# 01 — System Architecture: the entities and how they relate

What the things in the runtime are, who owns what, and how agents, workspaces and realms fit together. How a turn
runs is [05](05-chat-turn-lane.md); where state lies on disk is [02](02-runtime-data-and-shapes.md); the calls are
in [03](03-transport-and-wire.md).

## The features and their order

`agent_runtime/` is one folder per feature. A feature's `__init__.py` is its door: code outside the folder imports
only from it. Features have layers and one written order; new code imports only downward
(`tests/tooling/test_fork_import_layers.py` counts what still breaks this, and the count may only fall). Which
features exist, what each does, its layer and its files are in the generated
[fork feature map](reference/fork-feature-map.md); do not list them anywhere else.

## The chat-only lane

A placed agent does its work in a chat turn on upstream's session owner ([05](05-chat-turn-lane.md)).

- A request from another agent (`agent_chat_send`) is an ordinary queued send in the target's chat. The answer comes
  back as one queued turn in the sender's chat (`agent_requests/delivery_turn.py::format_dispatch_delivery`).
- One write to a chat runs no turn: a child's short summary for its parent
  (`chat_verbs/return_summary.py::return_summary_to_parent_session`).
- An agent's tools and MCP servers come from its **profile**, never from its role.

## The entity chain

**1 — The agent (persona, template).** `vocabulary/persona_records.py::AgentPersona`: name, role, skills, budgets
and the Hermes profile it is bound to. The profile holds its model, tools (`toolsets:`) and `SOUL.md`. Personas are
data: rows in the store over entries in config (`agents/identity/roster.py::ensure_persisted_personas`); the store
wins. Role `disabled`, and the retired id and role `pm`, stay in the catalog but never get an instance
(`agents/identity/persona_lifecycle.py::is_runtime_persona`).

**2 — The placed agent (instance).** `PersonaInstance`: one copy of an agent, standing in a workspace, with an id
(`personainst_…`) that outlives any one chat. The id comes from the placement
(`persona_instance_id_for_placement`). An agent without an instance is only a template. No instance is special:
retire, duplicate and delete treat them alike.

An id from outside the store must pass `canonical_persona_instance_id` first. The profile of an instance is its
persona's, read through `persona_profiles`; do not store it twice.

**3 — The chat.** `default_chat_session_id` names the chat the instance has loaded. The saved chats belong to the
agent, and an instance can load another one (`chat_binding/persona_chat_move.py::move_chat`). The chat row is
written **before** the pointer (`chat_binding/chat_bind.py::durable_chat_root`): a pointer without a chat refuses
every send. The instance's `mode` is stored, not worked out: binding a chat writes `chat`, taking it off writes
`configured`.

**4 — The desk.** `OfficeActor` with its `OfficeItem`s (`vocabulary/office_records.py`), one file per actor. Its key
is the instance id, or the persona id for an actor without an instance. The actor, not the item, is the unit of
merging, so an agent and its desk travel together.

**Placed means 2 and 4 together.** Neither store stands for the other:

- a live instance with no desk is a notice; `harness office actor-restore` brings a deleted desk back;
- a desk whose instance is gone is a defect: nobody can message it.

### Making and removing an agent

- `runtime.agent.create` makes a **new** agent with its own persona and profile and, when a workspace is named, its
  first instance and desk. `runtime.agent.place` gives an **existing** agent one more instance. Both run the same
  steps (`agent_lifecycle/perform.py`).
- The instance and its chat are written before the desk. A desk naming an agent nobody made could not be repaired;
  an agent without a desk gets one from the same press. A retry with the same key finishes what is missing.
- Without a `position` the runtime picks the first free slot (`office/layout_policy.py`); Eternia shows
  the one it is told.
- `runtime.agent.retire` archives the instance and every desk bound to it, and names each desk it did and did not
  archive (`agent_lifecycle/agent_retire.py`). A retry answers the same, archives any desk that came back, and shows
  the first call's result as `first_attempt`.

The calls and answers are in [05](05-chat-turn-lane.md#9-the-agent-create-path) and
[06](06-office-and-board.md#the-placement-verb--where-an-unaimed-create-lands-and-what-it-hands-back).

### Agents that stay on this computer

An instance stamped `adopted_from_global`, and a profile's own channel, are private to this computer
(`vocabulary/instance_kind.py::is_machine_local_instance`). Moving one to another workspace does not change that. A
missing workspace alone says nothing about sharing.

Realm publish asks `scan_instance_visibility` once, over live **and** archived rows, and leaves private agents,
their desks and any reference to them out. If one row does not read, the publish is refused: a short roster would
look like agents that were removed.

## The agent graph — enforcement-free

The graph says who steers whom, and nothing else. It never schedules, gates, starts, creates or deletes anything.

- A chart is one document named after its owner (`runtime:<instance>`), stored whole
  (`flow_charts/flow_graph.py`). It decides only its owner's outgoing edges. Other edges on it are kept as drawn and
  reported, never applied. So two leads' charts add up instead of overwriting each other.
- `steered_by` holds the parents in the order they were added. Only an instance can be a parent. `spawned_by` says
  who made the instance (an agent or `operator`) and is never an edge.
- Taking the last edge away keeps the child's goal (`steering.clear_parents`).
- A save takes the locks in this order: realm writer, chart, steering. A pull already holds the realm writer, so any
  other order can deadlock.
- An archived chart goes to `flow_graphs_stale/` and its last revision is kept, so an editor with an old copy cannot
  overwrite a new chart.

The agent reads its place in the graph in its `## Runtime Situation` block (`turn_context/hud/fields.py::HUD_FIELDS`),
which says so even when nobody steers it. The calls are in [03](03-transport-and-wire.md),
"Agent Flow".

## Realms and workspaces

A **workspace** is one scene with its roster. A **realm** groups workspaces and is what gets shared
(`vocabulary/place_records.py`; stores `store/workspaces.py`, `store/realms.py`). A workspace is in one realm at
most. A realm is one of two kinds:

- **local** (no `server_id`): no account owns it. It may have a private repository of its own
  ([09](09-multi-device-runtime.md#a-local-realms-personal-repo));
- **server-bound**: the Eternia backend says who its members are and what each may do.

Which agents a realm publishes is `agent_publish_mode`: `workspace` takes the agents its rosters and desks need,
`selected` adds a chosen list. The needed ones always go, so a pulled desk never names an unknown agent.

A workspace made from another (`workspace_admin/workspace_template.py`) copies desks, roster and settings, never
chats or history.

### Who may do what

One rule answers for every surface: `workspace_access/access.py::AccessCheck`. Do not write a second one.

| Who asks | Reads | Starts a run | Changes content |
| --- | --- | --- | --- |
| This computer's operator, naming no account | everything | everywhere | everywhere |
| The account this namespace belongs to | everything here | anywhere no account owns; a server realm it may publish | a server realm it may publish |
| Another paired account | what no account owns; server realms it may pull | the same places, where a server realm needs `publish` | a server realm it may publish |

- Only the operator changes a workspace no account owns.
- An archived workspace can be read; a run or a change is refused, for the operator too.
- "Could not ask the backend" is its own answer, never a no: a list then says it is incomplete.
- When the backend cannot be asked, the namespace's own account goes by what Eternia last told this process
  (`realm_membership/known_rights.py`). If nothing was said, a run waits and a change is made here; the backend still
  refuses to publish it.
- A caller that may not read a thing gets the same answer as for a thing that is not there.
- An agent is not added to a realm whose account may only read it: the realm would never receive it.

Whose chats somebody may open is a separate rule, in [02](02-runtime-data-and-shapes.md#the-account-stamp).

### Which agents an agent sees

`agents/workspace_scope.py` decides who is offered to an agent and whom a bare agent name means:

- an instance in a workspace counts only there; one with no workspace counts everywhere; with no active workspace,
  everyone counts;
- a private instance without a place is left out for bare names;
- a bare name with no instance in reach is placed when the operator asks, and refused `no_instance_in_scope` when an
  agent asks.

This limits offers, not identity: an exact `personainst_…` id works across workspaces, and steering reads the full
roster.

## Realm sync

A realm is shared through a git clone of its own on each computer. **Publish** writes this computer's records into
the clone, commits and pushes. **Pull** merges the team's commits and then lets each family decide what to take. The
calls and answers are in [03](03-transport-and-wire.md).

### Which git runs a sync

`realm_git/git_plumbing.py::sync_git` hands every sync one of two backends behind one port (`git_port.SyncGit`): the
computer's git program, or dulwich, which is Python, on a phone. The setting `realm_sync.git_backend` alone decides,
and only the phone build sets it. Never look for a git program to decide: a computer without one must fail in words. A
step added to the port goes into both, and `tests/agent_runtime/test_realm_sync_git_port.py` tests both. The phone's
half must keep these:

- it starts no process;
- it checks by itself that a push only adds commits, because dulwich would replace a teammate's work;
- it speaks https only, sends the sign-in to its own address and never along a redirect, and writes it into no git config;
- where both sides changed the same lines the team's copy wins (`realm_git/merge_theirs.py`). It is our own code because
  dulwich's needs a GPL package.

A realm's website is published from a computer only (`publishing_not_on_this_device`).

### Permission

`realm_membership/git_authorization.py::_authorize` asks before any remote work. A server realm needs a short-lived
credential from Eternia and a yes from the backend; no credential, no answer or a no all **refuse**. Publish and pull
refuse whole. Status still answers from the local clone with `remote_checked: false` and the reason; without a local
clone it refuses too.

Credentials never go on a command line, into a log, an event or an answer.

If the member loses access, the realm becomes a local one here and gets new ids as soon as nothing runs, so a later
re-join brings the team's realm fresh beside it (`realms/membership/realm_leave.py`, `realm_rekey/`). The realm's records stay
on this computer and nothing changes at the team. The clone is removed, and with it this computer's copy of the
realm's skills folder; the skills changed here and never published move to the skills archive first
(`shared_from.kept_skills`).

### How a publish goes

`realm_sync/publish.py::publish_realm_sync` refuses when:

- the clone is behind (`sync_behind`), or holds a commit this computer has not applied yet (`sync_not_adopted`): pull
  first. Publishing then would write older records over the team's;
- a file holds a secret, a raw profile `config.yaml` is among them, or a persona definition holds a path of this
  computer.

Dot-files and the folders in `EXCLUDED_SKILL_DIRS` inside a realm's skills folder never go out: they stand in the
clone's own `.git/info/exclude`, never in a committed `.gitignore` (`realm_sync/sync_repo.py`).

A field or document a pull held goes out as the **team** has it until the member decides. The commit names the member
by public id only, never by name or address.

### How a pull goes

`realm_sync/pull.py::pull_realm_sync` first writes the workspace and realm records, then runs `PULL_APPLIERS` in
order. **The order matters:** persona definitions and profile files first, because they settle which agents are the
realm's here and a new instance takes its role from the definition; instances before charts, because a chart without its owner looks like an orphan;
workspace deletes last.

**A pull writes only what is this realm's here** (`realm_families/belongs.py::RealmsOwn`): a workspace whose record
names the realm, or that this computer does not hold; an agent shared with it, or a shipped one; a placed agent, desk,
chart or slot list of one of those workspaces. Anything else is refused with a row in the report (`records_refused`,
or the family's `refused`), never written and never deleted later, and this computer's publish leaves it in the realm.
A workspace moved to another realm of a server comes from the target once the realm it left has let it go here. The
person's own realms, with no server, follow a move at once.

Each family compares three copies, local, team and last agreed, and does one of four things: take the team's, notice
both are equal, keep the local change, or **hold** when both changed. A pull never overwrites a local change. Something
missing from the team's copy is not taken as a delete, because it may only be a short read. Desks are the exception:
a missing one was removed, unless some desk file did not read; then nothing is archived. So are prefabs shared to the
realm: a copy the realm dropped goes here too, unless it was changed here; the original is not touched. A definition that is taken goes
into the store's record, not into config, because the store wins.

| Family | Unit | On a clash |
| --- | --- | --- |
| Workspace and realm records (`realm_sync/record_merge.py`) | field | held, the local value stays |
| Desks (`realm_families/office_sync.py`) | actor | held; a desk the team removed is archived with its agent |
| Persona definitions (`realm_families/persona_config_pull.py`) | persona | held |
| Placed agents (`realm_families/persona_instance_sync/`) | instance | held. Its model, provider, API mode and reasoning effort never travel; other folders of this person's wait (`folders_waiting`) |
| Charts, levels, maps, shared prefabs, Lens recipes | whole document | held, the team's copy parked |
| Profile files such as `MEMORY.md` | file | held; also when the profile was not made here for the realm. Refused when no shared agent runs in it |
| Skills | git | git's merge |

A whole document is kept as the bytes it came in, and taken, kept or held whole, never merged
(`realm_kit/document_family.py::DocumentFamily`). A new kind of document is one more instance of it.

Held records and profile files are settled with `harness realm sync held` and `resolve`.

### The realm ledgers on a pull

`deleted_workspace_ids` means "gone from **this realm**", not "gone": a workspace moved to another realm is on it
too.

- The ledger and its lifts are **united** on a pull, never replaced, or one member's publish could undo another's
  delete. For a lift and a delete of one workspace the newer wins; at the same time the delete wins
  (`realm_sync/ledgers.py`).
- A pull leaves a workspace alone that this computer holds under another realm.
- When a pull brings a workspace into the realm, it is taken out of the realm that held it here.
- A realm never lists a workspace its own ledger names.
- `archived` on a realm is this computer's flag and never travels. The server decides a server realm's name, id,
  default workspace and address.

### What travels of an agent

- **Definition** (`realm_families/persona_config_projection.py::PERSONA_DEF_ALLOWED_KEYS`): an
  allowlist, built from the resolved record. Model, provider, API mode and `repo_scope` stay: they depend on the
  computer. An agent Hermes ships goes as a reference only.
  A shared agent keeps the receiving computer's own settings (`realm_families/kept_here.py`): its profile, autonomy,
  memory and context files, MCP servers and restored toolsets are never written by a pull or a revert, and a budget is
  only lowered. What the realm has for them is noted, so the agent still compares and publishes as the realm has it until
  the person changes one here. An agent this computer has no record of gets one, with the narrowest settings, in a
  profile made for it; when the realm's profile name is taken here it gets another, translated both ways. A phone copy is
  the same person's own agent and brings its settings (`settings_travel`).
- **Instance** (`realm_kit/persona_instance_contract.py`): every field is in exactly one of three sets: travels,
  worked out again on arrival, or stays. A test fails for a new field in none of them. An instance arrives only
  through `replicate_instance`, never as a raw file, and tells `persona_instance.replicated`: nobody here made it.
- **Chart**: nodes with their positions and edges in the order drawn. The view position stays. A pulled chart never
  changes steering, which travels with the instance. A node whose agent has not arrived is kept and named in
  `unbound_node_agents`.
- An edge to a parent that has not arrived is dropped and written down. A later pull puts it back, but only if nobody
  changed the agent since (`steering_healed`).

A new field stays on its computer until somebody adds it to an allowlist. What was left out is listed in the answer.

### Local drift, and the two exits from it

Status says what is not published yet. The two exits are to publish it or to revert it. `store_drift.items` lists each
row that can be reverted; what is not in that list cannot. If the roster of agents does not read whole, no agent,
desk, chart or definition is listed, since a short roster would look like removals (`realm_sync/drift.py`).

`harness realm sync revert <realm> --item FAMILY:CONTAINER:KEY` (or `--all`) puts such rows back to the last pulled
copy (`realm_revert/`). It needs no network or credential and never tells the realm that something was deleted. An
empty container (`FAMILY::KEY`) is a real address for a row without one, not a wildcard. `--to <version>` restores an
older published version.

- Every row it brings in passes the same check as in a pull (`realm_revert.py::admission_refusal`).
- A desk, instance, chart or level that only this computer has is archived. So is a skill that was never published
  (its row's `archived_to`, under the shared skills folder; `--all` drops the commits the team never
  took, and moves a new skill in them there first); **changes** to a published skill are overwritten. A definition, office surface or Lens recipe that only this
  computer has is refused (`refused_no_upstream`).
- A family that shows drift needs its row in `realm_revert_families.py::FAMILY_ARMS` in the same change. Maps and prefabs
  have none and show none.

## Skills

### Pointers, not copies

An agent's skill list holds pointers (`skills/pointers.py`): `local/<skill>` is this computer's shared skills folder,
`realm/<realm>/<skill>` that realm's folder in its clone. Each is looked up in its own folder alone, so two skills
with one name never collide.

- An agent has a skill only through a pointer on its persona, its instance or its workspace. No realm hands out its
  skills by itself.
- A realm's skills live in its clone. Editing one edits it there, publish commits it and a pull updates it for every
  agent that points at it. Git merges clashes.
- Sharing a skill copies its folder into the realm (`realms/membership/skill_share.py`), your own as well as another
  realm's; the one it came from stays. This computer records where the copy came from and never publishes that. Skills
  Hermes ships cannot be shared; share a copy under another name.
- After you share your own, the realm's workspaces and agents point at the realm's copy and everybody else keeps yours.
  An agent that also works outside the realm keeps its list; only its seats in the realm get one of their own
  (`skill_repoint.py`). When you leave the realm, whatever pointed at that copy points at yours again.
- A realm skill with a secret or a forbidden file is refused when it is looked up, whoever published it.
- A workspace in a realm changes its skill list only for somebody who may publish that realm.

### Who may change a skill

Each skill is `auto` or `manual`, in its `SKILL.md` as `edit:` (`skill_review/skill_modes.py`). An agent's
`skill_manage` write to a `manual` skill is refused. Without the key a skill is `manual`, unless an agent made it on
this computer.

### A shared skill somebody changed waits

A change to a realm's skill works on this computer at once. It leaves with an ordinary publish only when it is known to
be the person's: what they shared, restored, or switched the mode of through Eternia (`realm_kit/skill_change_record.py`).
Every other changed skill, whoever or whatever changed it, a terminal command too, stays here; the publish takes the
rest and names it in `held_agent_skills`.

Status lists each such skill with its diff and its `content` (`agent_skills`). It goes out with a publish that names
the skill **and that content**: `agent_skills: {skill: content}`, or `harness realm sync publish --agent-skill
SKILL=CONTENT`. That is the person's yes to what they saw, so a skill that changed since stays, and one that changes
while the publish runs stops it (`sync_skill_changed`).

- `by_agent` and the agent's name are there only when an agent's `skill_manage`, `write_file` or `patch` made the last
  change. The note is made before the write; if it cannot be made, the write is refused.
- An agent cannot delete a shared skill, and the review after a turn cannot change one (`skill_review/skill_modes.py`).

### The skills Hermes ships

The source is `docs/agent-runtime-harness/harness-skills/`; the list is `CANONICAL_SHARED_SKILL_IDS`
(`install_roots/profile_home.py`). A turn reads the **installed** copy in the shared skills folder and refuses any
other for these names. Edit the source, never the installed copy, then install.

These install it: every serve boot, a realm pull, `harness install-harness-skills`, and a `git pull` when the clone
has `git config core.hooksPath .githooks` (`git pull --rebase` does not run that hook). A replaced copy is archived.

`scripts/verify_harness_skill_install.py` installs and then checks two things: that the copies are equal, and that
each `SKILL.md` stays under its size in `skills/install.py::SKILL_SIZE_CEILINGS`. A `required_preload` skill is read
in full by every agent that lists it, so its length is a standing cost; put detail in `references/`. A shipped skill
without a ceiling fails.

`harness skills link-external` links the shared skills into the skills folders of Claude Code and Codex, where those are
installed (`skills/external_links.py`). It replaces a link of the same name, never a real folder or file.

## Persona identity

`turn_run/persona_runtime.py::mission_chat_surface_message` builds the chat's system message in this order:

1. who the agent is (`mission_chat_identity_prompt`);
2. its profile's `SOUL.md`, or the shipped one for an agent Hermes ships. **A missing one is never replaced by the
   operator's**, or the agent would speak as somebody else;
3. the channel's rules: tools, permission, asking, no invented facts;
4. the operator's guidance for this agent;
5. the workspace's `AGENTS.md`, after a line saying it describes the repository and does not change the rules.

Upstream puts that message in the middle of three parts (`agent/system_prompt.py::build_system_prompt_parts`): its
own fixed text, then this message and project files, then the skills index, memory, time and environment. Memory and
project files are there only if the persona asks for them.

**Nothing that changes per turn may go in this message.** The provider caches on its exact bytes, and one changed
character bills the whole prompt again. Such facts go in the turn's own note (`turn_context/authority_given.py`). A
running chat keeps the prompt of its first turn.

**Drawing characters is handed on.** An agent asked for a character or sprite sheet sends the work to the teammate
whose skills include `harness-charsheet-authoring`, picked from the roster and never by a remembered id. An agent
that has the skill does it itself.

### A Hermes profile becomes an agent

A named profile made outside Eternia (`hermes profile create`) gets a persona of its own, `profile_<name>`, the next
time `runtime.persona.list` (at most every 15 seconds) or `runtime.agent.directory` is answered
(`agents/profiles/profile_persona_discovery.py`). Nothing is started or placed.

- Only a live profile that is really set up counts: never `default`, a deleted one, or a leftover folder with an empty
  `.env`.
- A profile that a persona already names, that a shipped agent uses, or that belongs to an agent's own copy gets none.
  An id that is taken is logged and left alone.
- The persona starts proposal-only, with the profile's memory on and no tool grant. Later edits to it stay.
- A failed look is logged and tried again; it never reads as "no profiles".

### Character sheets

`characters/charsheet/` draws an agent's sprites step by step behind `harness characters`; which one an agent wears is
[character assignment](character-assignment.md).

- `harness characters auto` runs all steps in one go and resumes where work exists. It approves the reference picture
  by itself, so use it only when the person asked for the whole way. It stops at the first refusal and has no override for
  handedness.
- Every picture goes through `characters/charsheet/pipeline/provider.py::_generate_image`.
  `HERMES_CHARSHEET_DRAFTSMAN=fake` puts a free, fixed drawing in its place for tests, and every answer then says
  `"draftsman": "fake"`. Any other value is ignored.

## Invariants

- An instance id is derived from the placement, never made up per call.
- A chat pointer is never stored before its chat exists. Opening another chat never cancels other work.
- A chat minted for one instance is not bound to another; a retired instance is bound to nothing.
- Archive, never delete: desks, instances, charts and the copy of a shipped skill that an install replaces move aside. Without the trace a stale copy from
  a teammate would bring them back.
- A role gives and limits nothing: no tool, no server, no ceiling. An unknown role is active.
- A create receipt keeps what was made, not a picture of it: a replay reads the desk again and says
  `actor_fresh: false` when it cannot.
