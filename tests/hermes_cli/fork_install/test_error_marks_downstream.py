"""Hermes is started without the columns of its error marks (3 MB); what an agent runs in its terminal has them."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_SAYS = "print(all(column is None for *_line, column, _end in (lambda: 1).__code__.co_positions()))"


def test_what_hermes_starts_keeps_the_marks_of_its_error_reports():
    program = f"{_SAYS}\nimport hermes_cli.fork_install, subprocess, sys\nsys.stdout.flush()\nsubprocess.run([sys.executable, '-c', {_SAYS!r}], check=True)"
    said = subprocess.run([sys.executable, "-c", program], env={**os.environ, "PYTHONNODEBUGRANGES": "1"},
                          cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True, timeout=15, check=True)
    assert said.stdout.split() == ["True", "False"]
