"""Provider packs: the provider SDKs the bundled Eternia Harness downloads instead of shipping.

OWNER RULING 2026-10-15: each provider SDK the wheel does not carry (``bedrock``,
``vertex``, ``azure-identity``; ``mistral`` was dropped 2026-10-16) is built as its own engine pack per
release — ``packaging.packs.provider-<extra>`` in
``agent_runtime/install_roots/bundle_profiles/bundled-desktop.yaml`` — and the Launcher downloads
it only when the user signs in to that provider. The runtime never downloads
(``security.allow_lazy_installs`` stays false); it answers two questions:

* :func:`pack_for_extra` — which pack carries a missing provider extra, read from
  the bundle's own record (``bundle-manifest.json`` ``packs``, written by
  ``scripts/bundle_profile_package.py``). A source checkout (the Developer
  Edition) has no record and no packs: it installs the extra instead.
* :func:`activate_pack` — take an unpacked pack into this process without a restart
  (``runtime.provider.pack.activate``), checked at once. A runtime started after the unpack
  finds the pack through ``HERMES_ENGINE_PACKS`` and the core's ``hermes-engine-packs.pth``.
* :func:`join_engine_packs` — the serve's start takes in what ``HERMES_ENGINE_PACKS`` names itself, so a
  serve whose launch line never read the ``.pth`` (``harness serve recover --restart`` builds a
  fresh argv) still finds every pack.
* :func:`engines_here` — which folder of each pack this process uses, and why one is left out.

How a pack comes onto the import path, held and checked file by file, is :mod:`agent_runtime.install_roots.engine_door`.

Phones are SDK-free and never reach either (``provider_dependencies._sdk_free``).
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Mapping

from agent_runtime.install_roots import engine_door, same_path

__layer__ = "stores"

__all__ = [
    "PROVIDER_PACK_PREFIX",
    "activate_pack",
    "bundle_packs",
    "engine_folders",
    "engines_here",
    "join_engine_packs",
    "pack_for_extra",
]

logger = logging.getLogger(__name__)

#: Every provider pack's name starts with this; the speech pack does not.
PROVIDER_PACK_PREFIX = "provider-"

#: ``app/agent_runtime/provider_packs.py`` -> the bundle root holding ``bundle-manifest.json``.
_APP_DIR = Path(__file__).resolve().parents[2]


def _bundle_record(app_dir: Path | None = None) -> dict | None:
    """The bundle's record, or None outside a bundle (a checkout's root is not named ``app``)."""
    app = app_dir or _APP_DIR
    if app.name != "app":
        return None
    try:
        record = json.loads((app.parent / engine_door.BUNDLE_RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def bundle_packs(app_dir: Path | None = None) -> tuple[str | None, dict[str, tuple[str, ...]]]:
    """``(commit, {pack: extras})`` this bundle was built with; ``(None, {})`` outside one."""
    record = _bundle_record(app_dir)
    if record is None:
        return None, {}
    packs = record.get("packs")
    if not isinstance(packs, dict):
        return None, {}
    commit = record.get("commit") if isinstance(record.get("commit"), str) else None
    return commit, {str(name): tuple(str(e) for e in extras)
                    for name, extras in packs.items() if isinstance(extras, list)}


def pack_for_extra(extra: str | None, app_dir: Path | None = None) -> dict | None:
    """``{name, commit}`` of the provider pack that carries ``extra`` in this bundle, else None."""
    if not extra:
        return None
    commit, packs = bundle_packs(app_dir)
    for name in sorted(packs):
        if name.startswith(PROVIDER_PACK_PREFIX) and extra in packs[name]:
            return {"name": name, "commit": commit}
    return None


def pack_sizes() -> dict[str, int]:
    """Compressed bytes from the sealed catalog beside bundle/, only for this exact build."""
    return {name: row["size_bytes"] for name, row in ((engine_door.catalog() or {}).get("packs") or {}).items()
            if isinstance(row, dict) and type(row.get("size_bytes")) is int and row["size_bytes"] > 0}


def _refused(reason: str, **data: Any) -> Exception:
    from agent_runtime.providers.provider_refusal import ProviderRefused

    return ProviderRefused(reason, **data)


def activate_pack(site_packages: str, app_dir: Path | None = None) -> dict:
    """Take the unpacked pack whose ``site-packages`` is ``site_packages`` into this process, held and checked at once.

    The pack must be one this bundle offers. Idempotent. Another folder of a pack this process has is refused before
    anything changes: imports would go on coming from the first one. One that cannot be held, or is not file for file
    what this bundle's catalog lists, is refused as ``pack_held``, ``pack_damaged`` or ``pack_unverified``.
    ``{pack, site_packages, activated}``: ``activated`` is False when this process already had it.
    """
    _commit, packs = bundle_packs(app_dir)
    if not packs:
        raise _refused("not_a_bundle")
    directory = Path(site_packages)
    if not directory.is_absolute() or not directory.is_dir():
        raise _refused("pack_not_found")
    try:
        record = json.loads((directory.parent / engine_door.PACK_RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _refused("pack_not_found") from None
    name = record.get("pack") if isinstance(record, dict) else None
    if name not in packs:
        raise _refused("pack_unknown", pack=name if isinstance(name, str) else None)
    resolved, used = str(directory.resolve()), engine_door.folders().get(name)
    # MUTATION: ask for no copy and test_a_second_copy_of_an_engine_is_refused answers activated.
    if used and not same_path(used, resolved):
        raise _refused("pack_copy_in_use", pack=name)
    engine_door.enter(resolved)
    if (problem := engine_door.check(name)) is not None:
        if not used:  # a repaired copy can still be taken in without a restart
            engine_door.forget(name)
        raise _refused(f"pack_{problem}", pack=name)
    listed = engine_door.listed(os.environ)
    if not any(same_path(resolved, p) for p in listed):
        # A child this runtime starts inherits the pack, as one started after a restart would.
        os.environ[engine_door.ENGINE_PACKS_ENV] = os.pathsep.join([*listed, resolved])
    return {"pack": name, "site_packages": resolved, "activated": not used}


def join_engine_packs() -> None:
    """Take in and hold each pack ``HERMES_ENGINE_PACKS`` names, whatever argv started this serve. Nothing is checked
    yet, and nothing that goes wrong here stops the serve: it runs without engines and says so."""
    try:
        engine_door.open_door()
    except Exception:
        logger.exception("no engine pack is used in this process")


def engines_here() -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """``({pack: folder}, {pack: why it is left out}, {pack: folder})`` of this process: the ``site-packages`` it holds and
    imports each engine pack from, those it was handed and does not use (``damaged``, ``held``, ``unverified``), and the
    folders whose pack finished real work here."""
    left_out = engine_door.problems()
    # MUTATION: name them all and test_an_owner_says_the_engine_folder_it_uses reads the damaged one as used.
    return {pack: site for pack, site in engine_door.folders().items() if pack not in left_out}, left_out, engine_door.ran()


def engine_folders(env: Mapping[str, str]) -> frozenset[str]:
    """The folders ``env`` hands a process as engine packs: those that exist, however they are spelled or ordered."""
    return frozenset(os.path.normcase(os.path.realpath(p)) for p in engine_door.listed(env) if os.path.isdir(p))
