"""Each golden case of Eternia's rule spec that names ``within_ms`` answers inside that bound.

The case format (``tests/fixtures/file_tree_spec/cases/README.md``) has the runner time the request alone
and fail a case that took longer than ``within_ms``. That is a wall-time bound, so it runs only on an idle
box (``scripts/test_idle_box_files.txt``, owner ruling 2026-10-10); ``test_project_files_spec_cases.py``
checks every case's answer in the default tier.

Killing mutation (2026-12-19): restart ``LinePattern.matches`` from each found first piece (a backtracking
matcher) -> ``grep_wildcard_pathological_pattern_finishes_within_the_deadline`` red here on an idle box.
"""

from __future__ import annotations

import time

import pytest

from tests.agent_runtime.test_project_files_spec_cases import _build, _cases, _expand, _run

TIMED = [param for param in _cases() if "within_ms" in param.values[1]["expect"]]


def test_the_mirror_has_timed_cases():
    assert TIMED, "no spec case names within_ms"


@pytest.mark.parametrize(("fixture", "case"), TIMED)
def test_a_timed_case_answers_within_its_bound(tmp_path, fixture, case):
    root = _build(fixture, tmp_path)
    started = time.monotonic()
    _run(root, _expand(case["request"]))
    took_ms = (time.monotonic() - started) * 1000
    assert took_ms <= case["expect"]["within_ms"], f"took {took_ms:.0f} ms: {case['about']}"
