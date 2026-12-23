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
* :func:`activate_pack` — put an unpacked pack on this process's import path
  without a restart (``runtime.provider.pack.activate``). A runtime started
  after the unpack finds the pack through ``HERMES_ENGINE_PACKS`` and the core's
  ``hermes-engine-packs.pth``, the speech pack's door; this is the same
  ``site.addsitedir`` that ``.pth`` line runs, for a runtime already up.
* :func:`engines_on_path` — which folder of each pack this process really imports from.
* :func:`join_engine_packs` — the serve's start runs that ``.pth`` line's rule itself, so a
  serve whose launch line never read the ``.pth`` (``harness serve recover --restart`` builds a
  fresh argv; ``pm.environments.activate_dependencies`` re-adds only its environment's
  ``site-packages``) still finds every pack ``HERMES_ENGINE_PACKS`` names.

Phones are SDK-free and never reach either (``provider_dependencies._sdk_free``).
"""

from __future__ import annotations

import importlib
import json
import os
import site
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping

from agent_runtime.install_roots import same_path

__layer__ = "stores"

__all__ = [
    "BUNDLE_RECORD",
    "ENGINE_PACKS_ENV",
    "PACK_RECORD",
    "PROVIDER_PACK_PREFIX",
    "activate_pack",
    "bundle_packs",
    "engine_folders",
    "engines_on_path",
    "join_engine_packs",
    "pack_for_extra",
]

#: The packager's record beside ``app/`` (``scripts/bundles/bundle_files.BUNDLE_MANIFEST``).
BUNDLE_RECORD = "bundle-manifest.json"
#: The packager's record at an engine pack's root (``…PACK_MANIFEST``).
PACK_RECORD = "engine-pack.json"
#: The variable the core's ``hermes-engine-packs.pth`` reads (``…ENGINE_PACKS_ENV``).
ENGINE_PACKS_ENV = "HERMES_ENGINE_PACKS"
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
        record = json.loads((app.parent / BUNDLE_RECORD).read_text(encoding="utf-8"))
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
    record = _bundle_record()
    if not record or not record.get("commit"):
        return {}
    try:
        catalog = json.loads((_APP_DIR.parent.parent / "engine-packs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if (not isinstance(catalog, dict) or catalog.get("schema") != 1
            or catalog.get("hermes_commit") != record["commit"]
            or catalog.get("target") != record.get("target")
            or catalog.get("python_version") != record.get("python_version")
            or not isinstance(catalog.get("packs"), dict)):
        return {}
    return {name: row["size_bytes"] for name, row in catalog["packs"].items()
            if isinstance(row, dict) and type(row.get("size_bytes")) is int and row["size_bytes"] > 0}


def _refused(reason: str, **data: Any) -> Exception:
    from agent_runtime.providers.provider_refusal import ProviderRefused

    return ProviderRefused(reason, **data)


def activate_pack(site_packages: str, app_dir: Path | None = None) -> dict:
    """Put the unpacked pack whose ``site-packages`` is ``site_packages`` on the import path.

    The pack must be one this bundle offers, built from this bundle's commit (its
    ``engine-pack.json`` one level up says so) — a pack from another release would
    load an SDK the core was never resolved against. Idempotent. Another folder of a pack this process has is
    refused before anything changes: imports would go on coming from the first one.
    ``{pack, site_packages, activated}``: ``activated`` is False when it was already on the path.
    """
    commit, packs = bundle_packs(app_dir)
    if not packs:
        raise _refused("not_a_bundle")
    directory = Path(site_packages)
    if not directory.is_absolute() or not directory.is_dir():
        raise _refused("pack_not_found")
    try:
        record = json.loads((directory.parent / PACK_RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _refused("pack_not_found") from None
    name = record.get("pack") if isinstance(record, dict) else None
    if name not in packs:
        raise _refused("pack_unknown", pack=name if isinstance(name, str) else None)
    if commit is None or record.get("commit") != commit:
        raise _refused("pack_mismatch", pack=name)
    resolved, listed = str(directory.resolve()), _listed(os.environ)
    # MUTATION: ask for no copy and test_a_second_copy_of_an_engine_is_refused answers activated.
    if (used := _first_copies([*sys.path, *listed]).get(name)) and not same_path(used, resolved):
        raise _refused("pack_copy_in_use", pack=name)
    already = not _join(resolved)
    if not already and not any(same_path(resolved, p) for p in listed):
        # A child this runtime starts inherits the pack, as one started after a restart would.
        os.environ[ENGINE_PACKS_ENV] = os.pathsep.join([*listed, resolved])
    return {"pack": name, "site_packages": resolved, "activated": not already}


def join_engine_packs() -> list[str]:
    """Put each existing ``HERMES_ENGINE_PACKS`` folder on this process's import path, once.

    The rule of the core's ``hermes-engine-packs.pth`` line (a missing folder is skipped), run by the serve at its
    start whatever argv started it. Of two folders of one pack only the first stays, here and for the processes this
    one starts. Returns the folders it added.
    """
    listed = [p for p in _listed(os.environ) if os.path.isdir(p)]
    first = _first_copies([*sys.path, *listed])
    # MUTATION: drop none and test_of_two_copies_handed_in_at_a_start_only_the_first_joins names both.
    second = [p for p in listed if (pack := _pack_name(p)) is not None and not same_path(first[pack], p)]
    if second:
        sys.path[:] = [entry for entry in sys.path if not any(same_path(entry, p) for p in second)]
        listed = [p for p in listed if p not in second]
        os.environ[ENGINE_PACKS_ENV] = os.pathsep.join(listed)
    return [resolved for resolved in (str(Path(p).resolve()) for p in listed) if _join(resolved)]


def engines_on_path() -> dict[str, str]:
    """``{pack: folder}``: the ``site-packages`` this process imports each engine pack from, read off its import path."""

    return {pack: str(Path(folder).resolve()) for pack, folder in _first_copies(sys.path).items()}


def engine_folders(env: Mapping[str, str]) -> frozenset[str]:
    """The folders ``env`` hands a process as engine packs: those that exist, however they are spelled or ordered."""

    return frozenset(os.path.normcase(os.path.realpath(p)) for p in _listed(env) if os.path.isdir(p))


def _listed(env: Mapping[str, str]) -> list[str]:
    return [p for p in env.get(ENGINE_PACKS_ENV, "").split(os.pathsep) if p]


def _first_copies(folders: Iterable[str]) -> dict[str, str]:
    """The first of ``folders`` that holds each pack, by the name in its record, never the folder's own."""

    found: dict[str, str] = {}
    for folder in filter(None, folders):
        if (name := _pack_name(folder)) is not None:
            found.setdefault(name, folder)
    return found


def _pack_name(folder: str) -> str | None:
    try:
        record = json.loads((Path(folder).parent / PACK_RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    name = record.get("pack") if isinstance(record, dict) else None
    return name if isinstance(name, str) else None


def _join(resolved: str) -> bool:
    """``site.addsitedir`` *resolved* unless it is already on the path; True when it was added."""
    if any(same_path(resolved, entry) for entry in sys.path):
        return False
    site.addsitedir(resolved)
    importlib.invalidate_caches()
    return True
