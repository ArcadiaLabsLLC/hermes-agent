# Note craft — a note is a drawing instruction

**When to open:** before you write any `--note` on a `reroll-row` or
`reroll-direction`. Start from the three notes below, proven live, rather than
from a description of what is wrong.

**The note goes last in the prompt, as "OPERATOR NOTE (must be honored)", and is
stored with the attempt**: it is the QA record and the reason an attempt can be
repeated. Phrase it as a positive instruction about the art plus an explicit
prohibition, scoped to every frame. Never as a complaint: "fix the line in row
walk-n" gives the model nothing to draw. Always show the note back to the
operator with the result.

**Write facing in FRAME terms, three ways at once**: which way the body points in
frame, which shoulder is nearer, which side a sliver of face may appear on — plus
an explicit refusal of the mirror. "The viewer's right" is ambiguous on a back
view; "turn her the other way" and "face north-east" leave a coin flip.

- Recovering a row the slicer rejected ("contains multiple separated subjects"):
  *"Keep the character as ONE connected subject in every frame — no detached hair
  pieces, props, shadows or duplicate figures; each frame cell contains exactly
  one full character."*
- Removing a seam: *"Hair must be drawn as continuous unbroken strands from head
  to hair-tips in EVERY frame — absolutely no horizontal dark line or seam
  crossing the hair or body at any height."*
- **Fixing a facing when the reference pulls the other way.** Spelling the target
  alone landed one row of three; "ignore the reference" failed. What landed the
  rest on the first try told the model what to DO with it: *"MIRROR THE
  REFERENCE'S TURN. The attached reference is turned the WRONG way for this row —
  copy its design, colours, hair and proportions, then draw it turned the OTHER
  way,"* plus one anchor on a named body part: *"her right ear is the only ear
  visible and it sits on the RIGHT-HAND SIDE of her head as you look at the
  picture."* Never anchor on the direction token.
