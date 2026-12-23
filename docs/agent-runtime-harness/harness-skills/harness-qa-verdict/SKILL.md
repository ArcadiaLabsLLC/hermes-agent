---
name: harness-qa-verdict
description: QA discipline for Eternia work — what counts as evidence, choosing the narrowest correct analyze/test/screenshot command, when visual/Stage C proof is required, and reporting verdicts and gaps honestly on a chat turn.
metadata:
  hermes:
    surfaces: [mission_chat]
    modes: [standard]
    load_policy: recommended
---

# Harness QA Verdict

Use this skill for QA review of Eternia implementation work, and for choosing the narrowest
correct command when Launcher work needs static analysis, a focused test, or a Mission Control
screenshot. There is no proof runner, no proof store and no gate: run the command yourself.
Your verdict is an opinion delivered in chat, worth exactly as much as the evidence you
looked at. Stage C proof means a real screenshot or video taken through the `launcher_qa` MCP server.

## What Counts As Evidence

- Review what was actually run and captured, in this order: the exact command and its exit
  status, the focused test/analyzer output, and the Stage C artifact for any visual claim.
  Prose is not evidence.
- Judge final outcome coverage, not every intermediate patch. Keep these separate: focused
  command evidence, visual runtime evidence, visual acceptance evidence, unrelated failures,
  and caveats.
- Dev self-test output and observed tool traces are good triage context. For a visual claim
  they are not sufficient — a screenshot or video of the specific changed UI state is.
- If acceptance text names an exact command or path such as
  `tests/agent_runtime/test_*.py`, only evidence covering that path counts.
- When a command was adapted for Windows safety (for example pytest timeout-disabling
  flags), compare against the originally requested target. Do not reject a passing run
  solely because the executed command carries safety flags.
- Missing evidence is not an implementation defect. Say exactly which lane is missing and
  what the minimum acceptable replacement is; do not manufacture a blocker or a pass.
- Inspect only the exact files, functions, and commands the claim depends on. Repeated
  broad searching means you are looping: stop and report what you reviewed and what gap
  remains.
- Do not patch the code yourself, and do not approve a visual claim with no visual evidence.
- Never use `flutter --version`, `flutter doctor`, `where flutter`, or `which flutter` as
  evidence that Launcher code works. Those are readiness signals only.

## Before Launcher Windows / Stage C Proof

- **Never close or kill a running Eternia** (`eternia_launcher.exe`) to rebuild, attach or
  capture: it can be the operator's, and it runs the serve your own turn may be on.
  Leave `reap_stale` false. The QA server runs its own copy beside it, builds what it
  needs, and replaces its own broken copy. When a build is refused because a running Eternia
  holds the files (`launch_debug_build_locked`), report the pid and ask.
- Reviewing an artifact: check which build it shows (`app.runtime`, `app.parity` in the
  launch answer). A picture of an older build does not prove a newer change.
- Do not blame ordinary `flutter test` failures on a running Launcher; inspect the output.
- If a matching screenshot/video already exists for the same target, state and build, inspect it
  rather than asking for another copy.

## Choose The Narrowest Analyze And Test

Run these in EterniaLauncher; `docs/agent_context/HEAVY_COMMANDS.md` there is the rule.

- Analyze the folders that changed, in one call: `dart tool/analyze/analyze.dart <dir> <dir>`.
  Mission Control: `lib/features/mission_control test/features/mission_control`. The QA surface:
  `lib/core/qa test/core/qa`. With no folder it analyzes everything: the full release gate only.
- Test with `dart tool/run_tier.dart --tier=fake --only=<paths>`, naming the test files that cover
  the claim (find them with `git grep -l <symbol> -- test packages`). A bare `flutter test` is another
  population, and its exit 0 is not a verdict. The whole tier runs only when the operator
  asks for the full suite.
- Report the command, its exit status, and the failure excerpt. Do not paste whole logs into
  the chat; keep the artifact and carry a pointer.

## Stage C Screenshot Essentials

- A screenshot of a tab is ONE `mcp_launcher_qa_open_app_tab(tab: <tab>, screenshot: true)`
  call (attach or launch, navigate, settle, capture). It may answer that a QA build is running
  (`launch_qa_build_started`): wait for that build and call again.
- `mcp_launcher_qa_screenshot_window` draws the attached copy's current frame; with nothing attached
  it answers `app_not_attached`. It takes `label`, `out_dir`, `max_retries` and `retry_delay_ms`; the
  `screenshot_stabilize_ms`, `screenshot_max_retries` and `screenshot_retry_delay_ms` knobs
  belong to `open_app_tab` only.
- Both draw the frame inside the app. Never focus, restore or maximize a window, and never
  take a desktop capture instead.
- The QA copy runs the machine's Hermes install in its own namespace, so its agents and chats
  are not the operator's. There is nothing to pin: `hermes_profile`, `hermes_home` and
  `harness_runtime_root` are refused. `app.runtime` in the launch answer says which Hermes ran;
  a `code_source` other than `developer` is not proof of the operator's install.
- Look at the picture before you call it done: `content_state` must be `ready` (or `empty` when
  the tab really holds nothing), and a blank or low-information frame is refused by
  name. Report the exact refusal and retry once.
- The full MCP workflow (sign-in, semantic controls, delivery format, pitfalls) lives in the
  `launcher-mcp-operations` skill.

## Backend And Deployment Review

- A green local test is not a production deployment. The backend's release is
  `bash scripts/deploy.sh`, started by the operator or the parent session and proven by the running
  image's SHA; a push to its `main` deploys nothing, and there is no staging step. If a lane was
  not run, say it was not run.
- Accept as backend release evidence only a full `scripts/test.sh` run (Docker: PostgreSQL, Redis,
  Centrifugo) that exited 0 with tests run, with its log in `qa_artifacts/` naming the commit
  (the backend's `docs/testing/README.md`). A focused run proves only what it touched; a
  mocked-only run proves nothing for a release.

## QA Verdict

Say, in plain chat prose:

- the verdict — approved, needs fixes, or blocked;
- exactly what you reviewed (commands, artifact handles, files);
- which coverage lanes were `reviewed`, `not_required`, `missing`, `blocked`, or `failed`;
- for anything missing: the one exact lane, and the minimum acceptable replacement.

Findings must cite artifact handles, command names, or safe relative paths — never raw logs
and never absolute local paths. Route a cross-stack gap by messaging the right agent with
`agent_chat_send`.

## Request Missing Proof

When a lane you need was never run or the artifact is stale, name exactly one lane, say why
the existing evidence is insufficient, and state the minimum acceptable replacement. Then
ask the party who can produce it — the operator, or the agent that owns that repo, via
`agent_chat_send`. Nothing is blocked while you wait.

## Report Blocker

Use when evidence cannot be collected or reviewed at all because of an external,
environmental, or tooling blocker. Include exact redaction-safe detail: the command label,
the failure mode, and what would unblock it. Never raw logs, never absolute local paths.
