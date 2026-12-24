---
type: adr
id: 0015
status: accepted
date: 2026-10-17
tags: [adr, tests, boot, upstream]
---

# 0015 — Upstream features the fork does not ship leave the suite and the boot path

> [!summary]
> Owner ruling 2026-10-17: the fork never uses, in production, upstream's **desktop/Electron app and
> installers**, **upstream updater and release tooling** (the launcher owns updates), **kanban**, and
> the **messaging platform adapters** (Telegram, Discord, Slack, Matrix, Signal, WhatsApp, Feishu,
> WeCom, DingTalk), and **upstream's Docker image** (owner, 2026-10-17; the Docker *terminal backend* of the
> agent's terminal tool is a separate feature and stays).
> Also unused for TESTS only: the **gateway relay** (its code stays: cron imports it). Also unused:
> **upstream's gateway as a system service** (systemd/launchd/s6): it only works as upstream's product,
> without Mission Control; the owner's headless gateway for the persona system will be the fork's own.
> Platform adapters not named above (webhook, A2A, IRC, Buzz, Photon, Teams, ntfy, SimpleX…) count as
> messaging adapters. Amended 2026-12-24: an app with a gate in front is used (Rules, "Messaging").
> Their upstream test files leave the regular suite (an `unused` reason on the upstream skip list;
> they run only when named), and, except for the relay, the fork's serve and CLI stop importing
> or discovering them (bundle profiles; an import-graph check first). **Cron stays**: standard cron is
> used on desktop today; a launcher-clock cron that also works on mobile may replace it later.

## Context

A whole-tree gate (v0.22.2, 2026-10-16) took 9,657 s at 8 workers; upstream test files are 31,504 of
the 38,887 serial seconds in the gate store. The owner is cutting whole-tree cost by refining the
downstream suite, and asked that production never run features the fork does not ship. By file name
(overlapping): desktop ~737 s, update/install/release ~3,050 s, kanban ~1,300 s, messaging adapters
~610 s.

## Rules

- A feature on this list is "unused". Its upstream test files go on
  `tests/fixtures/upstream_skip_list.txt` with `why` starting `unused` and this ADR cited; nothing
  runs them unless named ([[0016 — No whole-tree run, ever]]); a release merge lists the unused files
  upstream added or removed.
- Code the fork ships that imports an unused feature keeps it importable; a test of that import
  stays in the suite. The production cut is decided by the resolved import graph, never by a name
  match.
- Adding a feature to this list, or taking one off (cron when the launcher-clock cron lands), is an
  owner ruling recorded here.
- **Cron, ruled 2026-10-18** (owner: scrap upstream cron for the fork's own scheduler; 2026-12-11: the
  ruling stands, and a schedule reads the same on every platform with no upstream cron loaded): the
  "launcher-clock cron" this ADR anticipated is `agent_runtime/work_schedules/serve_scheduler.py::ServeTickScheduler`,
  its schedule maths the fork's own `agent_runtime/work_schedules/schedule_clock.py`. On a phone a schedule
  rides the OS. Cron stays on this list as a feature the fork does not run; moving its test files to the
  skip list is a separate ruling (only its two relay tests are there).
- **Kanban is unused for fork code too** (2026-10-18): the fork's kanban modules and the plugin's kanban hooks are
  deleted; Work is the markdown board (`agent_runtime/work/boards/`). An agent is never offered upstream's kanban
  tools (`agent_runtime/chat_tools/personas.py::REGISTRY_HYGIENE_BLOCKED_TOOLSETS`). No test guards the absence.
- **Messaging, ruled 2026-12-24** (owner: "are we using the upstream gateways to discord telegram etc for the personas
  now that we moved into upstreams engine. make sure the personas can use them"): the messaging adapters come off this
  list one app at a time, each once it has a gate in front (`agent_runtime/messaging/platforms/guard.py::GATES`).
  Telegram has one now; Discord is next (`RT-MESSAGING-DISCORD-THROUGH-UPSTREAM-CONNECTOR`). An agent has its own bot,
  connected by upstream's gateway in the session owner, which still runs no cron ticker. Direct messages only; desktop
  only, never a phone. The fork's own bridge of 2026-10-19 is deleted. The other adapters stay unused, and so does
  upstream's gateway as a system service.

## What each bundle leaves out today

`agent_runtime/install_roots/bundle_profiles/`:

- `bundled-desktop.yaml`: the platform adapters (`gateway.platforms`, `plugins.platforms`), the agents' own bots
  (`agent_runtime.messaging.platforms`) and upstream's updater modules. Desktop is switched on in a later slice of the
  2026-12-24 ruling. The kanban plugin still ships.
- `bundled-phone.yaml`: the platform adapters and the agents' own bots, for good, and also kanban and cron with their tools.
