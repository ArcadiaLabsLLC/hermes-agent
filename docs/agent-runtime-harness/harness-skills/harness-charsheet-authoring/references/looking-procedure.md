# Looking is a procedure

**When to open:** before you judge any generated image, the first time in a draft
and whenever you are about to say a row is fine.

A character once shipped with a one-pixel seam through the hair of two rows and
one diagonal facing the wrong way; nobody saw either until it stood in a 3D
scene. A glance is a reliable false negative. So:

- **Never judge from a full sheet or a full row strip.** The unit that survives to
  card size is one **frame cell**, and `thumb` cuts it: at the pose's own gutters
  (the same cut `compose` makes), full strip height, the magenta field keyed out,
  enlarged without smoothing. A bare crop sits on flat dark; a `--square` one is
  padded to a square and keeps a transparent ground.
- Files are `<draft>/thumbs/<row>-attempt-<n+1>-frame-<f+1>-x<scale>.png`, or
  `turnaround-<direction>-attempt-<n+1>-x<scale>.png`; `--square` adds `-sq`.
  Read `path` from the payload. `source` is the attempt file the crop came from.
- **`--frame 0` is a default, not an answer.** Walk `--frame` over `0 … frames-1`.
- **The most reliable read is attempt N beside attempt N−1**: same row, frame and
  scale, both declared in one turn and labelled. Two agents each missed a seam at
  5–6× on one frame and saw it at once side by side. **Compare, don't zoom.**
- **Compare aligns panes, not pixels**: each picture is fitted into its own pane,
  so only pictures of the same size line up. Use bare crops, never a crop beside a
  full sheet.
- **For a seam look for a hard EDGE**, not a dark band: above it the hair darkens
  gradually, below it the colour jumps.
- **Look at the five views together too.** Nothing measures whether the turn is
  even: the head should move out towards the profile and back again.
- **Do not build a pass/fail scanner** *for defects in the art* — seams, stray
  pixels, anatomy. Tried twice, it flagged clean rows and ranked real art (a sock
  band, a hem) above the seam. The operator's eye is the gate. The one structural
  measurement, handedness, is already built; do not write a second one.
- **Default hypothesis: the model drew it.** Re-roll before you suspect the
  slicing, keying or palette.
- **Read a clean measurement as "nothing measurable objects", never as "she looks
  right".**

## Scale and weight

A crop's pixels are about `strip pixels × scale² / frames`, so at the default
`--scale 2` it is lighter than its strip only with more than 4 frames. On a short
row use `--scale 1`.

- At `--scale 2` or below a crop over the console's ceiling is **refused, never
  shrunk**. A `--square` crop reaches it when the strip is taller than about 890
  px, and so does a re-rolled direction reference (a square picture): take
  `--scale 1`.
- `--scale 3` and more is written for the fullscreen viewer, up to 16 million
  pixels, and says `withinConsoleBudget: false` when it is over the ceiling.

Every payload carries two booleans; neither may be inferred from the other
(§13.17):

- **`withinConsoleBudget`** — under a FIXED ceiling, the pixels of the default
  sheet (1536×2080). *Will this file sink the console?*
- **`withinOwnSheet`** — no larger than the sheet THIS draft composes. *Did
  cropping buy anything?* It refuses nothing.

They disagree both ways: a small 4-way draft's default crop can be many times its
own sheet and still pass the ceiling, and a sheet grown by `add-state` can be over
the ceiling itself. **Declare a crop with `MEDIA:` only when BOTH are true.** Say
which it missed: over the ceiling is an unsafe decode, over your own sheet is a
safe picture that gained nothing. Nothing weighs a raw strip or a raw reference,
so declare its `thumb`, not the file.

## What the operator sees

A reply with up to three `MEDIA:` images draws each as a square card with the
whole picture fitted in. From four on, the first is the card and the rest are
small tiles cut to a centred square: that is what `--square` is for. A click opens
the viewer: arrow keys page, zoom to 8×, `C` compares. **The card is never the
verdict surface**: tell the operator where in the frame the defect sits and to
open it.
