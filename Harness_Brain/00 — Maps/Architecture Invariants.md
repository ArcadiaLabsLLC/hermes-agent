---
type: map
tags: [map, invariants, rules]
aliases: [Invariants, Rules, Hard Rules]
---

# Architecture Invariants

What must not be broken, one line each, with where it is explained or checked. The full text is behind the links.

## Runtime

1. **A home is read when it is needed, never when a module loads.** Pytest imports before a test moves `HERMES_HOME`, so a
   module-level `get_hermes_home()` writes test data into the real store. Checked by
   `tests/test_no_frozen_hermes_home.py`, whose list only shrinks.
2. **Every chat's turn runs on upstream's session owner**, one per runtime root, in the serve, and ours meets it at one door,
   `agent_runtime/turn_run/authority_policy.py::authority_turn`. No second turn engine. [[Touching a chat turn]].
3. **Chat is the only lane.** Work, a schedule, Lens and another agent all send one message to a chat.
   [[0008 — Chat is the only lane]].
4. **Nothing of ours keeps a state the turn or the store already records, and nothing of ours polls around a turn**
   (owner 2026-12-20; the [owner's design rules](../../docs/agent-runtime-harness/reference/fork-extraction-runbook.md#the-owners-design-rules)).
5. **The profile's declaration is the only authority for tool servers.**
   [[0009 — Profile declaration is the sole MCP admission authority]].
6. **One access rule**: who may read or change a workspace or a realm is asked of `agent_runtime/workspace_access/`, on
   every surface.
7. **A write is an RPC method**, and it declares the tier its caller needs; there is no default tier
   (`agent_runtime/serve_methods/serve_rpc/registry.py::method`). A paired device has no other lane.
   [[0003 — RPC route first]].
8. **An answer Eternia reads only gains keys.** A receipt is a log line, never a new key. A removed command, flag or key is
   an Eternia button that fails: read the contract dump's diff before you regenerate it
   ([03](../../docs/agent-runtime-harness/03-transport-and-wire.md)).
9. **One serve holds a runtime root.** A serve that lost the lock starts no session owner and no background work.
   [[Touching serve and boot]].
10. **The phone runs the same code in one process.** Never assume a second process, a program on PATH or a desktop module:
    `agent_runtime/phone/` and `agent_runtime/install_roots/bundle_profiles/bundled-phone.yaml` say what is not there.

## Repository

11. **An upstream file gets an added line or nothing.** [[Fork Boundary Map]].
12. **A feature is one folder behind one door**; upstream and other features import the door, never a module behind it.
    Checked by `tests/tooling/test_fork_import_layers.py`.
13. **Upstream comes in as a real merge of a release tag.** [[Merging upstream]].
14. **Nothing gates a push; the checks are commands someone runs**, and a red is never put on an allowlist to pass.
    [[0002 — No push gates, checks are tests]], [[0010 — Stale sweep and ratchets first, never baseline]].
15. **Never bare `pytest` over a directory, never the whole tree.** [[Running the tests]].
16. **A MOVE and a CHANGE never share a commit; a file stays under 800 code lines.**
    [[0007 — Flat 800-line ceiling and bulk mode]].
17. **A domain doc says what is built and names the code.** What is not built is in `planned/`. When code moves, its doc moves
    in the same change.

> [!important] Test a row's premise before you fix it
> A filed row is often right that something is wrong and wrong about why.
