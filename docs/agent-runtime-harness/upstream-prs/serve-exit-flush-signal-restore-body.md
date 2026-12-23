# test(tui_gateway): the SIGTERM exit-flush test restores SIGINT too

Draft pull request body, not sent: upstream pull requests wait for the owner's word (`FH-UPSTREAM-PRS-REBASE-V0231`).
The code and its tests are cut on an `up/` branch then.

## The problem

`tests/tui_gateway/test_serve_exit_flush.py::test_sigterm_flushes_populated_session_into_state_db`
saves only the previous SIGTERM handler, but `install_exit_flush_signal_handlers` replaces SIGTERM
**and** SIGINT. `_restore_signal_state` restores the saved entries and then clears
`_exit_flush_prev_handlers`, so after the test SIGINT is still `_handle_exit_flush_signal`, now
chaining to nothing, for every later test in the process.

## The change

Save every handler the installer replaces before installing:

```python
prev = {signum: signal.getsignal(signum) for signum in (signal.SIGTERM, signal.SIGINT)}
signal.signal(signal.SIGTERM, _prev_handler)
```

(`_prev_handler` is still the chained SIGTERM target; `prev` holds the pre-test handlers, so
`_restore_signal_state(prev)` puts both back.)
