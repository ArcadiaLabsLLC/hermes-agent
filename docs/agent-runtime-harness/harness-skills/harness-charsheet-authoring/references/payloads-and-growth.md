# Payload shapes, and growing a character

**When to open:** before reading a value out of a payload you are not certain of;
when the operator asks for a NEW STATE; when asked how big a sheet is.

**Attempt numbers are 0-based** in every payload and in `--attempt` (`-1` =
latest). Human lines and file names are 1-based (`attempt-1.png` is attempt `0`).
**A QA card relabels, never renumbers**: say "attempt 3 of 3" and pass
`--attempt 2`. Mirrored directions are never drawn and never QA items.

**`status --json` answers under `.status`:**

- `.status.rows` and `.status.turnaround` are MAPS keyed by item (`walk-e`, `ne`).
  Each value has `attempts`, `approved` (index or `null`), `approvedPath`,
  `current` (the approved picture, else the latest) and `history`, a list of
  `{attempt, created, note, path, rejected}`: that is how you show attempt N
  beside N−1.
- `.status.pending` / `.status.missing` are `{rows: [], turnaround: []}`: not
  approved, and never drawn.
- `.status.spec` has `states`, `scheme.authored`, and `sheetWidth` /
  `sheetHeight`, which `sprite` and `character.json` do not have.
- `.status.palette` lists the sheet's colours once the draft has composed: the
  values `recolour --from` takes.

`approvedPath` is the picture as the provider drew it. For the row as the sheet
will hold it, use `cells`.

**A draft id can appear twice in `list --json`.** A folder copied beside a draft
as a backup lists too, with the original's `id`; its `shadows` names that id.
**Skip every row where `shadows` is not `null`.**

## Adding a state

`reopen → add-state → rows --only <the new keys> → QA → compose`. `add-state`
works only at `rows`, takes exactly ONE state, refuses a name already there, and
touches no approved attempt. Frames are **2..8**. **Take the new row keys from its
answer** (`rows`): `--only` has no wildcard. It is five rows on an 8-way sheet,
three on a 4-way one, and ONE for a `:fixed` state. `compose` refuses until each
has an approved strip.

- **The new state can shrink everyone.** Compose scales the whole sheet by ONE
  factor over every row, so a tall pose (a jump) pulls it down for rows drawn long
  ago. Measured once: every old cell came back at 0.82× and the character stood
  18% shorter, with no error. Say it before you spend the generations, and look at
  the old rows again after.
- **The sheet grows downward.** Old rows keep their index; its height, its size and
  `spritesheetRevision` change.
- **A state is added, never removed** (§13.8). Say that plainly rather than
  promising a verb that does not exist.
- **Name a jump that turns with the character `jumping`, never `jump`.** The app
  plays `idle`, `walk` and `jumping` per direction; `jump` works only as a
  `:fixed` state. A row the app never asks for is installed and silent: say so
  when the operator names any other state.

## What a row is drawn from

A directional row is drawn from the APPROVED reference of its direction, not the
newest; a `:fixed` row from the BASE image, in the front view. So "re-roll `ne`,
look at both, keep the original" holds for every row drawn later:
`approve-direction --direction ne --attempt 0`, and then approve the others one by
one, because `--all` and `auto` take the latest of each.
