# feat(boot): `is_read_only_invocation()` — a read-only command must leave `HERMES_HOME` untouched

Draft PR body, drafted by lane w1127m-hmfoot1 for row FH-UP-READ-ONLY-INVOCATIONS-NEVER-WRITE-THE-HOME.
Posted only by the owner; the code and its tests are cut on an `up/` branch once the files below
are outside the upstream-sync fence.

## The problem

`hermes sessions export` only reads the home, yet booting it writes into that home whenever it is
writable: `export_scratch_tmp_env` (`hermes_constants`) prepares the scratch tree and its prune
stamp, `setup_logging` (`hermes_logging`) creates `logs/` with the file handlers,
`maybe_run_boot_bootstrap` (`hermes_cli.boot_bootstrap`) records the per-install bootstrap, and
`ensure_hermes_home` (`hermes_cli.config`) scaffolds SOUL.md, `cron/`, `memories/`, `sessions/`.
A tool that points the command at a home it does not own (an import from another install, a
read-only mount, a backup) gets files created in that home, or a failure where it is not writable.
Each writer decides for itself, and none can know the command is read-only: it is a property of the
whole invocation, and these writers run at import or before argparse exists.

## What this PR adds

- `hermes_read_only_invocation.py` (stdlib-only at import, so `hermes_constants` can read it):
  `is_read_only_invocation(argv=None) -> bool`. True only when the command named by `argv`
  is in `READ_ONLY_COMMANDS` (initially `("sessions", "export")`) and carries no mutating flag
  (`--delete-after-verified`, matched as an argparse-style unambiguous prefix). It uses
  `hermes_cli._parser.command_argv`, never raises, and answers False for anything it cannot read.
- One early-return guard at each of the four boot writers above.
- Nothing else: the set is a module constant, so there is no new plugin API and no behaviour change
  for any command outside it.

## Tests

- `sessions export` with a fresh temp home: after boot the home has no `logs/`, scratch, bootstrap
  record or skeleton.
- `sessions export --delete-after-verified` and any unambiguous prefix of it: not read-only.
- a normal command, the gateway, `harness serve`, and tests (argv of pytest): not read-only.
- a malformed argv returns False.
- the four guarded functions still write in a non-read-only invocation.

## Downstream use

Three files return to upstream bytes, and one shrinks: `hermes_cli/boot_bootstrap.py`,
`hermes_constants.py` and `hermes_logging.py` (their only fork change is the guard line), and the
`ensure_hermes_home` guard in `hermes_cli/config.py` (the rest of that file's fork diff stays).
The fork's own `hermes_read_only_invocation.py` becomes upstream's.

Not part of this PR: `hermes_cli/plugins_discovery.py` and `plugins/dashboard_auth/_shared.py` are in
the same lane's list but are not boot writers — they move enable/disable reads and the dashboard
auth section to `load_config_readonly` (PR #125259), and stay on that PR.
