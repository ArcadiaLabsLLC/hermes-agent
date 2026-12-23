# Changed-line mutation claims

A **claim** says "break this line and that test goes red". `tests/mutation_claims.json` holds them; the gate picks
the ones a diff touches and proves each.

```bash
python scripts/changed_line_mutation_check.py --base <merge-base>          # run it
python scripts/changed_line_mutation_check.py --base <merge-base> --list   # only say what it would run
python scripts/changed_line_mutation_check.py --claims-for <path>::<symbol>  # which claims sit here, before a rewrite
```

It runs each focused test command once unbroken (one that fails stops the run), then applies one mutation at a time
and requires the claim's test to fail. The original bytes are put back in a `finally` after every claim. Exit 0 all
killed, 1 a mutant survived, 2 refused (a stale claim, a red baseline, the lock, the time budget).

A claim is selected when the diff changes its own lines or any line inside its `symbol`. The report also names each
changed production file that carries no claim, as information. In CI the `mutation-claims` job of
`.github/workflows/fork-gates.yml` runs it: against the merge base on a pull request, against `HEAD~1` on a push.

## Never share the worktree with a test run

The gate **rewrites source files in place**. Anything else that reads the tree meanwhile (a test run, an editor's
test-on-save) reads broken source and goes red over nothing. A second mutating run in the same tree is refused:
the first holds `.mutation-gate/lock`, and the refusal prints who holds it. Nothing checks whether that process still
lives, so after a crash delete the file by hand. `--list` and `--claims-for` change nothing and take no lock.

## The bound is wall clock

`--wall-budget-seconds` (default 900; CI passes 600, the reason stands beside the call) is checked before the first
mutation and between claims, never inside one, so an overrun stops with a report of what ran and what is left. A long
landing passes a larger budget of its own. The number of claims is printed and never judged. The budget bounds the run
time, not the quality: never drop a claim to fit.

## Writing a claim

Add it in the same change as the fix it guards. Fields: `id`, `path`, `symbol`, `operator`, `find`, `replace`, `test`
(the command, as a list; `{python}` and `{repo}` are filled in), and optionally `platforms` (`["posix"]`,
`["windows"]`; elsewhere the claim is reported as skipped) and `derived_at`. An unknown field is refused.

- **`symbol` is resolved, not a label**: a dotted definition (`OfficeStore.archive_actors_for_instance`, a module
  constant), then if you like `/<words>` saying which line you mean. `module` means the whole file: for an import or a
  module-level binding, and then only a change of its own lines selects the claim. A symbol that no longer exists
  stops the run and the error names the symbol that holds the text now.
- **`find` must occur exactly once inside that symbol**, not in the file. A block that moved or was re-indented by one
  constant (up to 16 columns) is still found; the run then prints `RE-ANCHORED`.
- **`derived_at`** is the commit the text was last thought through at. When the file has moved since, a selected claim
  prints `WARNING: stale derivation`. That is a prompt to look, never a failure. Without the field nothing is said.

## Exceptions

`mutation_exemptions.yaml` (written as JSON, so the selector needs no YAML package) must name for each: `id`, `path`,
`symbol`, `operator`, `reason`, `owner`, `issue`, `expires`. Reasons: `equivalent`, `observability-only`, `generated`,
`contract-out-of-scope`. An expired one stops the run. There are none today.
