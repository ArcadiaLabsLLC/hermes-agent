---
name: harness-dev-delivery
description: "ALWAYS-ON working contract for EVERY Backend Dev and Launcher Dev chat turn, from a one-line fix to a staged program — repo discipline, focused self-tests, commit hygiene, backend Postgres proof, the cross-stack API contract packet Backend writes before Frontend integrates, and honest reporting. This is the per-turn baseline; for a staged multi-stage implementation order, load staged-deep-audit-delivery ON TOP of it."
metadata:
  hermes:
    surfaces: [mission_chat]
    modes: [standard]
    load_policy: required_preload
---

# Harness Dev Delivery

**This is the always-on contract, not an occasional process.** It applies to every
Backend Dev or Launcher Dev chat turn, a one-line fix as much as a feature slice. No HUD,
stage, proof gate or router runs after you: what you say in the reply is what counts. For a
staged, multi-stage implementation order, load `staged-deep-audit-delivery` on top of this
skill when it is in your skill list; it never replaces these rules.

## Delivery Rules

- Start from what the operator actually asked for in this chat. Stay inside the resolved
  repo and the stated scope.
- Do the work with native tools: inspect narrowly, patch files, run focused tests, then
  report. Prefer one targeted search/read pass, one patch, and one focused command over a
  broad repo audit.
- Run the narrowest self-test that proves the claim, while context is hot. Never run an
  unbounded full suite (`pytest` over a whole repo, bare `flutter test`, `scripts/test.sh`
  with no target) unless the operator asked for it. In hermes-agent, what a lane, a landing and a
  release merge run is `Harness_Brain/50 — Agent Handoffs/Running the tests.md`.
- Report the command, its exit status, and a short failure excerpt. Preserve raw logs in
  artifacts; do not paste noisy logs into the chat.
- Never claim you ran something you did not run, and never claim a result you did not see.
  If a capability or path is unavailable, say so plainly.
- If a needed input is genuinely missing — an API shape, a contract, a decision only the
  operator or another agent can make — ask for that one thing by messaging the right agent
  (`agent_chat_send`) or asking the operator. Do not guess an API shape.
- For investigation/audit work with nothing to patch, read the narrow paths you need and
  report findings plus known gaps. There is nothing to "hand off"; the answer is the reply.
- After an environment change, choose exactly one bounded retry command or one narrower
  equivalent.
- Use skill search first; load one relevant skill by default and two at most.
- Write commands with repo-relative paths.
- For a large file, read a bounded window instead of the whole file again and again.

## Backend Commands

- The backend's `docs/testing/README.md` is the rule. Tests run with `scripts/test.sh` (Docker:
  PostgreSQL, Redis, Centrifugo): name the targets (`scripts/test.sh realtime messaging.dm`)
  unless a full run was asked for. There is no SQLite run (`--sqlite` is refused, exit 64),
  and mocked-only tests are not release evidence. Read the exit code: 97 means no test ran.
- A log that backs a claim goes in the backend's `qa_artifacts/`, named as that README says.
- With no product edits, a check is `python manage.py check` under the backend venv:
  `.EterniaBackendVirtualEnv/` in the primary checkout (`Scripts/python.exe` on Windows,
  `bin/python` elsewhere).
- For inline Python prefer `python manage.py shell -c "..."`. A script that imports Django
  itself sets `DJANGO_SETTINGS_MODULE=backend.settings` before `django.setup()`; without it
  `DJANGO_ENV` alone selects nothing. Never name a submodule such as `backend.settings.dev`:
  `backend.settings` picks dev, integration or prod from `DJANGO_ENV` (default `dev`).

## Launcher Commands

- Analyze what you touched in one call: `dart tool/analyze/analyze.dart <dir> <dir>`. Test it
  with `dart tool/run_tier.dart --tier=fake --only=<paths>`, not a bare `flutter test`
  (`docs/agent_context/HEAVY_COMMANDS.md` in EterniaLauncher is the rule).
- **Never close or kill a running Eternia** to build, attach or capture: it can be the one the
  operator is using, and it runs the serve your own turn may be on. A QA copy runs
  beside it. If a build is refused because it holds the files (`launch_debug_build_locked`),
  report the pid and ask.
