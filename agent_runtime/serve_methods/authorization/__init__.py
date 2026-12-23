"""Who may call what on the serve: the call policy's mint and the connection checks it hands the features below.

Plan: ``docs/agent-runtime-harness/planned/call-authorization-option-a.md`` (owner ruling 2026-12-19, option A; Ruling A,
``docs/agent-runtime-harness/archive/authorization-chokepoint.md``, keeps the gate at the RPC front door, mirrored
at the CLI entry).

- ``authority``: ``authorize``, the decision plus the one mint of an ``AuthorizedCaller`` on an allow; the serve's
  dispatch and the CLI entry call it, and guarded features take the token it mints.
- ``callers``: who a live connection is (``caller_for_connection``, the one place a connection becomes an
  ``RpcCaller``) and whether a caller is this machine's owner (``is_machine_owner``) or you, the signed-in user, on any of your devices
  (``is_signed_in_user``).
- ``method_tables``: the peer, channel, Allow-access-off and console-only method tables.
- ``decision``: ``authorize_call``, the policy's arms and ``paired_device_answers``; the token's ``permits`` re-asks it.
- ``turn_tokens``: the serve's random per-turn token for a turn's requester, put in the turn's command env and
  forgotten when the turn ends; a ``harness`` verb relayed with it runs as that requester.
- ``connections``: ``remote_connection``, whether a live connection is one of your devices or installs, handed to
  the devices feature's drop functions so it never identifies a connection itself.

Outside code imports ``agent_runtime.serve_methods``, never this folder.
"""

__layer__ = "lanes"
