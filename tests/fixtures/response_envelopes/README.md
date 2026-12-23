# CLI response envelopes

What `hermes harness … --json` really prints, for Eternia's tests. `scripts/generate_agent_runtime_response_fixtures.py`
writes them through the real parser and handlers, each case in an isolated root of its own, offline; never edit one by
hand. `tests/agent_runtime/test_response_contract_fixture.py` makes every case again and requires the same bytes.

- `work_list_empty`, `work_peek_not_found` and `realm_sync_status_not_found` run against an empty runtime.
- `realm_sync_status_remote_unreachable` (the realm's git `origin` was never created) and
  `realm_sync_status_auth_denied` (a credential issued for another realm) need state first; the generator's
  `FIXTURE_ARRANGEMENTS` builds it.

Three things are replaced so the bytes repeat: `error_id`, `checked_at`, and the case's temporary root (`<case-root>`).

Eternia commits identical copies in `test/fixtures/hermes_responses/`, and one run writes both: name its checkout or
worktree with `--launcher-root` or `ETERNIALAUNCHER_ROOT` (the built-in default fits one machine), or pass
`--no-mirror`. When that folder is missing the run exits 2, after writing the files here. Commit the copies in Eternia
in the same change.
