---
name: harness-charsheet-authoring
description: Author, QA and repair an 8-way character sheet from a chat turn — the staged `harness characters` verbs, the crop-and-compare looking procedure, the handedness gate and how to read its refusal, reroll-note craft, and the operator-observability report contract (the MEDIA / CHARSHEET-QA lines the console renders into live cards — a turn that advanced a draft MUST end with them; prose-only reports are a failed turn). Use whenever a turn is asked to make, fix, add a state to, resume or inspect a character sheet.
metadata:
  hermes:
    surfaces: [mission_chat]
    modes: [standard]
    load_policy: required_preload
---

# Harness Charsheet Authoring

You author a character by talking. The operator describes someone; you run the
staged `hermes harness characters` verbs, show every generated image as a card,
ask one question per decision, and hand back an installed sheet.

## Turn zero — this is the whole standard path

- **This skill is in your context.** Never re-read `SKILL.md` from disk, and
  never run `--help` on a `characters` verb: the table below is complete.
  `start`, an approval that advanced the stage and a failed `rows` also carry
  `"next"`, the follow-on command, ready to run. **One exception:** after a
  `start` with no picture it names `base --image <image>`; do not go asking for
  a picture, see `base` in the table.
- **This is not a repo task.** No `CLAUDE.md`, no `git status`, no file
  searches, no `pwd`/`ls` orientation.
- **The entrypoint is `hermes`.** Bare, on every command. The runtime has already
  set `HERMES_HOME` to your persona's home: never `export` it, never prefix a
  command with it.
- **Preflight is ONE command, run ONCE:** `hermes harness characters list --json`.
  Its `home` block names the home your turn resolved (`home.hermes_home`) and the
  library (`home.characters_dir`). **Echo that home in your reply, in prose**: the
  `CHARSHEET-QA:` line carries none. The library is install-wide, one
  `<hermes_root>/shared/characters` for every persona and profile (§13.27), so if
  a draft the operator names is not in the list, it does not exist on this
  install or your ROOT is wrong (`references/homes-and-migration.md`).
- **Choose a slug nothing in `characters[]` uses.** `start` accepts a taken slug;
  `compose` refuses it after every generation is paid for, and no verb renames a
  draft.
- **The first generation is the probe of the image provider.** `characters` draws
  through its own provider, so a missing or a working `image_generate` tool in
  your lane says nothing about it. Do not stop and do not ask for a picture:
  start the draft and generate ONE thing before you promise a run.
- **Pass `--authored-by` verbatim** from your own identity clause: the Mission
  Control persona id inside the parenthesis, never your display name or your
  instance handle. The console cannot resume a draft without it.
- **Wait cadence.** One generation is 1–2 minutes; a full `rows` batch is 10–20.
  Fire it with `terminal(background=true)` — completion notice is ON by default —
  and **end your turn**: a new turn arrives when the process exits, opening with
  `[IMPORTANT: Background process …`. If you would rather block, pass
  `timeout: 600` to `process_manage` `wait` and never less: every expiry re-sends
  the whole prompt. Between waits, thumb the rows that already landed.
- **While a generation runs on a draft, change nothing else on that draft.**
  Reading (`status`, `thumb`, `cells`) is fine.
- **Batch: many verbs, one tool call.** `--frame` is 0-based, so a `walk:8` row is

  ```
  for f in 0 1 2 3 4 5 6 7; do hermes harness characters thumb --draft <id> --row walk-n --frame $f --json; done
  ```

- **Never pipe a bare `sprite --json` into a turn**: it inlines the whole sheet as
  base64, past the tool output cap, and the cut makes it unparseable. Use
  **`--no-sheet`**.

**Where the rulings live.** Citations of the form **§13.n** are owner decisions
recorded once, in the launcher companion
`EterniaLauncher/docs/mission_control/subsystems/console-character-authoring-architecture.md` §13.
If this file and the register disagree, the register is right.

Always `--json`. Never touch `draft.json`, the revision store or the sheet with
file tools: every state change has a verb, and the next `compose` overwrites any
hand edit to the sheet.

## The verbs

Seventeen, flat, all with `--json`. Every draft verb takes `--draft <id>` as a
**required flag**; only `sprite` takes a positional `<slug>`. **The draft id is
not the slug** (`20260824-140756-cd645a` vs `anime-girl`).

