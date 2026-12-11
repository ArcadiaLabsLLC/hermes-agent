"""The character-sheet package ships in the one hermes wheel.

Ruling Q9 (god-file program, 2026-09-25) guarded the charsheet skill's wheel story: the package
had to import from the shipped wheel, which then did not ship ``agent_runtime``. The package now
lives at ``agent_runtime/agents/characters/charsheet/`` and ``agent_runtime`` ships in the one
wheel, so what Q9 wanted holds when the wheel's package discovery finds the package and its two
inner packages.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from setuptools import find_packages

REPO = Path(__file__).resolve().parents[2]
CHARSHEET = "agent_runtime.agents.characters.charsheet"


def test_the_wheel_ships_the_charsheet_package_and_its_inner_packages():
    # MUTATION: drop "agent_runtime.*" from pyproject's packages.find include -> red
    find = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["packages"]["find"]
    found = set(find_packages(where=str(REPO), include=find["include"], exclude=find.get("exclude", ())))

    assert {CHARSHEET, f"{CHARSHEET}.draft", f"{CHARSHEET}.pipeline"} <= found
