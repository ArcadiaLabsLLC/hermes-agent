"""Start-up cuts for ``hermes`` read-only verbs (HQ3, 2026-10-01).

Two cuts, each pinned where its guarantee lives:

* ``gettext.find`` is answered once per question per process
  (``hermes_cli.fork_install.gettext_find_memo``), and ``main()`` installs it BEFORE the parser
  tree is built — the ~620 parsers are where the probes were spent.
* ``hermes_cli.harness_parts.parser`` (imported for every ``hermes harness`` verb) no longer
  imports the charsheet draft pipeline or PIL; the pet verbs import them when
  they run.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]


def _probe(code: str) -> list:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in (str(REPO_ROOT), os.environ.get("PYTHONPATH")) if p)}
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=str(REPO_ROOT), env=env, timeout=240, check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]
    return json.loads(result.stdout.strip().splitlines()[-1])


_DEFERRED = "m == 'PIL' or m.startswith(('PIL.', 'agent_runtime.characters.charsheet.draft'))"


def test_the_harness_parser_does_not_import_the_charsheet_pipeline_or_pil():
    before, after = _probe(
        "import json, sys\n"
        "import hermes_cli.harness_parts.parser\n"
        f"before = sorted(m for m in sys.modules if {_DEFERRED})\n"
        "from pathlib import Path\n"
        "from agent_runtime.characters import pets\n"
        "pets._pet_sheet_revision(Path('missing.png'))\n"
        f"after = sorted(m for m in sys.modules if {_DEFERRED})\n"
        "print(json.dumps([before, after]))\n"
    )

    assert before == []
    # Positive control: the probe sees the pipeline the moment a pet verb needs it.
    assert "agent_runtime.characters.charsheet.draft.installed" in after