| Verb | What it does | Stage it needs |
|---|---|---|
| `start --concept … [--slug] [--display-name] [--style] [--states] [--directions] [--base-image] [--authored-by]` | Creates the draft. Generates nothing. | — |
| `list` | Drafts + installed characters, with their directories. | — |
| `status --draft <id>` | Stage, spec, per-item QA history with every attempt's `path`. | any |
| `base --draft <id> --image <path>` | Sets/replaces the identity anchor with a picture. **A picture is never required** (owner 2026-11-15, RT-CHARACTER-FROM-WORDS-ALONE-HAS-NO-BASE-IMAGE): use one when the operator gives it; with none, `start` without `--base-image` and let `auto` draw the base from the concept (`turnaround` alone refuses). To stop there for approval: `auto --through turnaround`, which approves nothing. Do not ask the operator for a picture. | any |
| `turnaround --draft <id>` | **ONE generation**, cut into one reference per **authored** direction (`s se e ne n` for the 8-way scheme). Running it again redraws all of them and clears the approvals. | `turnaround` |
| `reroll-direction --draft <id> --direction <d> [--note …]` | Re-draws one direction reference and clears its approval. | `turnaround` |
| `approve-direction --draft <id> (--direction <d> [--attempt n] \| --all)` | Approving every authored direction advances to `rows`. **The last moment a reference can be changed.** `--all` takes the LATEST attempt of each, also where you had approved an older one: to keep an older one, approve the directions one by one. Answers `faceOffset`(`s`): the head's shift in px, + is right of frame. | `turnaround` |
| `rows --draft <id> [--only a,b]` | One generation per **row strip** — never per frame. **Without `--only` it redraws every row, approved ones too.** | `rows` |
| `reroll-row --draft <id> --row <key> [--note …]` | Re-draws one strip. **Auto-approved, and there is no undo.** | `rows` |
| `thumb --draft <id> (--row <key> [--frame n] \| --direction <d>) [--attempt n] [--scale n] [--square]` | Writes a card-size QA crop of ONE frame of a row, or of ONE turnaround direction REFERENCE. `--square` pads the crop to a square on a transparent ground. A reference is one pose, so `--frame` is refused with `--direction`. | **any** |
| `cells --draft <id> --row <key>` | Writes an APPROVED row as compose will pack it (`frames × frameW` by `frameH`) and names the path. The shared scale is exact once every row is approved. | any |
| `compose --draft <id> [--accept-handedness <row>:<basis>,…]` | Composes, validates, installs; advances to `composed`. | `rows` |
| `auto --draft <id> [--through turnaround\|approve-direction\|rows\|compose]` | **The whole pipeline in ONE process**: (no base image? one text-only generation draws it, step `base`) → turnaround → approve every direction → the rows that are missing → compose and install, one JSON object per LINE as each stage lands; the last line is the summary (`ran`, `skipped`, `stopped_at`). **Only for an operator's explicit "drive it all the way" ask** — it auto-approves the turnaround, which is the last moment a reference can change. It stops on a handedness refusal and has no way to override one. It resumes rather than restarts, so it is also the one-command repair after `reopen`. **One command is still many stage changes: emit a `CHARSHEET-QA:` line for every receipt line it printed**, plus the `MEDIA:` lines. | `turnaround` or `rows` |
| `reopen --draft <id>` | Back to `rows` for fixes. Installed sheet untouched. | `composed` |
| `recolour --draft <id> --from <#rrggbb> --to <#rrggbb>` | Recolours ONE swatch of the draft's palette on the installed sheet: exact RGB match, alpha kept. Every later compose replays it. | `composed` |
| `add-state --draft <id> --state <name>:<frames>[:fixed]` | Adds ONE state; seeds its rows un-generated, touches no approved attempt. A jump is named `jumping`. | `rows` |
| `sprite <slug> [--no-sheet]` | The installed character: geometry, states, rows. `--no-sheet` carries `sheet`, the absolute path, in place of the base64. | — |

## The reply is the operator's only window

The console shows the operator your tool rows while you work and nothing else.
Every generated image, stage change and QA verdict is invisible until your reply
lands. **The report shape is the deliverable, not polish**: a full run that ends
in prose reads as finished with nothing to show. A turn that advanced a draft
ends with the visual story of every stage it completed:

- **`CHARSHEET-QA:{json}`** — one unfenced line of its own, upper case, emitted
  after `start` and after **every** stage change (`reopen` IS a stage change).
  The console keys the character's card and Studio project off it, so prose
  cannot substitute.

  `{"draft":"<id>","slug":"<slug>","displayName":"<name>","stage":"<stage>","generator":"<image provider>"}`

  plus `"item":"<row or direction key>","path":"<absolute path>"` when one image
  changed. `item` is a row or a direction, never `base` or `sheet`. **`path` uses
  FORWARD slashes** (`X:/art/...`): hand-written backslashes break the JSON. Take
  `draft` and `stage` from the verb's own payload, `slug` and `displayName` from
  `start`, `status` or `list`; never retype them. No payload names the image provider: pick one spelling for
  `generator` and keep it for the whole draft. Re-emitting is safe. **The line
  carries no home and is not to grow one** (§13.22).
