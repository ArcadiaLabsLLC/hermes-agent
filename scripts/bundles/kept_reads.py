"""What the closure walk and the profile gate read out of each file, kept on disk by content for the checks that only
read (never the packager).

What one file imports depends on its text and its module name, on the platforms walked for where the file can ask
about a platform, and on the profile's switched-off modules where it asks about switches. Those are the key
(``scripts/kept_facts.py`` adds the reading code), so an edited file is read again and an unchanged one is not, in
every work tree of the clone and for every profile.
"""

from __future__ import annotations

import contextlib
import json
import re
from collections.abc import Iterator
from pathlib import Path

from scripts import bundle_profile_closure as closure
from scripts import bundle_profile_gate as gate
from scripts.kept_facts import Kept, shared_folder

_WALK = [closure.ROOT / rel for rel in ("scripts/bundle_profile_closure.py", "scripts/bundles/closure_platform.py",
                                         "scripts/bundles/closure_doors.py")]
_GATE = [closure.ROOT / "scripts/bundle_profile_gate.py", *_WALK]
_OS, _NAME = re.compile(r"\bos\b"), re.compile(r"\bname\b")


def _asks_platform(source: str) -> bool:
    """Whether the text can hold a probe ``closure_platform`` answers: ``sys.platform``, ``platform.system()`` or
    ``os.name``, however it is spaced."""
    return "platform" in source or bool(_OS.search(source) and _NAME.search(source))


@contextlib.contextmanager
def kept_reads(folder: Path | None = None) -> Iterator[Kept]:
    """Inside the block the walk and the gate ask the stores first; the walk's is yielded (``fresh``: files it read)."""
    folder = folder or shared_folder(closure.ROOT)
    imports, facts = Kept(folder, "bundle-imports", None, _WALK), Kept(folder, "bundle-gate", None, _GATE)
    plain_imports, plain_facts = closure._parse_imports, gate._file_facts

    def parse_imports(path: Path, module: str, is_pkg: bool, switched_off: tuple[str, ...] = ()) -> list[tuple]:
        source = _source_text(path)
        if source is None:
            return []
        # MUTATION: leave ``env`` out and test_kept_facts reddens (Android is given what Windows imports).
        env = [closure.TARGET_ENV.get(key) for key in ("os_name", "sys_platform", "platform_system")]
        about = json.dumps([module, is_pkg, env if _asks_platform(source) else [],
                            list(switched_off) if "runs_here" in source else []])
        rows = imports.answer(about, source, lambda: list(closure._import_rows(source, module, is_pkg, switched_off)))
        return [tuple(row) for row in rows]

    def file_facts(module: str, path: Path) -> dict:
        source, is_pkg = _source_text(path), path.name == "__init__.py"
        if source is None:
            return plain_facts(module, path)
        return facts.answer(json.dumps([module, is_pkg]), source, lambda: gate._read_facts(module, is_pkg, source))

    closure._parse_imports, gate._file_facts = parse_imports, file_facts
    try:
        yield imports
        imports.save()
        facts.save()
    finally:
        closure._parse_imports, gate._file_facts = plain_imports, plain_facts


def _source_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return None
