"""Fork: an install and an update end by compiling Hermes' own code, so the first start afterwards need not.

An install calls it (``hermes postinstall``). Upstream compiles after each update itself, but not on Windows: there
``around_upstream`` has it call this. A start that finds nothing compiled takes twice as long.
The libraries stay as they are: they gave back half a second, for 10,000 files that Windows' virus scanner reads.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

_NEVER_STARTED = frozenset({"tests", "evals", "venv", "node_modules"})
_LONGEST_SECONDS = 300


def _own_code(root: Path) -> list[str]:
    """The top-level modules and packages of *root*."""
    return [
        str(entry) for entry in sorted(root.iterdir())
        if not entry.name.startswith(".") and not entry.is_symlink() and (
            entry.suffix == ".py" and entry.is_file()
            or entry.name not in _NEVER_STARTED and (entry / "__init__.py").is_file())
    ]


def compile_ahead(root: Path) -> bool:
    """Compile the checkout at *root* for the interpreter it starts with; what is compiled already stays.

    Only a source checkout: nothing may be written into the bundled edition, whose installer compiles it.
    Says that it runs. Never raises, and passes over a file that is locked: a start compiles what is missing.
    """
    try:
        if not (root / ".git").exists():
            return False
        from hermes_cli._subprocess_compat import windows_hide_flags
        from pm.environments import project_python

        print("→ Preparing Hermes' code, so that it starts faster...", flush=True)
        started = time.monotonic()
        # -I: into the folders themselves, also where this process (an update's) keeps its own compiled files elsewhere.
        # The dependency environment's interpreter: an update can have brought another Python than this process runs on.
        done = subprocess.run(
            [str(project_python(root)), "-I", "-m", "compileall", "-qq", "-j", "0", *_own_code(root)],
            cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=_LONGEST_SECONDS, creationflags=windows_hide_flags(), check=False,
        ).returncode == 0
    except Exception as exc:  # health: allow BLE001 -- the install or update is done; the next start compiles
        print(f"⚠ Hermes' code could not be prepared; its next start takes longer: {exc}", flush=True)
        return False
    print(f"✓ Prepared in {time.monotonic() - started:.0f} s" if done
          else "⚠ Not all of Hermes' code could be prepared; its next start may take longer", flush=True)
    return done
