"""Fork-owned half of ``tests/cron/test_restart_safe_worker.py``.

The external cron worker never runs on a PM dependency generation built for another
Python. Until v0.23.6 the fork refused it (``cron/worker_bootstrap.py`` seam); since then
upstream's ``pm.environments._skip_foreign_environment`` keeps the interpreter's own packages
and warns, and the fork takes that (owner ruling 2026-12-03, FH-FOOT-SMALL-ROWS-UPSTREAM-FIXED).
Moved out of the upstream file so its bytes stay upstream's; upstream's
generation and worker helpers are imported by name.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from tests.cron.test_restart_safe_worker import _commit_generation, _marked_worker


def test_marked_worker_never_runs_on_a_generation_built_for_another_python():
    """2026-09-29 (alice): a 3.12 interpreter that activates a 3.14 generation imports every
    pure-Python package and none of the compiled ones -- openai died on pydantic_core for
    seven hours. The worker must not run on that tree: upstream's skip keeps this
    interpreter's packages (the generation's sentinel module stays unimportable) and says why.
    The positive control is ``test_marked_worker_keeps_its_generation_through_a_rotation``:
    same generation shape, this interpreter's version, and the sentinel imports."""
    from cron import worker_bootstrap
    import pm.environments

    repo_root = Path(worker_bootstrap.__file__).resolve().parent.parent
    venv = _commit_generation(repo_root, "foreign", with_site_packages=True)
    foreign = f"{sys.version_info[0]}.{sys.version_info[1] + 1}"
    (venv / "pyvenv.cfg").write_text(f"uv = 0.12.3\nversion_info = {foreign}.0\n", encoding="utf-8")
    interpreter = pm.environments.venv_python(venv)
    interpreter.parent.mkdir(parents=True, exist_ok=True)
    interpreter.write_bytes(b"")
    child = _marked_worker(repo_root, subprocess.PIPE)
    _out, err = child.communicate(timeout=60)
    assert f"built for Python {foreign}" in err, err
    assert "keeping this interpreter's own packages" in err, err
    assert "No module named '_generation_sentinel'" in err, err  # the foreign tree stayed off sys.path
