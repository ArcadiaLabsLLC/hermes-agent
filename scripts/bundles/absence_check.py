"""Do the bundles still ship, or name with a reason, everything their code imports? The packager's refusal without a build.

    python -m scripts.bundles.absence_check [--since <commit>]

Exit 0: yes. Exit 1: no; one line per name says who names it and where to ship or list it. The desktop's unjudged absences
(``judged_absences``) over its three systems at once, and the phone's lazy imports of modules it leaves out against their
shrink-only ceiling; ``--since`` names the phone's in the files changed since that commit.

What each file imports is kept in the user's cache folder by the file's content, for every checkout together, so a run
parses only files it has not seen: a minute or two the first time, about ten seconds after.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import scripts.bundle_profile_closure as closure
from agent_runtime.install_roots import load_profile
from scripts.bundles.bundle_files import tracked_files
from scripts.bundles.judged_absences import absence_problems
from scripts.bundles.plan import first_party_plan
from scripts.bundles.targets import marker_env

DESKTOP, PHONE = "bundled-desktop", "bundled-phone"
DESKTOP_TARGETS = ("win32-x64", "darwin-arm64", "linux-x64")
PROFILES = "agent_runtime/install_roots/bundle_profiles"
#: What reads a file's imports: a change there forgets every kept answer.
_READERS = ("scripts/bundle_profile_closure.py", "scripts/bundles/closure_platform.py")


class KeptImports:
    """``bundle_profile_closure._parse_imports`` with its answers kept on disk by content, module name and platform."""

    def __init__(self, path: Path, parse):
        self._path, self._parse, self._used = path, parse, {}
        self._reader = hashlib.sha256(b"".join((closure.ROOT / rel).read_bytes() for rel in _READERS)).hexdigest()
        try:
            kept = json.loads(path.read_text(encoding="utf-8"))
            self._kept = kept["rows"] if kept["reader"] == self._reader else {}
        except (OSError, ValueError, KeyError, TypeError):
            self._kept = {}

    def __call__(self, path: Path, module: str, is_pkg: bool, switched_off=()):
        env = [closure.TARGET_ENV.get(key) for key in ("os_name", "sys_platform", "platform_system")]
        source = path.read_bytes()
        # The switches matter only to a file that asks them, so a profile's new switch re-reads those few and not the tree.
        about = json.dumps([module, is_pkg, env, list(switched_off) if b"runs_here" in source else []]).encode()
        # MUTATION: leave the content out of the key and test_bundle_absence_check's edited-file case reddens.
        key = hashlib.sha256(about + source).hexdigest()[:32]
        rows = self._kept.get(key)
        if rows is None:
            rows = [list(row) for row in self._parse(path, module, is_pkg, switched_off)]
        self._used[key] = rows
        return [tuple(row) for row in rows]

    def save(self) -> None:
        """Keep what this run used, and the older answers other branches may still use while they are not many."""
        if self._used.keys() <= self._kept.keys():
            return
        rows = {**(self._kept if len(self._kept) < 4 * len(self._used) else {}), **self._used}
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(f".{hashlib.sha256(str(closure.ROOT).encode()).hexdigest()[:8]}.tmp")
        temporary.write_text(json.dumps({"reader": self._reader, "rows": rows}), encoding="utf-8")
        temporary.replace(self._path)


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(closure.ROOT), *args], capture_output=True, text=True, check=True,
                          timeout=60).stdout.strip()


def desktop_problems() -> list[str]:
    manifest = load_profile(DESKTOP)
    index = closure.module_index(plugins=manifest.packaging_plugins)
    # Both arms of a platform branch are read, so one walk answers for the three systems.
    with closure.walking_for(DESKTOP_TARGETS, {name: marker_env(name, "3.14.7") for name in DESKTOP_TARGETS}):
        shipped, _pinned, _index = first_party_plan(manifest, index)
        return [f"desktop bundle: {line.removeprefix('unjudged absence: ')} [{PROFILES}/{DESKTOP}.yaml]"
                for line in absence_problems(manifest, shipped, index, tracked_files())]


def phone_problems(since: str | None, ceiling: int) -> list[str]:
    from scripts.bundle_profile_gate import lazy_into_unshipped

    manifest = load_profile(PHONE)
    with closure.walking_for(manifest.packaging_targets):
        walk, index = closure.profile_walk(manifest, parents=True)
        found = lazy_into_unshipped(walk, index)
    if len(found) <= ceiling:
        return []
    changed = set(_git("diff", "--name-only", since).splitlines()) if since else None
    mine = [row["subject"] for row in found
            if changed is None or index[row["module"]].relative_to(closure.ROOT).as_posix() in changed]
    return [f"phone bundle: {len(found)} imports of modules it leaves out, {ceiling} allowed. Ship the module "
            f"(packaging.forced_modules) or switch its feature off in {PROFILES}/{PHONE}.yaml: "
            + ("; ".join(mine[:12]) or "none in the files this change touches: see scripts/bundle_profile_gate.py")]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", help="a commit: name only the phone's findings in files changed since it")
    args = parser.parse_args(argv)
    # The one place the number is kept (never raised): the phone gate's own test.
    from tests.scripts.test_bundle_phone_real_closure import CEILING

    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    kept = KeptImports(cache / "hermes-bundle-imports.json", closure._parse_imports)
    closure._parse_imports = kept
    problems = [*desktop_problems(), *phone_problems(args.since, CEILING["lazy_unshipped"])]
    kept.save()
    print("\n".join(problems) or "the desktop and phone bundles ship or name all their code imports")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
