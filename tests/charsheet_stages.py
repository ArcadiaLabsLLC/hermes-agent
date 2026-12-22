"""What the character-sheet tests share: cheap file writes, and each draft stage drawn once.

A draft is a folder of files that names nothing outside itself except the home it was
recorded in, so a stage a test only STARTS from is drawn once per process and copied into
that test's own ``HERMES_HOME``. The tests about reaching a stage still walk it for real.
"""

from __future__ import annotations

import io
import os
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

import pytest

from agent_runtime.characters import FakeDraftsman, pipeline

_ROOT = tempfile.TemporaryDirectory(prefix="charsheet-stages-")
_BUILT: dict[object, tuple[Path, object]] = {}


def quick_webp(atlas) -> bytes:
    """The same pixels as ``atlas_to_webp_bytes`` at the encoder's lowest effort (1.3 s becomes 0.03)."""
    out = io.BytesIO()
    atlas.save(out, format="WEBP", lossless=True, quality=0, method=0, exact=True)
    return out.getvalue()


def no_flush(patch) -> None:
    """Writes stay in the page cache: a busy disk makes one ``fsync`` cost 0.3 s."""
    patch.setattr(os, "fsync", lambda fd: None)


@pytest.fixture(autouse=True)
def cheap_files(monkeypatch):
    """No disk flush and no size hunt: none of these tests cuts the power or weighs a sheet.

    The real encoder still runs in the module-scoped installed characters.
    """
    no_flush(monkeypatch)
    monkeypatch.setattr(pipeline, "atlas_to_webp_bytes", quick_webp)


def staged(key: object, build: Callable[[Path], object]):
    """The home *build* leaves behind, copied into this test's home; answers what *build* answered.

    *build* gets a scratch folder and runs once per *key*, in its own home and on its own draftsman.
    """
    if key not in _BUILT:
        root = Path(_ROOT.name) / str(len(_BUILT))
        (root / "home").mkdir(parents=True)
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("HERMES_HOME", str(root / "home"))
            patch.setattr(pipeline.provider, "_generate_image",
                          FakeDraftsman(root / "generated", strip_size=(512, 192), square_px=384, glyph_px=44))
            _BUILT[key] = (root / "home", build(root))
    source, answer = _BUILT[key]
    home = Path(os.environ["HERMES_HOME"])
    shutil.copytree(source, home, dirs_exist_ok=True)
    for record in home.rglob("draft.json"):
        record.write_text(record.read_text(encoding="utf-8").replace(str(source), str(home)), encoding="utf-8")
    return answer
