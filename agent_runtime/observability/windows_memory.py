"""What Windows says of this process's memory: whose each page that is in memory is, and what its heaps have in use.

One question for the list of pages, one for each piece of the map and one for each heap; the reckoning is plain
(:func:`parts_of`). For one look, never for a clock.
"""

from __future__ import annotations

import bisect
import ctypes
import os
import tempfile
from array import array
from collections.abc import Iterable
from pathlib import Path
from typing import Any, NamedTuple

__layer__ = "models"
__all__ = ["Piece", "Shares", "heaps", "parts_of", "shares", "what_python_writes"]

_PAGE = 4096
_IN_USE, _PRIVATE, _GUARD = 0x1000, 0x20000, 0x100
_OUTSIDE, _TOO_SHORT = 2**47, 24


class Piece(NamedTuple):
    """One piece of the map: *whole* is where what was asked for with it begins."""

    begins: int
    size: int
    whole: int
    is_private: bool
    guards: bool


class Shares(NamedTuple):
    """In bytes, adding up to all that is in memory."""

    own: int
    threads: int
    files_here: int
    files_shared: int


def parts_of(pieces: Iterable[Piece], pages: Iterable[int]) -> Shares:
    """*pages* as Windows lists them: the page's number above twelve bits, of which the ninth says that it can be shared and
    the three before it with how many it is."""

    pieces = list(pieces)
    # Nothing else of a program has a page that guards its end: a thread's stack grows by touching it.
    stacks = {piece.whole for piece in pieces if piece.is_private and piece.guards}
    every, shared = array("Q"), array("Q")
    for page in pages:
        every.append(page >> 12)
        # MUTATION: count each that can be shared and a library that only this program has open is another's too.
        if page & 256 and (page >> 5) & 7 > 1:
            shared.append(page >> 12)
    every, shared = array("Q", sorted(every)), array("Q", sorted(shared))

    def within(numbers: array[int], piece: Piece) -> int:
        first = piece.begins // _PAGE
        return bisect.bisect_left(numbers, first + piece.size // _PAGE) - bisect.bisect_left(numbers, first)

    own = threads = files_shared = 0
    for piece in pieces:
        if piece.is_private:
            here = within(every, piece)
            own += here
            threads += here if piece.whole in stacks else 0
        else:
            files_shared += within(shared, piece)
    files = len(every) - own
    return Shares(own * _PAGE, threads * _PAGE, (files - files_shared) * _PAGE, files_shared * _PAGE)


def _system() -> Any:
    return ctypes.WinDLL("kernel32", use_last_error=True)


class _Region(ctypes.Structure):
    _fields_ = [("begins", ctypes.c_void_p), ("whole", ctypes.c_void_p), ("asked_as", ctypes.c_uint32), ("part", ctypes.c_uint16),
                ("size", ctypes.c_size_t), ("state", ctypes.c_uint32), ("protect", ctypes.c_uint32), ("kind", ctypes.c_uint32)]


def _pieces() -> list[Piece]:
    ask = _system().VirtualQuery
    ask.argtypes, ask.restype = [ctypes.c_void_p, ctypes.POINTER(_Region), ctypes.c_size_t], ctypes.c_size_t
    at, region, found = 0, _Region(), []
    while at < _OUTSIDE and ask(at, ctypes.byref(region), ctypes.sizeof(region)):
        if region.state == _IN_USE:
            found.append(Piece(at, region.size, region.whole or 0, region.kind == _PRIVATE, bool(region.protect & _GUARD)))
        at += region.size
    return found


def _pages() -> array[int]:
    ask = _system().K32QueryWorkingSet
    ask.argtypes, ask.restype = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32], ctypes.c_int
    room = 200_000
    for _ in range(5):  # more can come between two questions
        said = (ctypes.c_uint64 * (room + 1))()
        if ask(-1, said, ctypes.sizeof(said)):
            pages = array("Q")
            pages.frombytes(memoryview(said).cast("B")[8:8 * (said[0] + 1)])
            return pages
        if ctypes.get_last_error() != _TOO_SHORT:
            break
        room = max(room, int(said[0])) * 5 // 4
    raise OSError("Windows does not list the pages")


def shares() -> Shares:
    pages = _pages()
    return parts_of(_pieces(), pages)


class _Summary(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_uint32), *((name, ctypes.c_size_t) for name in ("in_use", "there", "reserved", "most"))]


def heaps() -> tuple[int, int]:
    """In use and free of all heaps: what Python keeps for larger objects, and what libraries ask for themselves."""

    system = _system()
    system.GetProcessHeaps.argtypes, system.GetProcessHeaps.restype = [ctypes.c_uint32, ctypes.c_void_p], ctypes.c_uint32
    ask = system.HeapSummary
    ask.argtypes, ask.restype = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_Summary)], ctypes.c_int
    handles = (ctypes.c_void_p * 1024)()
    in_use = free = 0
    for handle in handles[:min(1024, system.GetProcessHeaps(1024, handles))]:
        said = _Summary(ctypes.sizeof(_Summary))
        if ask(handle, 0, ctypes.byref(said)):
            in_use += said.in_use
            free += max(0, said.there - said.in_use)
    if not in_use:
        raise OSError("Windows does not say what its heaps have in use")
    return in_use, free


def what_python_writes(write: Any) -> str:
    """What *write* writes into a file of the C library that Python itself uses."""

    library = ctypes.CDLL("ucrtbase")
    library._wfopen.argtypes, library._wfopen.restype = [ctypes.c_wchar_p, ctypes.c_wchar_p], ctypes.c_void_p
    library.fclose.argtypes = [ctypes.c_void_p]
    place, name = tempfile.mkstemp(prefix="hermes-memory-")
    os.close(place)
    try:
        if not (file := library._wfopen(name, "w")):
            raise OSError("no file to write to")
        try:
            write(ctypes.c_void_p(file))
        finally:
            library.fclose(file)
        return Path(name).read_text(encoding="ascii", errors="replace")
    finally:
        os.unlink(name)
