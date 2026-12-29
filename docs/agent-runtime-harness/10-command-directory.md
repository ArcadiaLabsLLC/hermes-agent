# 10 — Operator command directory

The `hermes harness` commands by task, for a person or an agent in a terminal who wants to look or repair. Eternia works
over RPC methods ([transport](03-transport-and-wire.md)) and runs only a few of these; the
[feature map](reference/fork-feature-map.md#eternias-calls) lists which.

- All commands and flags: `hermes harness --help`, and `--help` after any command
- [Architecture and contracts](00-index.md)
- [In-turn agent tools](harness-skills/harness-runtime-model/references/tool-inventory.md)

The commands are declared in `hermes_cli/harness_parts/parser/`. The recorded list with every flag is
`tests/fixtures/hermes_cli_contract.json` (`python scripts/dump_cli_contract.py --check`).

## Before you start

**READ** only looks; **WRITE** changes saved state; **EXECUTE** starts or steers agent work and can cost money.

Replace `WORKSPACE_ID`, `PERSONA_ID`, `INSTANCE_ID`, `MAP_ID` and the like with values you looked up, never a guess.
Name the workspace on every write: without one, the active workspace is used. After a write, read the same thing back;
that shows what is saved, not what a running Eternia draws.

A profile chooses settings and sign-ins; the runtime root chooses which world you look at. When the command line and
Eternia disagree, compare both first ([where data lives](02-runtime-data-and-shapes.md)).

## Inspect a level — READ

```bash
hermes harness workspace list --json
hermes harness level show --workspace WORKSPACE_ID --json
hermes harness office show --workspace WORKSPACE_ID --full --json
```

- `workspace list`: discover workspace IDs and realm membership.
- `level show`: the workspace's 3D scene.
- `office show --full`: placed actors, unlike `agent list` (definitions) or
  `persona list` (instances). Read `actor_defs[].persona_instance_id` and
  `actor_defs[].item_defs[]`; agent items have `kind: agent`, `display_name`, and
  `position: [x, y]`. Other items may be scenery, not agents. Without `--full`,
  `actors` is a count. An unauthored office can omit `actor_defs` entirely.
- Do not report a complete inventory when `actors_truncated` or
  `actors_unreadable` is nonzero. Review the hold for the exact actor and use its
  `conflict_review_versions` entry; a hold without one cannot be resolved here.

This previews keeping the local copy. Remove `--dry-run` to do it. If the version has changed, look again first.

```bash
hermes harness office resolve-conflict --workspace WORKSPACE_ID --actor ACTOR_KEY --review-version REVIEW_VERSION --take local --dry-run --json
```

Shapes and the `runtime.office.*` calls: [the office surface](06-office-and-board.md).

## Choose and place an agent — READ, then WRITE

```bash
hermes harness agent list --json
hermes harness office show --workspace WORKSPACE_ID --full --json
```

Choose the persona by its `id` from `agent list`, not by its display name. **There is no command that places an agent**:
`runtime.agent.create` makes the instance, its chat and its desk together, and Eternia calls it. Without `position`
the runtime picks a free place. The answer names `persona_instance_id`, `default_chat_session_id`, `actor_key` and
`position`; find that instance in the office readback. Placing sends it no work. `persona instance create` is a repair
command that makes an instance without a desk.

See [the placement verb](06-office-and-board.md) and [the agent create path](05-chat-turn-lane.md).

## Rename, move or retire — WRITE

### Rename the instance

```bash
hermes harness persona instance update-profile INSTANCE_ID --display-name "Launcher Dev — UI" --json
hermes harness persona show INSTANCE_ID --json
```

This changes the instance's name. The label on its desk item is separate office data.

### Move an existing placement (advanced)

```bash
hermes harness office show --workspace WORKSPACE_ID --full --json
hermes harness office actor-upsert --workspace WORKSPACE_ID --persona-instance-id INSTANCE_ID --actor-json actor.json --expect-revision 3 --dry-run --json
```

`actor.json` is an actor object containing `persona_id`, `persona_instance_id`
and `items`, **not** the complete `office show` envelope. Preserve the target's
item IDs and other fields, changing only the intended item's `position`.
The readback calls this collection `item_defs`; the write payload calls it
`items`. Replace example revision `3` with the target **actor's** current
revision, not the surface revision. Inspect the dry-run before removing
`--dry-run` to apply; re-read the same office afterward. On a revision conflict,
read and reconcile rather than forcing. Do not add `--resurrect` as an
error workaround.

The RPC is `runtime.office.upsert`; its rules: [the office surface](06-office-and-board.md).

### Retire a placed agent

```bash
hermes harness persona instance retire INSTANCE_ID --reason "Operator removed placement" --json
hermes harness office show --workspace WORKSPACE_ID --full --json
```

This archives the instance and its desks; the chats stay (`delete` is another name for it; the RPC is
`runtime.agent.retire`). Read `office_archive_failures`: a desk named there is still on the map.

## Chat with an agent

There is no command for it. A chat runs over [the engine door](03-transport-and-wire.md#the-engine-door), with the same
calls upstream's own clients use: `session.create` / `session.resume`, `prompt.submit`, `session.steer`,
`session.interrupt`. An agent writes to another agent with its tool `agent_chat_send`, never by starting a command.

## Environment, maps and folders — READ / WRITE

Inspect (**READ**):

```bash
hermes harness level show --workspace WORKSPACE_ID --json
hermes harness map show --map MAP_ID --full --json
```

The level is the surroundings, the office the agents and things placed in it, and the map catalogue holds named scenes.

Preview changes (**WRITE recipes, dry-run only as shown**):

```bash
hermes harness office set-folders --workspace WORKSPACE_ID --folders "Agents,Desks,Review" --dry-run --json
```

Remove `--dry-run` to apply. The list replaces the old one, so name every folder that should stay; `--expect-revision`
takes the office's current revision. Levels and maps are written only over RPC: `runtime.level.set` / `.clear`,
`runtime.map.set` / `.clear` / `.list`.

## A workspace's repo slots — READ, then WRITE

```bash
hermes harness workspace slots show WORKSPACE_ID --json
hermes harness workspace slots declare WORKSPACE_ID --slots-file slots.json --json
hermes harness workspace slots bind WORKSPACE_ID SLOT /abs/checkout --json
```

- `declare` replaces the whole list of slots; a name left out is gone.
- `slots clone`, `slots env-set` and `slots report` do the rest. Binding, cloning, the environment values and the report
  touch this computer's folders, so over RPC only this computer may ask for them. See
  [Workspace slot methods](03-transport-and-wire.md#workspace-slot-methods).

## Diagnose the connection and runtime — READ

```bash
hermes harness status --json
hermes harness work list --json
```

`status` says which runtime you are talking to: its root, profile and build, and which serves run. An empty panel does
not mean an empty runtime, so compare the root first. How to read the evidence: [observability](07-observability.md),
[boot and lifecycle](04-boot-and-lifecycle.md). Never stop a person's running Eternia to look at something.

## Update a checkout — READ, then WRITE

```bash
hermes harness update check --json
```

`harness update apply` is what Eternia runs with the exact branch and revisions `check` answered. It moves only a clean
checkout: `--mode fast-forward`, or `--mode preserve-and-reset` when the histories parted, which first saves both ends
and then runs `git reset --keep` (`hermes_cli/harness_parts/update/commands.py`).

`hermes update` in a checkout of this fork goes on only when the history is equal, a fast-forward or ahead. Otherwise it
saves both ends under `refs/hermes-update-backups/review-<id>/` (they never expire), changes nothing and exits 2;
`--yes` does not get past that (`hermes_cli/fork_update/update_history.py::guard_fork_history`).

## Run the runtime as a service — WRITE / EXECUTE

A runtime the OS starts outlives every launcher. The templates
are in [reference/service/](reference/service/) — one per OS, each with its own install lines. The command
each one runs, and the stop that drains it:

```bash
hermes harness serve --ndjson --service
hermes harness serve connect --drain
```

Never pass `--parent-pid` to a service. More on it: [multi-device](09-multi-device-runtime.md).

### An agent's bot on a chat app

An agent has a bot of its own. It answers when four things are done:

1. the bot is made: `runtime.messaging.bot.add`;
2. the one switch for all bots is on: `runtime.messaging.switch` with `on: true`;
3. its token is saved with `runtime.messaging.token.set`, from this computer only;
4. you are let in: send the bot a message, find your id under `refused` in `runtime.messaging.bot.list`, and pass it to
   `runtime.messaging.person.allow`, with `owner: true` for your own account alone: it has there what you have in
   Eternia, and answers approvals. Without it a person only talks with the agent.

`runtime.messaging.bot.list` shows its `state`; the calls are in
[Messaging methods](03-transport-and-wire.md#messaging-methods). It answers direct messages only.

The bot runs on upstream's gateway in the session owner. An app is connected only when it has a gate of ours in front of
its adapter (`agent_runtime/messaging/platforms/guard.py::GATES`): Telegram, Discord and Slack. Another app needs a row in `apps.py`,
a gate of its own there, and `test_agent_bots_on_other_apps.py` over a stand-in of it.
The installed edition carries the adapter and library of all three (Discord's without its voice packages); a phone carries no bot.

For a live check without Telegram, `platforms.telegram.extra.base_url` in the agent profile's `config.yaml` names a
stand-in such as `http://127.0.0.1:8081/bot`. Only this computer's own addresses are taken; with any other the bot is not
connected.

A bot set up on the fork's earlier bridge is not taken over: enter its token and the allowed people again. The old
`messaging/credentials.json` in the Hermes home is no longer read and can be deleted; it holds the old token.
