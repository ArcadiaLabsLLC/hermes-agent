# Golden cases

Each `*.json` file here is `{"fixtures": {name: fixture}, "cases": [case]}`. Hermes runs the full tree, search and file cases in
`hermes-agent/tests/agent_runtime/test_project_files_spec_cases.py`.
Eternia's document reader follows the same confinement and skip rules; its
own test (`packages/eternia_workspace/test/host/workspace_document_reader_test.dart`)
does not read these files.

A **fixture** is built in a fresh temporary folder `T`; the root is `T/root`:

| key | what it makes |
|---|---|
| `files` | `{path: text}` under the root, UTF-8 |
| `bytes` | `{path: hex}` under the root, raw bytes |
| `dirs` | empty folders under the root |
| `series` | `[{dir, prefix, count, width, suffix, text}]`: `count` files named `prefix` + the index zero-padded to `width` + `suffix` |
| `links` | `{path: target}` symlinks under the root, the target written verbatim (relative to the link's folder) |
| `outside` | `{path: text}` under `T/outside`, beside the root |

Any string in a fixture, request or expectation may be written
`{"$repeat": s, "count": n}` (`s` repeated `n` times) or
`{"$join": [part, ...]}` (strings and `$repeat` objects, joined).

A **case** is `{name, about, fixture, request, expect}`. `request` is
`{verb, path?, depth?, offset?, pattern?, glob?, wildcard?}`. `expect` is one of
`{"refusal": code}`, `{"reply": exact}` or `{"reply_keys": subset}`, and may
add `"within_ms": n`: the runner times the request alone (not the fixture) and
fails the case when it took longer than `n` milliseconds.

A runner that cannot create a symlink on its platform skips a case whose
fixture has `links` and names it as skipped; it never passes it.
