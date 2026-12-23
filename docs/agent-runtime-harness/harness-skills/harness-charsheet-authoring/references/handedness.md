# Handedness — which way a direction actually faces

**When to open:** a `compose` refusal or warning names handedness; an operator
reports two opposite directions wrong and the rest right; you are choosing between
a re-roll and `--accept-handedness`. What blocks, what warns and the token rule are
in `SKILL.md`; this is why, and what to look at.

## One bad row looks like a bug in the app

Only the AUTHORED directions are drawn; the app flips `se`, `e` and `ne` to get
`sw`, `w` and `nw`. **So one mirrored row breaks TWO directions and the six others
look perfect.** When an operator reports two opposite directions wrong, suspect
ONE authored row and its mirror before suspecting the app, and ask which of the
eight are wrong: an app fault rarely spares six.

**Approving a turnaround is not approving its rows.** The reference carries
IDENTITY, the row prompt carries FACING, and when they disagree the text usually
wins: one approved `e` reference faced west and every `e` row drawn from it came
back right. QA the ROWS, and repair on the row side (`note-craft.md`).

## What `compose` checks

One question — *would flipping this row make it fit better?* — asked twice:

- **the rotation**: a row against its neighbours in the same state. Only rows with
  a drawn neighbour on EACH side are judged: `se`, `e`, `ne` on an 8-way sheet, `e`
  alone on a 4-way one, where it tells almost nothing.
- **the states**: the same direction across the other states. It needs THREE, and
  it convicts only a strict MINORITY. With four states, two against two convicts
  nobody (*"split evenly"*), so an even number can say less than an odd one.

A row is flagged from a gain of 8%. **ONE reading WARNS; TWO agreeing REFUSE**
(§13.14), because no threshold separates right from wrong on one reading: on real
art the quietest true one was +6.8% and the loudest false one, correct art shifted
sideways, +18.8%.

**A WHOLE mirrored STATE is an ERROR on ONE basis** (§13.18): the state still fits
itself, so the rotation can never confirm it. It is every judged row of a state, at
least two. **This is the shape `add-state` produces** — one batch, one prompt.
Re-roll the STATE, with the facing in the note. If one judged row of the state
reads clean it stays a warning.

**On the default two-state character neither refusal can happen**: with a whole
state mirrored, the numbers are identical to the correct sheet. A third state is
the cheapest remedy.

## What it cannot see

- the front and back views;
- a character mirrored on EVERY row, or in every state: a sheet cannot tell from
  inside which way is east;
- the middle of a block of neighbouring mirrored rows;
- HOW FAR a view is turned;
- some single mirrored rows, which stay under 8% on both readings. Look at the
  `se` rows in particular: every measured miss was one.

**And a refusal is not proof either.** A correct row shifted sideways — a bag, a
cape or a sword on one side of that row moves the body by half its width — can
fool both readings at once. That is why you look first.

## Reading the text — three shapes

- **A REFUSAL** names a row and hands you the `reroll-row` command and the
  acceptance token.
- **A WARNING** names one row, says it does not block, and asks you to crop it and
  look. **Read every warning out to the operator.**
- **An UNATTRIBUTED finding names nobody**: *"one of N rows … and this pass cannot
  say which"*. **Never re-roll off this shape**, nor a row under "Do NOT re-roll
  them": a mirrored row makes its neighbours read high, and the loudest is often an
  innocent one — shifted art lifts the untouched row beside it higher than itself,
  and a correct row between two mirrored ones reads highest of the three.

## `--accept-handedness` — the door, and why it is the expensive one

It installs despite that row's finding, keeps every other refused row refusing,
and records `{row, gain, basis}` for the life of the character, shown by
`characters list`, `sprite` and the launcher's bundle warnings (§13.19). **One
token per row, never blanket**, also for a whole state:

```
compose --accept-handedness jumping-se:states,jumping-e:states,jumping-ne:states
```

**Take each token from the refusal text** (`<row>:rotation+states` or
`<row>:states`). A bare row name, another basis, a row nothing flagged and a
WARNING are each refused, so a token from an old command does not work.

**The costs run opposite to how they read.** A re-roll is private, silent, approves
itself and has no undo; an acceptance is a permanent public fact. So: crop the row,
look at it WITH the operator, say what you saw, and only then choose. Accept only
after looking; re-roll only when the name is one you believe.
