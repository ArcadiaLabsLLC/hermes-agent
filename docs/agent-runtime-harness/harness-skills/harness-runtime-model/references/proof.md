# Proof Expectations (Backend, Launcher, Stage C visual)

"Proof" means exactly what it says: the command you ran, its real output, and the artifact it
produced, reported inside the chat turn that did the work. There are no proof gates or proof IDs.

## Backend

`scripts/test.sh` in the backend repo (Docker: PostgreSQL, Redis, Centrifugo; focused targets go after
it). Read that repo's `docs/testing/README.md` before claiming release proof. Keep the output in
`qa_artifacts/` and name that log in the final report. What counts as release evidence, and what a
deployment is: `harness-qa-verdict`, "Backend And Deployment Review".

## Launcher code

`dart tool/analyze/analyze.dart <dirs>` and `dart tool/run_tier.dart --tier=fake --only=<paths>`; the
rules are in `harness-dev-delivery`, "Launcher Commands".

## Launcher visual proof (Stage C) — the MCP path is the only path

Operator ruling: **Stage C visual proof is the `launcher_qa` MCP server
(`EterniaLauncher/tool/stagec_qa_mcp_server`) driven through the `launcher-mcp-operations` skill, and
nothing else.** There is no capture path in hermes, and no desktop capture or PowerShell script takes
its place. Load that skill and follow it. In outline:

- It drives a QA copy of Eternia, never the operator's: a separate window with its own Hermes
  namespace, so its agents and chats are not the operator's.
- **"Screenshot tab X"** → `mcp_launcher_qa_open_app_tab(tab: X, screenshot: true)`. **"What does the
  QA copy show now"** → `mcp_launcher_qa_screenshot_window`: it draws the attached copy's own frame, with
  no launch, navigation or focus. It cannot show an Eternia the operator started
  (`capture_foreign_window_refused`).
- **Driven proof (navigate, click, sign in, verify state)** → `open_app_tab` to launch or attach and
  sign in, then the semantic controls (or batched `run_actions`), then capture. Leave `reap_stale` out.
- Asking another agent for it: a fresh QA instance per task (`operations.md`), by `agent_chat_send`.
- **Never kill the operator's live Launcher session to take a screenshot.** Stop no QA process you did not
  start, and never give a stale process as the reason for an unrelated test failure.
- Deliver each capture as a `MEDIA:<absolute path>` line, verbatim, on a line of its own.
  Canonical delivery rule: `launcher-mcp-operations` SKILL.md, "Screenshot capture and delivery".
- A picture counts only when it is at least desktop-sized, nonblank, redaction-clean, of the intended build, and its
  `content_state` is `ready` (or `empty` when the tab really holds nothing).

**QA sign-in is the real one, and it is automatic.** Call `mcp_launcher_qa_get_auth_state` first: a
signed-in `stagec-smoke` session is restored on every QA launch. If it reads guest, call
`mcp_launcher_qa_open_app_tab` with `browser_login: true` (`launch_or_attach` does not take it): the QA
tooling signs in with the stored QA account, and you never see or pass the credential. If it answers
`auth_secret_unavailable`, no QA account is reachable on this machine: say so to the owner, then
fall back to `mcp_launcher_qa_begin_pkce_login` and ask him to sign in once from the local URL
file (`open_browser: true` only when he asks). While a sign-in waits, `is_authenticating` is true
and a second begin is refused without disturbing it — do not retry. Production sign-in stays guarded:
never pass `production_lane` on your own initiative.
`mcp_launcher_qa_dev_login` is CHROME ONLY: no token, so backend-backed surfaces stay signed out, and
only a copy with no network but loopback takes it (`dev_login_needs_loopback_only`).

**The self-heal notice.** The first tool reply of a session may carry a text
item that starts with "Note: the Eternia QA tool". Read it by its opening:

- "Note: the Eternia QA tool **was out of date** … rebuilt itself before answering" —
  informational. The answer is from the fresh build; carry on.
- "Note: the Eternia QA tool **is out of date and could not rebuild itself** (<reason>)"
  or "… **is out of date and self-heal is off** (<reason>)" — answers come from the OLD
  build and may be wrong. Relay the sentence to the operator verbatim, with the proof it
  qualifies; do not present those answers as settled.

The structured twin is `_meta.server_build` on every reply: `self_heal` (`rebuilt` |
`failed:<reason>` | `not_needed` | `disabled:<reason>`) and `stale` (true / false, null
when a digest is unknown).

**A build that runs is not a failure.** `launch_qa_build_started` / `launch_qa_build_rebuilding` with a
`build_job`: the tool builds HEAD in the background. Wait for its finish notification (or
`mcp_launcher_qa_build_status` with the `job_id`), then make the same call again. Never start a build
by hand to help it.

**When `launcher_qa` answers any other typed blocker, the blocker IS the answer.** Reply with the
`failure_class`, its message, and what would clear it; `launch_debug_build_locked` names the pid of an
Eternia that is never closed for this. If a rebuild truly is yours to run, it goes to the background
with `notify=true` from a worktree (`harness-dev-delivery`, "Launcher Commands"), never the foreground
and never the primary checkout.

**No `mcp__launcher_qa__*` tools at all?** Check first that the runtime has an MCP client (`mcp.sdk` in
`harness_query` `question=instance`): without the `mcp` pip extra every server looks dead.
`operations.md`, "MCP admission", has every code.
