"""The spoken projection of one visible reply, independent of the device's speech engine."""

from __future__ import annotations

import re
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Callable

from speech.synthesis.text_normalize import prepare_spoken_text, strip_nonspoken_blocks

__layer__ = "stores"

_LIMIT = 4000  # The runtime speech synthesis input limit in Unicode code points.
_END = re.compile(r"""[.!?][”’"')\]*_]*$""")
_ORDINAL = re.compile(r"[0-9]+\.")
_ABBREVIATIONS = frozenset({"dr.", "mr.", "mrs.", "ms.", "e.g.", "i.e."})
# The speech surface treats reasoning tags as opaque even inside a line. Importing
# agent.think_scrubber would initialize agent (and its native jiter preloader) on a phone.
_MARKUP = re.compile(r"```|<(/?)(think|thinking|thought|reasoning|reasoning_scratchpad|"
                     r"思考|反思|推理|推敲|mm:think)(?:[\s>]|$)", re.I)
_WORDS = re.compile(r"\S+|\s+")


def _utterances(raw: str) -> list[str]:
    text = prepare_spoken_text(raw, max_chars=None)
    pieces = []
    while len(text) > _LIMIT:
        cut = text.rfind(" ", 0, _LIMIT + 1)
        if cut <= 0:
            cut = _LIMIT
        pieces.append(text[:cut])
        text = text[cut:].lstrip()
    if text:
        pieces.append(text)
    return pieces


class _Sentences:
    def __init__(self, display_text: Callable[[str], str]):
        self.display_text = display_text
        self.word: list[str] = []
        self.words: list[str] = []
        self.line_start = True
        self.table = False
        self.line_kind = ""
        self.warning: list[str] = []
        self.footer = False
        self.hidden = ""
        self.tag_close: str | None = None
        self.tag_quote = ""

    def _drain(self) -> list[str]:
        pieces = _utterances(self.display_text(" ".join(self.words))) if self.words else []
        self.words.clear()
        return pieces

    def _prose(self, word: str) -> list[str]:
        if not word:
            return []
        ordinal = not self.words and _ORDINAL.fullmatch(word) is not None
        self.words.append(word)
        if ordinal or word.strip("\"'“”‘’()*_").casefold() in _ABBREVIATIONS:
            return []
        return self._drain() if _END.search(word) else []

    def _skip_tag(self, word: str, start: int) -> int | None:
        """Skip an attributed tag's tail, including quoted delimiter text."""
        for i in range(start, len(word)):
            char = word[i]
            if self.tag_quote:
                if char == self.tag_quote:
                    self.tag_quote = ""
            elif char in "\"'":
                self.tag_quote = char
            elif char == ">":
                if self.tag_close == self.hidden:
                    self.hidden = ""
                self.tag_close = None
                return i + 1
        return None

    def _word(self, word: str) -> list[str]:
        result = []
        if self.tag_close is not None:
            end = self._skip_tag(word, 0)
            if end is None or end == len(word):
                return result
            word = word[end:]
        if self.line_start:
            self.line_start = False
            if not self.hidden and word.startswith("|"):
                self.line_kind = "table"
                if not self.table:
                    result.extend(self._drain())
                    result.append("Table omitted.")
                self.table = True
            else:
                self.table = False
                if not self.hidden and word.startswith("⚠"):
                    self.line_kind = "warning"
                elif self.footer and word.startswith("•"):
                    self.line_kind = "footer"
                else:
                    self.footer = False
        if self.line_kind == "warning":
            self.warning.append(word)
        if self.line_kind:
            return result
        start = 0
        while marker := _MARKUP.search(word, start):
            if not self.hidden:
                result.extend(self._prose(word[start:marker.start()]))
            start = marker.end()
            if marker[0] == "```":
                if self.hidden == "fence":
                    self.hidden = ""
                elif not self.hidden:
                    result.extend(self._drain())
                    result.append("Code omitted.")
                    self.hidden = "fence"
            elif self.hidden != "fence":
                name = marker[2].lower()
                if not self.hidden and not marker[1]:
                    self.hidden = name
                close = name if marker[1] else ""
                if marker[0].endswith(">"):
                    if close == self.hidden:
                        self.hidden = ""
                else:
                    self.tag_close = close
                    end = self._skip_tag(word, start)
                    if end is None:
                        return result
                    start = end
        if not self.hidden:
            result.extend(self._prose(word[start:]))
        return result

    def _end_line(self) -> list[str]:
        if self.line_start:
            self.table = False
        extra = []
        if self.warning:
            line = " ".join(self.warning)
            self.footer = not strip_nonspoken_blocks(line).strip()
            if not self.footer:
                self.line_kind = ""
                for word in self.warning:
                    extra.extend(self._word(word))
            self.warning.clear()
        self.line_start = True
        self.line_kind = ""
        return extra + self._drain()

    def feed(self, delta: str) -> list[str]:
        result = []
        for token in _WORDS.finditer(delta):
            value = token[0]
            if not value.isspace():
                self.word.append(value)
                continue
            if self.word:
                result.extend(self._word("".join(self.word)))
                self.word.clear()
            for _ in range(value.count("\n")):
                result.extend(self._end_line())
        return result

    def finish(self) -> list[str]:
        return self.feed("\n")


class SpokenReply:
    """Live utterances, reconciled with the successful turn's visible final text.

    Match sentences already handed out in order when the final inserts or drops
    text. After the last match, a rewritten sentence takes the already-spoken
    ordinal's place. A tool turn can settle with just its final answer segment.
    """

    def __init__(self, display_text: Callable[[str], str] = str):
        self._display_text = display_text
        self._script = _Sentences(display_text)
        self._emitted: list[str] = []
        self._first_segment = ""
        self._before_segment = 0
        self._segment: list[str] = []

    def feed(self, delta: str) -> list[str]:
        self._segment.append(delta)
        pieces = self._script.feed(delta)
        self._emitted.extend(pieces)
        return pieces

    def next_segment(self) -> list[str]:
        pieces = self._script.feed("\n\n")
        self._emitted.extend(pieces)
        if not self._first_segment:
            self._first_segment = "".join(self._segment)
        self._before_segment = len(self._emitted)
        self._segment.clear()
        return pieces

    def finish(self, visible_reply: str) -> list[str]:
        if not visible_reply:
            return []
        segment = "".join(self._segment)
        if visible_reply.startswith(segment) and segment:
            return self._script.feed(visible_reply[len(segment):]) + self._script.finish()
        final = _Sentences(self._display_text)
        sentences = final.feed(visible_reply) + final.finish()
        heard = self._emitted
        if self._first_segment and not visible_reply.startswith(self._first_segment):
            # A canonical answer after tool progress can omit the plan segment.
            heard = heard[self._before_segment:]
        positions = defaultdict(list)
        for i, sentence in enumerate(sentences):
            positions[sentence].append(i)
        after_match = unmatched = 0
        for sentence in heard:
            indices = positions[sentence]
            match = bisect_left(indices, after_match)
            if match < len(indices):
                after_match = indices[match] + 1
                unmatched = 0
            else:
                unmatched += 1
        return sentences[after_match + unmatched:]
