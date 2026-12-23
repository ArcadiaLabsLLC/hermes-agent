---
type: operations
tags: [operations, windows, tests]
---

# Windows console signal safety

On native Windows `os.kill(pid, 0)` does not ask whether a process lives: signal 0 is `CTRL_C_EVENT`, and it can stop every
process of the console, the operator's own sessions among them. `start_new_session` does not give a Windows child
its own console.

## The rules

- **Ask whether a process lives** with `gateway.status._pid_exists`, or
  `hermes_cli/_subprocess_compat.py::pid_exists_stdlib` where only the standard library may load. In tests, `psutil`.
- **A test worker starts with `CREATE_NO_WINDOW`** (`scripts/_fork_runner.py`), so it does not share the runner's console.
- **The test guard refuses Ctrl+C and Ctrl+Break events on Windows**, for a test's own children too: being a child does
  not prove a console of its own (`tests/_fixtures/live_system_guard.py::_guarded_kill`). A test that must signal
  marks itself `live_system_guard_bypass` and makes its own console.

## The killing mutations

Change one of these places and its test must fail (both files run on Windows):

| mutation | test |
|---|---|
| the supervisor's `_pid_alive` (`tui_gateway/host_supervisor.py`) asks with `os.kill` | `tests/test_windows_process_safety.py::test_collection_and_supervisor_query_processes_without_signalling` |
| the stale-lock sweep (`tests/_fixtures/gateway_lock_dirs.py`) asks with `os.kill` | the same test |
| the guard lets console events through | `tests/test_windows_process_safety.py::test_guard_refuses_console_events_even_for_own_pid` |
| the runner drops `CREATE_NO_WINDOW` | `tests/scripts/test_run_tests_parallel_downstream.py::test_windows_worker_does_not_inherit_runner_console` |

None of them needs a real signal: the probe replaces `os.kill`, and the console test only lists a console's members.
