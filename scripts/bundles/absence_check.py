"""Do the bundles still ship, or name with a reason, everything their code imports? The packager's refusal without a build.

    python -m scripts.bundles.absence_check [--since <commit>]

Exit 0: yes. Exit 1: no; one line per name says who names it and where to ship or list it. The desktop's unjudged absences
(``judged_absences``) over its three systems at once, and the phone's lazy imports of modules it leaves out against their
shrink-only ceiling and what no phone may ship at all; ``--since`` names the phone's in the files changed since that commit.

What each file imports is kept by its content for every work tree of the clone (``kept_reads``), so a run
parses only files it has not seen: a minute or two the first time, about ten seconds after.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import scripts.bundle_profile_closure as closure
from agent_runtime.install_roots import load_profile
from scripts.bundles.bundle_files import tracked_files
from scripts.bundles.judged_absences import absence_problems
from scripts.bundles.kept_reads import kept_reads
from scripts.bundles.plan import first_party_plan, forced_modules
from scripts.bundles.targets import marker_env

DESKTOP, PHONE = "bundled-desktop", "bundled-phone"
DESKTOP_TARGETS = ("win32-x64", "darwin-arm64", "linux-x64")
#: What no phone ships, however it is reached (the owner's ruling: agents' bots are for desktop installs only).
NEVER_ON_A_PHONE = ("telegram", "discord", "slack_bolt", "plugins.platforms.telegram", "plugins.platforms.discord",
                    "plugins.platforms.slack", "agent_runtime.messaging.platforms", "agent_runtime.rpc_methods.messaging")
PROFILES = "agent_runtime/install_roots/bundle_profiles"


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


def never_on_a_phone(walk, index) -> list[str]:
    """The modules of :data:`NEVER_ON_A_PHONE` the phone's bundle would ship, each with the lines that pull it in."""
    # MUTATION: ask ``walk.pinned`` alone and a lazy import brings a part of the bots onto every phone unseen.
    shipped = {name for name in walk.kept | forced_modules(walk, index)
               if any(name == off or name.startswith(off + ".") for off in NEVER_ON_A_PHONE)}
    asked = sorted({f"{row['module']}:{row['line']}" for row in walk.unguarded_into_pruned if row["target"] in shipped})
    return [f"phone bundle: it would ship {', '.join(sorted(shipped))}, which no phone runs. Ask runs_here before the "
            f"import: {'; '.join(asked) or 'a module it keeps imports it'}"] if shipped else []


def phone_problems(since: str | None, ceiling: int) -> list[str]:
    from scripts.bundle_profile_gate import lazy_into_unshipped

    manifest = load_profile(PHONE)
    with closure.walking_for(manifest.packaging_targets):
        walk, index = closure.profile_walk(manifest, parents=True)
        found = lazy_into_unshipped(walk, index)
        never = never_on_a_phone(walk, index)
    if len(found) <= ceiling:
        return never
    changed = set(_git("diff", "--name-only", since).splitlines()) if since else None
    mine = [row["subject"] for row in found
            if changed is None or index[row["module"]].relative_to(closure.ROOT).as_posix() in changed]
    return [*never, f"phone bundle: {len(found)} imports of modules it leaves out, {ceiling} allowed. Ship the module "
            f"(packaging.forced_modules) or switch its feature off in {PROFILES}/{PHONE}.yaml: "
            + ("; ".join(mine[:12]) or "none in the files this change touches: see scripts/bundle_profile_gate.py")]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", help="a commit: name only the phone's findings in files changed since it")
    args = parser.parse_args(argv)
    # The one place the number is kept (never raised): the phone gate's own test.
    from tests.scripts.test_bundle_phone_real_closure import CEILING

    with kept_reads():
        problems = [*desktop_problems(), *phone_problems(args.since, CEILING["lazy_unshipped"])]
    print("\n".join(problems) or "the desktop and phone bundles ship or name all their code imports")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