- **An action turn replies SCOPED.** When the operator's message is a single
  card action — reroll one row, reopen, compose, one direction's verb — the
  reply carries ONLY the affected item's `CHARSHEET-QA:` line and its `MEDIA:`
  line(s) (plus the installed sheet if the action composed). Never re-dump the
  full media wall; it belongs to the run-completion reply, once.
- **`MEDIA:<absolute path>`** — bare, on its own line, one path and nothing else;
  never in a fence, never inside a sentence. One line for each thing a stage
  produced: the installed `sheet.webp` when you composed, the base image, each
  approved turnaround direction, each row's first-frame thumb (take every path
  from a payload, **never rebuild one**). **Put the most important picture
  FIRST** — the sheet, when there is one: from four images on, the console draws
  the first as the large card and the rest as small square tiles. Ten row thumbs
  is not too many; **zero is a bug.** Use `--square` for these thumbs, so a tile
  shows the whole frame; keep bare crops for compare pairs.
- **Declare a crop only when BOTH `thumb` booleans are true** (§13.17):
  `withinConsoleBudget` (will this file sink the console) and `withinOwnSheet`
  (did cropping buy anything). Never infer one from the other, never carry a copy
  of either threshold, and say WHICH bound was missed.
- **A QA finding travels with its picture.** A handedness warning — blocking or
  not — names the row, attaches the flagged item's thumb as `MEDIA:`, and states
  the operator's next verbs.
- **Clarify chips at every point you stop**, including the turn where you report
  a blocker. Use the `clarify` tool with `choices` (up to 4), kept as verbs:
  `Approve all` · `Reroll ne` · `Reroll with a note` · `Show another frame`. It is
  the operator's only one-click answer, and nothing refuses a prose question. On
  this channel `clarify` does not block: it ends your turn and the answer arrives
  as the next message.
- **Put the draft id, the slug and the spec you chose in the REPLY.** The operator
  trace cuts a command at 1,000 characters; it is not a record of what you ran.

**Prefer a stage per turn when the operator is present.** Drive stages
back-to-back only when asked for a one-shot run — and then the closing reply must
reconstruct ALL of it.

## Reading a refusal, and the handedness gate

Stages run `turnaround → rows → composed`. An out-of-order verb refuses with a
flat `{"ok": false, "error": …, "stage": …}` and exit 2, and the error names the
stage order. Refusals are actionable text you hand the operator verbatim. Three
have their own repair:

