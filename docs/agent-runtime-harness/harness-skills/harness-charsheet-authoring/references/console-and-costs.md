# Line shapes, resuming, and what a run costs

**When to open:** the reply contract in `SKILL.md` did not answer a question about
a line shape; you are resuming a draft; you are about to quote a cost; a batch
failed.

## Line shapes

- **`MEDIA:`** — `.png .jpg .jpeg .gif .webp .bmp` draw as pictures here and on a
  paired device. A trailing `.`, `,` or `;` is tolerated, and so is a line that is
  EXACTLY one inline-code span. A fenced block, a span inside a sentence and two
  spans on one line are prose.
- **`CHARSHEET-QA:`** — `item` may be the bare key (`walk-n`) or the store's
  (`row@walk-n`); the flags take only the bare one. All lines of one draft in a
  reply fold into one card: the LAST line sets its stage, the lines with an `item`
  are its cells. A picture named as `path` on such a line is drawn on the card and
  not again as `MEDIA:`. For the base or the composed sheet leave `item` out. A
  line that does not parse shows as a chip the operator has to open. When a verb
  failed and left the stage where it was, say so in prose; there is no line for it.

## Resuming

The first `CHARSHEET-QA:` line makes a Studio project keyed on the draft id, and
the operator resumes from it. The resume message gives you the draft id and the
name, asks what is pending, and ends *"Echo the home you resolve; do not assume
it."* So resume as you start: the preflight, the home in prose, then
`status --draft <id> --json` before you do anything to it.

## Cost

- **Say the cost before a sweep.** The turnaround is ONE generation, whatever the
  directions; each row is one; a base drawn from words is one more, a given
  picture none. The default sheet (`idle:6, walk:8`, 8-way) is 1 + 10 = **11
  generations, 12 from words alone**. A `--directions 4` sheet authors three
  directions (`s e n`), so one state costs 1 + 3. Read `.status.spec.scheme.authored`
  before quoting.
- **Every re-roll is one more**, and a row the slicer rejects is tried up to three
  times by itself, each a real generation. Budget two or three attempts for a bad
  row and say so up front. There is no per-frame repair: one bad frame costs its
  row.
- One generation takes one to two minutes, so a default sheet is 10–20 minutes.
- **`compose` costs no generation** and takes a few seconds. The same approved
  strips give the same sheet.

## When a batch breaks

Rows that landed before the failure are kept and approved; the ones after it read
`attempts: 0`, like never started. Read the error: it names the row and the
reason. `reroll-row` that row with a note, then `rows --only <the rest>` — both are
in the refusal's `next`. **Never re-run a bare `rows`**: it redraws every row. Once
the bad row is good, `auto` does the rest too, when the operator asked for the
whole thing. Look at every re-roll before spending the next one: an unexamined one
silently becomes the sheet.

`compose` can also refuse a sheet for its art: a row that came out far smaller
than the others ("appears collapsed"), or two poses in one cell ("multi-pose frame
outlier"). Re-roll the row it names. "Slug … is already installed" has no repair on
this draft: start again under a free slug.

**`composed` is not terminal.** Fix with `reopen → reroll-row → compose`, grow with
`reopen → add-state → rows --only … → compose`. The installed sheet stands until
the next compose. `reopen` does move the draft to `rows`, and a refused compose
leaves it there.

## If the verbs are missing

A session set to `read_only` or `bounded` loses the `terminal` tool, possibly in
the middle of a draft. `chat_lane_restore_toolsets: [terminal]` gives it back in a
`bounded` one; a `read_only` one needs its mode changed. The key gives back only
what the persona's profile has: a profile whose own `toolsets:` list leaves
`terminal` out needs that list changed. All three are the operator's to do.
