"""The skills feature's door, as its consumers meet it (row
``RT-PKG-FINDING-INSTALLING-AND-REVIEWING-SKILLS-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR``).

* Importing the door costs nothing: no skills module loads until a name is read, and every name the door
  lists is the object its module holds.
* The skills inventory the CLI prints (``harness skills inventory --json``) names each shared skill by the
  same package hash every other reader takes from the door, and that hash moves when a support file changes.
"""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]


def test_the_door_loads_no_skills_module_and_serves_each_name_from_its_module():
    """KILLING MUTATION: import ``agent_runtime.skills.install`` at the top of the door -> red (the door
    stops being free to import for the dozen features that need one name)."""
    probe = ("import json, sys; import agent_runtime.skills; "
             "print(json.dumps(sorted(m for m in sys.modules if m.startswith('agent_runtime.skills.'))))")
    done = subprocess.run([sys.executable, "-c", probe], cwd=str(_REPO), capture_output=True, text=True,
                          timeout=120, check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    assert json.loads(done.stdout.strip().splitlines()[-1]) == []

    door = importlib.import_module("agent_runtime.skills")
    for name in door.__all__:
        source, _, attr = door._LAZY_EXPORTS[name].partition(":")
        module = importlib.import_module(source)
        expected = module if not attr and source.rpartition(".")[2] == name else getattr(module, attr or name)
        assert getattr(door, name) is expected, name


def test_the_inventory_names_each_shared_skill_by_the_package_hash_and_a_support_edit_moves_it(
        tmp_path, monkeypatch):
    """KILLING MUTATION: hash only the manifest in ``inventory.build_shared_catalog``
    (``skill_package_content_hash(skill_md, skill_md)``) -> red (the support-file edit keeps the old hash,
    so a realm publish would not see the skill change)."""
    from agent_runtime.agents import ensure_persisted_personas
    from agent_runtime.skills import build_skills_inventory, skill_package_content_hash

    root = tmp_path / "shared-skills"
    skill = root / "two-files"
    (skill / "references").mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: two-files\n---\n\nbody\n", encoding="utf-8")
    support = skill / "references" / "notes.md"
    support.write_text("first\n", encoding="utf-8")
    monkeypatch.setattr("agent_runtime.install_roots.profile_home.get_shared_skills_dir", lambda: root)

    def inventory_hash() -> str:
        rows = build_skills_inventory(personas=ensure_persisted_personas(), realms=[])["skills"]
        return next(row["content_hash"] for row in rows if row["slug"] == "two-files")

    before = inventory_hash()
    assert before == skill_package_content_hash(skill, skill / "SKILL.md")

    support.write_text("second, longer\n", encoding="utf-8")
    after = inventory_hash()
    assert after != before
    assert after == skill_package_content_hash(skill, skill / "SKILL.md")
