# Fixtures copied from another repository

A test here checks Hermes against a file that lives elsewhere, without needing that repository at run time. The test
holds the copy's hash, so refreshing one is a deliberate change.

## `launcher_qa_profile_allowlists.yaml`

| | |
| --- | --- |
| Source | `EterniaLauncher/docs/stages/qa-reboot/launcher_qa_profile_allowlists.yaml` at `de077f4cb9f551090b24811e0edd6ad1962431e7` |
| sha256 | `05edade189582f6f5781bc705a1628071a43c711f3a6c7a7394a4b29b4f1c291` |
| Read by | `tests/agent_runtime/test_mcp_admission_r2.py`: `READ_ONLY_INCLUDED_TOOLS` / `READ_ONLY_EXCLUDED_TOOLS` of `agent_runtime/mcp/vocabulary.py` equal the file's `reviewer` row (15 allowed, 21 denied) |

Hermes **owns** the policy: what a `read_only` chat may call is those two tables, and no code reads this file when it
admits a server. The included table is a positive list, so a tool Eternia adds later is not registered for a
`read_only` chat until Hermes lists it.

**The copy is behind Eternia** (compared 2026-12-23): Eternia's `reviewer` row now allows three more reads
(`list_app_functions`, `get_console`, `get_shell_presentation`), denies sixteen more tools and no longer has `set_tab`.
Until it is refreshed a `read_only` chat goes without those three.

### Refreshing it

1. Copy Eternia's file over this one; put its new `sha256sum` and commit in the table above and the hash in
   `_LAUNCHER_ALLOWLIST_SHA256` of the test.
2. Run `scripts/run_tests.sh tests/agent_runtime/test_mcp_admission_r2.py`. When the comparison fails, Eternia changed
   what a restricted profile may call: decide whether Hermes follows. If it does, change the two tables **with a
   written security note**, and `_LAUNCHER_QA_TOOL_COUNT` in the test. Never widen the included list just to make the
   test pass.
