"""The door of the fork feature ``harness-cli``: the ``hermes harness`` commands.

This file is the MAP and binds nothing: import the module that owns a name, and patch a name in the module that
LOOKS IT UP (W0-G4's rule). Each command module reads its words and calls one runtime feature's door; the logic
lives behind that door, never here.

Parts:

- ``parser/``: the ``hermes harness`` argparse tree, one verb family per module, each handler bound by name and
  imported only when its verb is parsed.
- ``persona/``: the persona, persona-instance and mission-chat verbs: read the words, call the agents or chats
  door, print the result.
- ``gateway_commands/``: the operator's pairing verbs: pair a device, introduce or join a peer, list and revoke
  devices and peers.
- ``status/``: builds the ``harness status`` frame (runs, incidents, agents, chats, providers, dirty repos) for
  the status and verify verbs.
- ``update/``: ``harness update``: checks a Developer Edition checkout's origin and applies a reviewed revision.
- ``usage/``: ``harness usage``: prints each signed-in provider's account limits as JSON or a human table.

Verb families (one module each):

- ``agent_commands``: ``harness agent list`` and ``set-profile``: lists the agent-definition rows and sets
  an agent's profile.
- ``auth_commands``: ``harness auth set-key``, ``login`` and ``mark``: stores a provider key or sign-in through
  the providers door and prints one JSON line.
- ``board``: ``harness board``: lists, shows, creates and edits Mission Boards and their cards through the
  board store.
- ``builds_commands``: ``harness builds``: prints the path of the announced-build registry file.
- ``doctor_commands``: ``harness doctor``: reports the harness's health problems and, when asked, repairs them.
- ``flow_commands``: ``harness flow set``, ``show`` and ``list``: stores Eternia's agent-map document and
  re-steers the existing instances it names.
- ``gateway_identity_commands``: ``harness gateway id`` and ``rename``: shows and renames this install's
  gateway identity.
- ``init_commands``: ``harness init`` and ``install-harness-skills``: creates the runtime store and installs
  the bundled harness skills.
- ``level``: ``harness level show``: hands back a workspace's stored level document verbatim.
- ``map``: ``harness map show``: hands back a stored map document and its name verbatim.
- ``observe_commands``: ``harness observe turn-timing``: lists recent turns' timings from receipts and checks
  them against the latency budgets.
- ``office``: ``harness office``: shows a workspace's office and adds, removes, restores and archives its actors
  and surfaces.
- ``prompt_context_commands``: ``harness prompt-context show``: prints the prompt context a persona turn
  would see.
- ``providers_commands``: ``harness providers``: prints the provider list as JSON or a table.
- ``query_commands``: ``harness query``: answers a harness query, from the running serve when one is up,
  else in this process.
- ``realm_commands``: ``harness realm``: lists, creates, activates and archives realms, and runs realm sync's
  pull, publish, resolve and revert verbs.
- ``roots_commands``: ``harness roots``: lists, sets and unsets the machine's runtime roots.
- ``runtime_commands``: the runtime read verbs: status, health, config, observe, contracts dump, worktree reap,
  instance chat bindings and reconcile, chat history and tool I/O.
- ``serve_verbs``: ``harness serve``, ``serve connect`` and ``serve recover``: starts the serve with the whole
  command tree, connects to a live one, recovers one.
- ``serve_commands``: ``harness serve`` and ``serve connect``: runs the serve process (``agent_runtime.serve_process``)
  over the stdio pipe it claims, with the boot prewarms, and connects a terminal to a live serve.
- ``serve_settle_commands``: ``harness serve settles`` and ``settles rearm``: the argv fallback over the settle outbox.
- ``serve_recover_command``: ``harness serve recover``: reconciles this runtime's service and optionally restarts or
  stops it.
- ``skills_commands``: ``harness skills``: the skill catalog, publishable list, external links, inventory and
  delete.
- ``skills_pending_commands``: ``harness skills pending list``, ``approve`` and ``reject``: the argv twin of
  the pending-skill RPCs.
- ``verify_commands``: ``harness verify``: runs status, snapshot and config as child commands, the focused
  runtime tests and git state into one verification packet.
- ``work_commands``: ``harness work``: lists, peeks at, cancels and restarts the work running right now.
- ``workspace_commands``: ``harness workspace``: lists, creates, deletes, renames, archives and activates
  workspaces, moves them between realms and edits their agent roster.
- ``workspace_slots_commands``: ``harness workspace slots``: the argv mirror of the repo-slot RPCs (show,
  declare, bind, env, report, clone).

Shared pieces:

- ``cli_authority``: the CLI's mint of the serve's authority: a verb that runs a guarded feature asks ``authorize``
  once for ``CLI_CONSOLE`` at its entry and hands the feature the ``AuthorizedCaller`` it mints.
- ``chat_turn_argv``: the two chat-turn verbs' arguments, and the two-verb parser tree an embedded (phone)
  serve binds instead of the whole tree.
- ``entry``: the ``hermes harness`` entry ``plugin.yaml``'s setup row names: builds the whole command tree, times
  the build, and wraps every handler with the start-time setup and error envelope.
- ``errors``: the harness CLI's refusals: each refusal's error code, exit code and hint, and the one error
  envelope.
- ``mission_chat_door_binding``: hands the runtime's mission-chat door the CLI handler that creates a persona
  instance.
- ``operation_result``: the one printer: writes every verb's result as JSON, fields, a table or quiet output.
- ``query_serve_route``: sends a query to the running serve over its loopback socket's argv lane.
- ``request_json``: reads ``--request-json`` (a file path or inline JSON) into one object.
- ``start_time_setup``: what a harness process sets up first: seeds the persona profile defaults and installs
  the process globals.
- ``verb_runner``: runs a store-backed verb, prints its result, or renders its refusal as the error envelope.

Files of this feature outside its home:

- ``hermes_cli/namespace_cmd.py``: ``hermes namespace``: probes, lists, seeds, moves, resets and deletes the
  install's profile and account namespaces, one JSON object per verb.
- ``plugins/eternia-harness/dashboard/plugin_api.py``: the plugin's dashboard routes: promotes a raw Hermes
  profile to a persona, and gates the model-download routes.

Entry: ``entry`` (the plugin's parser setup) builds the tree and wraps every handler; no other part imports it
(W0-G6).
"""

from __future__ import annotations

__layer__ = "models"
__all__: list[str] = []
