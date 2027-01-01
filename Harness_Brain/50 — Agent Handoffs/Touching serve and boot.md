---
type: handoff
program: agent-runtime-harness
tags: [handoff, program/agent-runtime-harness]
---

# Touching serve and boot

For any change to `hermes harness serve`: its boot, its socket and gateway lanes, drain, restart, and how it starts the
session owner that runs the chats.

> [!important] A green suite does not prove a restart
> This code decides whether the runtime survives an Eternia restart. A change to boot, drain or takeover is proven by a real
> boot whose receipts you read (below), on a QA copy ([[Dispatching a lane]] § 8).

## Read order

1. [`04-boot-and-lifecycle.md`](../../docs/agent-runtime-harness/04-boot-and-lifecycle.md): boot and shutdown, stage by
   stage.
2. [`03-transport-and-wire.md`](../../docs/agent-runtime-harness/03-transport-and-wire.md): frames and drain.
3. [`09-multi-device-runtime.md`](../../docs/agent-runtime-harness/09-multi-device-runtime.md): other computers and phones.

## Where things are

- **Command**: `hermes_cli/harness_parts/serve_commands.py::_cmd_serve` (needs `--ndjson`; `--service` with `--no-socket`
  exits 2), `serve connect`, `serve recover`.
- **Process**: `agent_runtime/serve_process/`. `session.py::serve_loop` builds one `ServeSession`; its state is on that
  object, so look for who else reads an attribute you change. Requests: `handle_message.py::OP_HANDLERS`.
- **Parts**: `agent_runtime/serve/` (socket, records, `lifecycle/`). **RPC methods**: `agent_runtime/serve_methods/`.
- **On the phone** the same gateway runs inside the app: `serve_process/embedded_authority.py`.

## The boot order

`session.py::_run_in_scope`, then `_boot_and_serve`:

1. the `booting` frame, before any heavy work;
2. a store written by a newer build is refused, before anything is written;
3. skills, request state, standard streams;
4. the socket lane. One serve holds a root's lock (`SocketOwnerLock`); a second `--service` says
   `serve_owner_exists` and exits 0;
5. its records: `serve_instances/<pid>.json`, its error log, its end reason; then the boot sweeps;
6. the session owner's start, on its own thread, only in the serve that holds the lock and only with
   `HERMES_SESSION_OWNER_CHATS=1`;
7. the request pool, the gateway lane, the `ready` frame, and only then the background workers.

## Hard rules

- **A serve that lost the lock starts no owner and no background work.** Two runtimes on one store is the defect, never a
  fallback.
- **The session owner runs on a thread of the serve** (`serve_process/embedded_authority.py`) and ends with it. Its lock and
  control socket lie in the root, never in the agent's home the process started in; that home stays the process's own, or
  its keys would count as the root's own agent's. `owner_whole.py` says whether it carries Eternia's part. What makes its start short is in `owner_start.py` and `owner_tool_servers.py`.
- **Nothing stands or loops without a reason.** `owner_loops.py` holds back the gateway's loops that Eternia has no use for
  until a Hermes window comes or a `/loop` is saved. A new thread or endless loop fails
  `tests/tooling/test_loaded_code.py` or `test_owner_loops.py` until its line says why it cannot wait or end.
- **Drain refuses new work and lets running work end** (`serve_process/drain.py`, `drain_ops.py`): 30 s by default, and over
  the socket never less. Every path sends one last frame before it exits. Exit 3: work was still running at the
  deadline. 75: a request refused while draining, ask the next runtime.
- **An idle restart waits for real work**: `serve/lifecycle/serve_idle.py` says what counts.
- **The home is whatever the process was given** (`--namespace`, `-p`, `HERMES_HOME`). Never write a fixed profile path;
  read the record's `hermes_home`.
- **The `ready` frame and the `harness serve boot timeline:` line are read by Eternia**: change them with their readers.
- **Never start a serve by hand from a test**, and never the machine's own.

## Receipts to quote

The `booting` and `ready` frames (`ready` carries `boot_timeline`), the boot timeline log line,
`serve_instances/<pid>.json`, `<pid>.ended.json` with the reason it ended, `<pid>.stderr.log`, and the last frame of a drain.

## Tests

`tests/agent_runtime/test_harness_serve.py`, `test_serve_*.py`; for the owner `test_owner_start.py`,
`test_owner_change.py`, `test_owner_whole.py`; the whole of it, as Eternia starts it, `test_one_program.py` and
`test_closing_eternia.py`.
