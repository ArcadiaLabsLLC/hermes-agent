"""The count of fork files that copy upstream code (``[up-copy]``) only goes down.

Generator: ``scripts/fork_upstream_copies.py`` (lane w1127m-hmsort1). A full scan reads every upstream
``.py`` blob at ~30 revisions, too slow for the suite, so the test reads the committed result file
``tests/fixtures/fork_upstream_copies.json`` (refreshed by ``--write``) against the shrink-only baseline
``tests/fixtures/fork_upstream_copies_baseline.json``.

Killing mutation: set ``"real"`` in the result file one above the baseline's ``real_copies`` and
``test_upstream_copies_stay_under_the_baseline`` reds with ``[up-copy] ... over the baseline``.
"""

from __future__ import annotations

import pytest

from scripts import fork_upstream_copies as copies

pytestmark = pytest.mark.gate


def test_upstream_copies_stay_under_the_baseline(capsys):
    assert copies.main(["--check"]) == 0, capsys.readouterr().out


def test_a_copied_function_matches_and_comments_do_not_count():
    body = [f"    value_{i} = compute_something_long(argument_{i}, other_{i})" for i in range(14)]
    fork = copies.normalize("\n".join(["def f():", *body]))
    upstream = copies.normalize("\n".join(["# upstream says hi", "def f():  # a comment", "", *body]))

    fork_windows = {h for h, _, keep in copies.windows(fork) if keep}
    upstream_windows = {h for h, _, _ in copies.windows(upstream)}

    assert fork_windows and fork_windows <= upstream_windows


def test_an_import_block_is_not_a_distinctive_window():
    lines = copies.normalize("\n".join(f"import module_{i}" for i in range(20)))

    assert not any(keep for _, _, keep in copies.windows(lines))
