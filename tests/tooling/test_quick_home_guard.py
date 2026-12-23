"""The quick home-I/O guard refuses what upstream's refuses and nothing else (``tests/_downstream/quick_home_guard.py``)."""

import itertools
import os
import subprocess
import sys

import pytest

from tests._downstream import quick_home_guard as quick
from tests.home_io_guard import HomeIOGuard

# Its subject is the guard, asked about paths by name: nothing here reads the real home.
pytestmark = [pytest.mark.allow_real_home_io, pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux's way")]


def _verdict(check, guard, *asked, **how):
    try:
        check(guard, *asked, **how)
    except AssertionError as refusal:
        return str(refusal)
    return "allowed"


def test_both_give_one_verdict_for_every_kind_of_path(tmp_path, monkeypatch):
    home, free = tmp_path / "home", tmp_path / "free"
    for folder in (home / "tools/npm/bin", home / "a/b", free / "a/b"):
        folder.mkdir(parents=True)
    for file in (home / "a/config.yaml", free / "a/config.yaml"):
        file.write_text("x")
    for name, target in {"to_home": home, "to_file": home / "a/config.yaml", "to_missing": home / "gone/x",
                         "to_free": free / "a", "loop": free / "loop", "relative": "../home/a", "to_python": sys.prefix,
                         "to_relative": "relative"}.items():
        (free / name).symlink_to(target)
    os.mkfifo(free / "pipe")
    monkeypatch.chdir(free)
    monkeypatch.setenv("HOME", str(home))
    names = [str(at / rest) for at in (home, free, free / "to_home", free / "to_free", free / "to_relative", free / "loop")
             for rest in ("", "a", "a/b", "a/config.yaml", "a/gone", "gone/x", "a/../../home/a", "a/config.yaml/under")]
    names += [str(free / name) for name in ("to_file", "to_missing", "to_missing/y", "to_python", "to_python/bin", "pipe",
                                            "relative/b")]
    names += ["", ".", "..", "../home", "relative/config.yaml", "a", "~", "~/a", "~nobody/x", "/", "/proc/self/cwd/a", "/dev/null",
              "/proc/self/exe", f"/proc/self/root{home}/a", sys.executable, os.path.dirname(sys.prefix), str(home / "tools"),
              str(home / "tools/npm"), str(home / "tools/npm/bin"), str(home / "tools/npm/bin/npm"), str(home / "tools/other"),
              str(tmp_path), "x" * 300, os.fsencode(home / "a"), home / "a", free / "to_file", 3, None]
    names += [f"{folder}/{rest}" for folder in {sys.base_prefix, *(at for at in sys.path if "-packages" in at)} for rest in ("", "x", "..")]
    guards = [HomeIOGuard(lambda roots=roots: roots) for roots in ([home], [], [tmp_path, home], ["/"], [sys.base_prefix])]
    paths = ("/usr/bin", f"/usr/bin:{home / 'tools/npm/bin'}", "../home/tools/npm/bin:.", "")
    seen = set()
    for path, guard in itertools.product(paths, guards):
        monkeypatch.setenv("PATH", path)
        guard.directories[7] = free
        for name, how in itertools.product(names, ({}, {"metadata": True}, {"destructive": True}, {"dir_fd": 7})):
            theirs = _verdict(quick.UPSTREAMS_CHECK, guard, name, **how)
            assert _verdict(quick.check, guard, name, **how) == theirs, (name, how, path, guard.roots())
            seen.add((theirs == "allowed", tuple(how)))
    assert len(seen) == 8  # each way of asking was allowed something and refused something


def test_it_stands_in_for_the_upstream_text_it_was_written_after():
    """Red after a sync that changed the check: bring ``quick_home_guard.check`` in line with it, then ``STANDS_IN_FOR``.
    Until then every test runs on upstream's own, slower."""
    assert quick.stand_in() and HomeIOGuard.check is quick.check


def test_a_folder_made_a_link_into_the_home_is_seen_at_once(tmp_path):
    """Nothing about the disk is kept between two calls, though another process changed it."""
    home, here = tmp_path / "home", tmp_path / "here"
    home.mkdir()
    here.mkdir()
    guard = HomeIOGuard(lambda: [home])
    quick.check(guard, here / "x")
    here.rmdir()
    subprocess.run(["ln", "-s", str(home), str(here)], check=True)
    with pytest.raises(AssertionError, match="REAL hermes home"):
        quick.check(guard, here / "x")