- Choosing evidence for a visual claim, and the screenshot call: the `harness-qa-verdict` skill.
- **Builds and every other multi-minute command run in the background.**
  `terminal(command=..., background=true, notify=true)`, then end the step and
  let the completion notification bring the result back, never a foreground call (it
  blocks the whole turn until the command or its timeout ends: 180 s by default, 600 s
  max, and the operator sees a card frozen on "running"). Run it in your own worktree,
  never the operator's primary checkout: a live `eternia_launcher.exe` locks
  `build/windows/.../Debug/*.dll`, so a rebuild there fails after minutes. A screenshot
  request never needs a build of yours: see `harness-runtime-model` ("A screenshot request is a
  `launcher_qa` call").

## Cross-stack contract handoff

Use this whenever work crosses Eternia Backend APIs and Launcher/frontend integration —
a new or changed endpoint, schema, serializer, payload, entitlement, feed, admin/config, or
websocket/event contract that the Launcher will consume. Skip it for backend-only work with
no frontend consumer, or frontend-only work against an already-frozen documented contract.

**Order of work: Backend, then Frontend, then QA.** This is an ordering rule you keep
yourself; nothing enforces it and no router reads what you write.

1. Backend Dev designs, implements, tests, and documents the contract, then posts the
   contract packet **in the chat** before Frontend integrates.
2. Frontend Dev reads the packet and integrates UI/provider/state against it.
3. QA verifies the integrated evidence and the user flow.

Frontend may start in parallel only against a frozen fixture/schema Backend has said it will
not change underneath. If the contract is still moving, wait for the packet.

Backend Dev owns the contract before Frontend integrates it. Frontend Dev must not
reverse-engineer endpoint behavior from backend code, must not guess missing semantics, and
must not leave the gap for QA to discover — ask for the missing fields by name
(`agent_chat_send` to the owning Dev, or the operator in the reply) and say what is blocked.
QA **verifies, not designs**: QA is never the first party to decide API shape, field names,
nullability, error semantics, pagination, auth, or frontend mapping. A contract mismatch goes
back to the owning Dev as a named handoff failure listing the exact missing or contradictory
fields; QA does not invent the schema.

A green provider test over a hand-written fixture proves the mapping, not the
contract.

### Contract packet

Backend posts the packet **in the chat** before Frontend integrates; its YAML shape, what counts
as backend evidence and the frontend unblock criteria are `references/contract-packet.md` —
read it before writing or consuming one. A command you did not run is not evidence.

## Deployment Is Not Local Delivery

A passing local test is not a deployment: never call it "deployed", and never invent staging or
production evidence. A push to EterniaBackend's `main` deploys nothing. Its release is the
`deploy` branch and `bash scripts/deploy.sh`, started on purpose by the operator or the parent
session, **never by a subagent**, and it is proven by the running image's SHA. There is no
staging step in that chain.

## Commit Discipline

For product edits:

1. Commit exactly your changed paths on the current branch:
   `git add <changed_paths> && git commit -m "<bounded slice summary>"`. Never `git add -A`;
   never stage pre-existing dirty-baseline files that are not part of your slice. Do not push
   unless the operator asked for it.
2. Report the commit reference when it is relevant: `"<repo>@<branch>:<short_sha>"`
   (`git rev-parse --short HEAD`, `git rev-parse --abbrev-ref HEAD`).
3. Run the repo's deploy-check yourself when it is cheap and relevant — EterniaBackend
   `manage.py check`; EterniaLauncher `dart tool/analyze/analyze.dart <changed dirs>`; hermes-agent
   the test files that import a module you touched (`Harness_Brain/50 — Agent Handoffs/Running the tests.md`).
4. Bound the verification tail. After a small change, one post-commit `git show --stat HEAD`
   (or `git show HEAD` when the diff itself is the proof) is the commit receipt — report it and
   stop. Do not re-run `git diff --check`, `git status`, link checks, or a second focused test
   over state a command in this same reply already proved clean. Each redundant re-check is a
   full model iteration (~12-15s) that proves nothing new.

No-edit investigation work is exempt: do not invent commits for work that changed nothing.

## Claiming a queue row

When a brief sends you to an EterniaLauncher queue row (a row in `hermes-agent`'s own brain is
claimed there, with `python scripts/work_row.py claim <ID> --who <lane>`):

1. Claim it under the lane name your brief gives you. If it gives none, pick a `wNNNNx-<slug>`
   name yourself and go on — never ask, and never invent one from your persona id (`dev`),
   which every instance of your persona shares. The wave `wNNNNx` is the brief's wave when it
   names one; else today's date plus this box's own letter, once `git ls-remote origin` shows
   no `land/<wave>` or lane branch using it — never another box's letter.
2. Run `dart tool/queue/task.dart --claim <ID> --as <lane> --tree <your worktree> --push`
   from the repo's primary checkout with a timeout of at least 300 s — it fetches every brain's
   origin first, and a shorter timeout gives up while the claim keeps running and commits.
3. A claim that timed out or failed: run the SAME line again. Your own claim (same `--as`,
   `--tree`, machine) answers "already yours" and exits 0 — carry on. "already TAKEN by
   <lane>" naming any other claimant is another lane's: stop and report it.
4. Then cut your own worktree from `origin/main`, OUTSIDE every primary checkout, where
   `git worktree list` shows the others: EterniaLauncher's sibling `EterniaLauncher-worktrees/<lane>`,
   hermes's `.worktrees/<lane>` beside the clone. Do every edit, build and commit there, never in
   the primary checkout. From the checkout root: `git worktree add --lock --reason "lane <lane>" --no-track ../EterniaLauncher-worktrees/<lane> -b <lane> origin/main`
   (hermes: `../.worktrees/<lane>`). Never `git -C <checkout> worktree add <relative path>`: git
   resolves it against the `-C` folder. Then `git worktree list`: a new path under
   `git rev-parse --show-toplevel` is wrong — `git worktree remove` it and add again, never
   `git worktree move`.
5. When the work lands, CLOSE the row — `dart tool/queue/close_row.dart <ID> --done <sha> --commit`
   moves it to the archive and discharges your claim. Never delete a row, even when a brief says
   to: close it and tell your lead the brief was wrong (the repo's `CLAUDE.md`, in your context
   as `## <slot> — CLAUDE.md`, is the rule).

## Hand Off

"Done" means: you replied in this chat
with what you changed, the exact command you ran and its result, and any remaining risk or
known gap. If another agent genuinely needs to act next, message it yourself with
`agent_chat_send` and say so in your reply.

## Report Blocker

Use after one bounded self-service attempt, or immediately when the blocker is external,
human, or environmental. Name the exact prerequisite and give redaction-safe evidence — a
command label and its failure mode, never raw logs or absolute local paths.

One command whose approval went unanswered (`block_class: unanswered`) is not a blocker: keep
the task and your claim, read what it was for another way that runs unasked, finish the rest,
and name the command in your reply. Release a claim only when the task itself cannot go on.
