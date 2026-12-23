# The runtime manuals — index

The Hermes service that Eternia's Mission Control and Intelligence use. It owns agents, their chats, workspaces,
realms, the office, the board and the sign-ins to model providers. Every page here says what the code does today.

## By question

| Page | What it answers |
| --- | --- |
| [01 — System architecture](01-system-architecture.md) | What the things are: persona, instance, chat, desk, realm, workspace, skill; how a realm syncs; who may do what |
| [02 — Runtime data and shapes](02-runtime-data-and-shapes.md) | Where everything is kept: the store root, addresses, namespaces, chats, shared chats, the event log, Lens data |
| [03 — Transport and wire](03-transport-and-wire.md) | How a client talks to the runtime: the serve, the engine door, the calls, who may make them, what a value means |
| [04 — Boot and lifecycle](04-boot-and-lifecycle.md) | The desktop and phone builds, what happens from start to ready, the session owner, shutdown and restart |
| [05 — Chat turn](05-chat-turn-lane.md) | One turn from the accepted message to the reply: queue, model, tools, approvals, results of helpers |
| [06 — The office surface](06-office-and-board.md) | Placing, moving and removing agents on the map; conflicts; the todo board |
| [07 — Observability](07-observability.md) | Which lines the runtime logs, what they promise, and the tools that read them |
| [09 — Multi-device runtime](09-multi-device-runtime.md) | One account on several machines and a phone: pairing, grants, calls between devices, sign-ins, the runtime that outlives Eternia |
| [Lens](lens.md) | Watching numbers: monitors, feeds, rules, and the one agent turn an alarm starts |
| [Characters and portraits](character-assignment.md) | Which character an agent wears and which picture stands for it |

## By call

| Page | Calls |
| --- | --- |
| [Providers](runtime-provider-methods.md) | `runtime.provider.*`: list, sign in, keys, usage, the default model |
| [Speech](runtime-speech-methods.md) | `runtime.speech.*`: local voices and transcription |
| [Text](runtime-text-methods.md) | `runtime.text.summarize` |
| [Embeddings](runtime-local-inference-methods.md) | `runtime.embed.texts` |

## By job

- [10 — Commands by task](10-command-directory.md): look at a level, move or retire an agent, run the runtime as a service.
  Every flag: `hermes harness --help`.
- [11 — Gate directory](11-gate-directory.md): every check, what it guarantees and what runs it.
- [Fork code runbook](reference/fork-extraction-runbook.md): adding, moving and deleting fork code. What each feature does
  and owns: the [fork feature map](reference/fork-feature-map.md) (generated).

## The other folders

- `harness-skills/` — the skills Hermes ships; installed from here, so code reads them.
- `reference/` — the feature map, its sources and the service templates.
- `planned/` — designs that are not built yet. When one is built, its lasting facts move into the page above that owns
  them and the plan is deleted in the same commit.
- `upstream-prs/` — texts of upstream pull requests not sent yet; a text goes when its pull request is filed.
- `archive/` — history. It may be wrong; never cite it for what the code does.

## The rules

1. **A page says what the code does, and each statement was looked up in the code.** Name the file and the symbol, never a
   line number. Another page, a docstring or a comment proves nothing.
2. **What is, not what was.** No dates, shas, lane names or stories. Work that waits is a queue row or a plan.
3. **When code moves, its page moves in the same change**, or the statement goes.
4. **No new page while one of these fits.** One place per fact; the others link to it.
5. **The repository is public.** No names of people, machines or accounts, and no open security fault.
