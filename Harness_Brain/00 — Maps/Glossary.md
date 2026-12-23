---
type: map
tags: [map, glossary]
aliases: [Terms, Vocabulary]
---

# Glossary

The fork's words. Upstream's (session, gateway, tool, skill, profile) keep upstream's meaning. The entity model is
[01](../../docs/agent-runtime-harness/01-system-architecture.md).

| term | meaning |
|---|---|
| **Harness** | The fork's runtime: `agent_runtime/`, `hermes harness …` and the plugin `plugins/eternia-harness/`. |
| **Persona** | An agent's template: its personality, profile, skills and tool servers. Data, not code. |
| **Persona instance** | One placed agent made from a persona (`agent_runtime/vocabulary/persona_records.py::PersonaInstance`), with its workspace, its chat and its own model choice. |
| **Chat root** | The session id a chat keeps while upstream continues it under new ids. |
| **Session owner** | Upstream's gateway, sessions only: the process that runs every chat's turns for one runtime root. On a phone it is a thread of the app. |
| **Serve** | `hermes harness serve`: the process Eternia starts and asks. It starts the session owner and is not where a turn runs. |
| **Policy door** | `authority_turn`: the one place Eternia's rules are put around a turn. |
| **Submission id** | The id of one message to a chat. It joins the message, its turn, its facts and its history row. |
| **Turn facts** | The one line a turn leaves in `<profile home>/turn_facts/<chat root>.jsonl`. A record; nothing decides from it. |
| **Lend** | What a sender gives one message's turn and no other: a folder, skills, a model, a time limit. |
| **RPC method, argv lane** | A method registered with a tier, the way every new write goes; and a command line sent over the serve's pipe, a fallback a paired device does not have. |
| **Tier** | `read` or `console`: what a caller must hold to run a method (`agent_runtime/vocabulary/callers.py`). |
| **Realm, workspace** | A realm is shared through a server and a git copy; a workspace is one scope of agents, skills and repositories in it, or local without a realm. |
| **Repo slot** | A repository a workspace names; each machine fills it with its own folder (`agent_runtime/workspaces/`). |
| **Office, actor, surface** | The agent map: an actor is a placed agent on a workspace's surface. |
| **Work board** | The queues of the brains (`type: queue` notes) shown and written as rows: `agent_runtime/work/`. Not upstream's kanban. |
| **Lens, Episode** | Lens watches what a person points it at; when a rule breaches it opens an Episode, which may become one agent turn. |
| **Paired device, peer** | A device that uses this install; another install this one asks. Both in `agent_runtime/devices/`, with separate credentials. |
| **Namespace** | One complete data root beside the install (`hermes-namespaces/<id>`), an account has its own; it borrows the install's code read-only (`agent_runtime/install_roots/namespace_layout.py`). |
| **"base"** | Always say which: the **base root** is the install's own data root and no namespace; the **base profile** is `profiles/base`, the serve's head profile; the **base agent** is the instance `personainst_base`. |
| **Machine id, install id** | One id per computer (`machine-id.json` in the namespaces folder); one id per namespace (`gateway/install.json`), which is also the commit identity of its Work writer. |
| **Address** | The typed name of anything: `machine:…/namespace:…/persona-instance:…/chat:…/turn:…` (`agent_runtime/vocabulary/address.py`). |
| **Runtime root, store root** | The folder with the harness's own files, `HERMES_AGENT_RUNTIME_ROOT`; under a namespace it is `agent-runtime/`. |
| **Door** | A feature's `__init__.py`: the only thing others may import. |
| **Upstream door** | A module in `agent_runtime/upstream_doors/` that reaches a private upstream name for the others. |
| **Seam** | The added line where an upstream file calls the fork. |
| **Footprint** | How much of upstream's files the fork changes, printed as `[up-fp]`. |
| **Ratchet** | A list or number that may only shrink. |
| **Killing mutation** | The one edit a check is proven to catch. |
| **Receipt** | A log line or file that proves a step happened. |
| **Contract dump** | A recorded copy of what Eternia reads (`tests/fixtures/hermes_cli_contract.json`, `charsheet_payload_contract.json`). The repository that moved goes red. |
| **Lane** | One worktree, one builder, one task. |