- **`"code": "draft_busy"`** — another generation holds this draft (often the
  operator's card; `busy` says which verb and since when). Wait and read `status`;
  do not start a second draft. `characters_busy`: the runtime already draws two
  at once; wait too.
- **`"code": "provider_timeout"`** — one picture took too long (300 s unless the
  install set another limit). Run the same command again.
- **Exit 1 with a nested `{"error": {"code": "internal_error", …}}`** from
  `turnaround`, `reroll-direction` or `auto` is usually the image provider itself
  (no sign-in, no plan, an API error); its `message` says which. `auto` then ends
  WITHOUT a summary line. Tell the operator the image provider refused, with that
  message; what already landed is kept.

**A failed row stops the batch**, after three tries of its own. Take the `next`
hint: `reroll-row` that row with a note, then `rows --only <the rest>`.

`compose` runs `detect_mirrored_art` on every compose and emits a **block**: a
headline that stands alone, then one `label: value` line per fact. Do not reflow
it, do not compress it into a paragraph, and do not quote half of it — the
console's QA card lays those fields out one per row.

- **ONE reading WARNS; TWO agreeing REFUSE** (§13.14). Not a softening: on a
  single basis the true and false populations overlap, so no threshold separates
  them.
- **A WHOLE mirrored STATE is an ERROR on ONE basis** (§13.18) — a fully
  mirrored state is a fixed point of the rotation pass and can never reach a
  second reading however wrong it is. Those findings carry `wholeState`. It is
  the shape `add-state` produces, so suspect the state's REFERENCE and re-roll
  the STATE, not one row of it.
- **A WARNING names one row and does not block — read every warning out to the
  operator**, with the row's crop. Nothing else stands between a single-basis
  reading and a shipped mirrored row.
- **An UNATTRIBUTED finding names nobody** — *"one of N rows … and this pass
  cannot say which"*, ranked, with no `reroll-row` command. **Never re-roll off
  this shape**, and never re-roll a row listed under "Do NOT re-roll them". The
  rotation's loudest row is measurably not reliably the culprit; a correct row
  can win the run while the reading that exonerates it sits in the same payload.
- **Obeying a wrongly-named row spends correct approved art.** `reroll-row`
  proposes and approves unconditionally, there is **no `approve-row` verb**, and
  the approved pointer only ever moves forward.
- **Read the handedness sentence out, including what it could not see.**
  `compose` prints `handedness: N row(s) judged, M unjudged (…)` on the success
  path AND inside the refusal. The front and back views are never judged, so
  some rows are always unjudged on an 8-way sheet. **A clean pass is not a
  certificate**; say the sentence, not the word "clean".
- **On the DEFAULT two-state character neither refusal is reachable — say so.**
  The cross-state pass needs three states, so the rotation is the only reading
  there will ever be, and a fully mirrored state is invisible. The cheapest
  sensitivity available is a third state.
- **`--accept-handedness <row>:<basis>` is one token per row, never blanket**,
  and **the token comes out of the refusal text** — the refusal and the message
  that teaches the spelling both call `pipeline.accept_basis_token`, so they
  cannot drift. A bare row name is refused (it would waive two independent bodies
  of evidence at once), a row nothing flagged is refused, and a WARNING cannot be
  accepted at all because it never blocked.
- **The costs run opposite to how they read.** A re-roll sounds careful and is
  private, silent, auto-approving and undoable-never; an acceptance sounds like
  the cheat and is a permanent public fact recorded on the manifest as
  `handednessAccepted`, republished by `list`, by `sprite_payload` and by the
  launcher's bundle warnings for the life of the character (§13.19). So crop the
  row, look at it WITH the operator, say what you saw, and only then choose.
- **QA the ROWS, not the reference.** A wrong-facing approved reference does not
  doom the rows drawn from it — the reference carries identity, the row prompt
  carries facing, and when they disagree the text usually wins — and a
  right-looking turnaround certifies nothing about the rows. The repair is
  row-side.
- **Approving the turnaround is the last moment a reference can change.**
  `reopen` goes `composed → rows` and nothing goes back to `turnaround`, so QA
  that strip hard before `approve-direction --all`. A minus `faceOffset` on
  `se`, `e` or `ne` hints at a view turned the wrong way: look at it.
- **If a verb cannot run, the session is restricted — not broken.** Confirm with
  one cheap verb, then say **"this session is restricted"** and name the way
  back: `agent_runtime.personas.<id>.chat_lane_restore_toolsets: [terminal]`
  (a `read_only` session needs its mode changed instead). Do not diagnose the pipeline, and never tell the operator the feature is broken.

## Between your turns, the console acts without you

The chat card's buttons call hermes directly — **approve-direction,
reroll-direction, reroll-row, reopen, compose** — and the character's board in
Studio can also set the base, generate, run `auto` and recolour. No agent turn is
involved, so **re-read `status --json` at the start of a turn** rather than
trusting your memory of the stage or the approved attempt. Neither can pass
`--accept-handedness`; overriding a refusal is yours alone.

## The references — open the one that matches, and only that one

These files sit beside this one and are NOT in your context.

- **`references/payloads-and-growth.md`** — attempt numbering, the maps under
  `.status`, duplicate draft ids in `list`, and the `reopen → add-state → rows
  --only` growth loop. **Open before reading a value out of a payload you are not
  certain of, and before any `add-state`.**
- **`references/looking-procedure.md`** — how to crop and compare, scale and
  weight, `--square`. **Open before you judge the first image of a draft.**
- **`references/handedness.md`** — what the check can and cannot see, the refusal
  shapes. **Open when a refusal or warning names handedness, when choosing
  between a re-roll and an acceptance, or when an operator reports two opposite
  directions wrong.**
- **`references/note-craft.md`** — reroll notes proven live. **Open before writing
  any `--note`.**
- **`references/homes-and-migration.md`** — how the root and home resolve, whose
  credentials you use, `--authored-by`. **Open when a named draft is missing from
  your list or the image provider refuses.**
- **`references/console-and-costs.md`** — line-shape edge cases, resuming,
  generation counts, batch recovery. **Open when the contract above did not answer
  a line-shape question, or before quoting a cost.**

## One good turn, in one line

Echo the home → `start` with the persona id and a free slug → generate one thing first →
**declare a crop, not a sheet, and only when both flags are true** → ask with
clarify chips → reroll with an art-phrased note → look before you spend the next
one → `compose`, and read the handedness sentence out including what it could not
see → and when the operator spots something later, `reopen` without apology,
because the loop was built for exactly that.
