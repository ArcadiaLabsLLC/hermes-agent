"""Who may call what on the serve: the call policy's mint and the connection checks it hands the features below.

Plan: ``docs/agent-runtime-harness/planned/call-authorization-option-a.md`` (owner ruling 2026-12-19, option A; Ruling A,
``docs/agent-runtime-harness/archive/authorization-chokepoint.md``, keeps the gate at the RPC front door, mirrored
at the CLI entry).

- ``authority``: ``authorize``, the decision plus the one mint of an ``AuthorizedCaller`` on an allow; the serve's
  dispatch and the CLI entry call it, and guarded features take the token it mints.
- ``connections``: ``remote_connection``, whether a live connection is one of your devices or installs, handed to
  the devices feature's drop functions so it never identifies a connection itself.

Outside code imports ``agent_runtime.serve``, never this folder.
"""

__layer__ = "lanes"
