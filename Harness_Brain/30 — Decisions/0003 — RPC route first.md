---
type: adr
id: 0003
status: accepted
date: 2026-09-05
tags: [adr, transport, mission-control]
---

# 0003 — RPC route first

> [!summary]
> **Every touched write lane moves to the hermes method lane by manifest membership.** The aim decides the destination (a Mac runs the turn as its own operator's). argv is a fallback **marked for delete**. Cited as R-C4 in `EterniaLauncher/docs/archive/mission_control/remote-chat-parity.md`.

## Context

Console chat send / steer / new-chat were argv-only, and a Mac's send was refused because the launcher's own lowering hit an argv wall: a parameter the argv template could not carry. The answer was a method carrying the whole verb surface plus a `params` block in the manifest.

## Decision

A write verb is a `serve_rpc` method with a `params` block; the launcher lowers by manifest membership. New argv verbs are refused. Existing argv paths are deleted when the launcher no longer lowers them (which ones is read from the launcher when the row is built).

## Consequences

- The manifest (`agent_runtime/serve_methods/serve_rpc/method_manifest.py`) publishes `methods` and a `params` block for the methods that declare one; the recorded copy is `tests/agent_runtime/serve_rpc_manifest.expected.json`.
- A paired device has only the method lane: the argv lane answers it `argv_lane_unavailable` (`agent_runtime/serve_process/request_dispatch.py`).
- The CLI contract fixture changes when an argv verb is deleted; the same wave re-vendors the launcher's copy (`EterniaLauncher/test/features/mission_control/fixtures/hermes_cli_contract.json`).
- The serve's argv lane itself survives (`agent_runtime/serve_process/argv_lane.py::ArgvLane`), and many write verbs still have an argv twin for the operator's own command line.

## Alternatives

Widen the argv lowering per verb (rejected: every widening is another wall waiting).
