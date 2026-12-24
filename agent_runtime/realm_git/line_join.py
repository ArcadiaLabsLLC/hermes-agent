"""Three versions of one text joined line by line as git joins them, the favoured side whole where both changed one place.

Plain Python with no git behind it, so a computer whose git is the program reads it too (``merge_theirs`` is the phone's
merge over it)."""

from __future__ import annotations

from difflib import SequenceMatcher
from enum import Enum

__layer__ = "policy"
__all__ = ["Favour", "merge_lines"]


class Favour(Enum):
    THEIRS = "theirs"
    OURS = "ours"


def _shared_lines(base: list[bytes], other: list[bytes]) -> dict[int, int]:
    """Base line index -> the other side's line index, for the lines the two share (monotonic)."""

    found: dict[int, int] = {}
    for block in SequenceMatcher(None, base, other, autojunk=False).get_matching_blocks():
        for offset in range(block.size):
            found[block.a + offset] = block.b + offset
    return found


def merge_lines(base: list[bytes], ours: list[bytes], theirs: list[bytes], favour: Favour) -> list[bytes]:
    """diff3 of three line lists; an overlapping hunk resolves to the ``favour`` side whole."""

    to_ours, to_theirs = _shared_lines(base, ours), _shared_lines(base, theirs)
    stable = [n for n in range(len(base)) if n in to_ours and n in to_theirs]
    out: list[bytes] = []
    i = j = k = 0
    for n in [*stable, len(base)]:
        o_end = to_ours[n] if n < len(base) else len(ours)
        t_end = to_theirs[n] if n < len(base) else len(theirs)
        if o_end < j or t_end < k:
            continue  # a stable line the walk already passed
        a, o, t = base[i:n], ours[j:o_end], theirs[k:t_end]
        if o == a:
            out.extend(t)
        elif t == a or o == t:
            out.extend(o)
        else:
            out.extend(t if favour is Favour.THEIRS else o)
        if n < len(base):
            out.append(base[n])
        i, j, k = n + 1, o_end + 1, t_end + 1
    return out
