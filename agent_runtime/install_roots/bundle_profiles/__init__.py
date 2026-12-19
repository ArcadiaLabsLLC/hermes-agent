"""Bundle profiles: one manifest per Hermes distribution (bundled desktop today, phone later).

- ``manifest``: loads and validates a distribution's ``<profile>.yaml`` and applies it through Hermes's existing
  switches (``agent.disabled_toolsets``, config keys, env).
- ``route_gate``: refuses the profile's switched-off upstream dashboard routes with a typed answer, without editing
  upstream's router.
- ``model_downloads``: the ``local_models.downloads`` switch: a bundled profile refuses the model download routes
  and keeps speech loaders offline, so Eternia is the one model downloader.
- ``forced_tree``: mounts the phone's switched-off but still-imported code from a sibling tree that tool and plugin
  discovery never scans.
- ``phone_hint``: tells the phone agent which capabilities its platform lacks, from the phone profile's disabled
  toolsets.

The import closure the packaging step bundles is ``scripts/bundle_profile_closure.py``.
"""

from .manifest import ProfileManifest, ProfileManifestError, apply_to_config, load_profile

__layer__ = "policy"

__all__ = [
    "ProfileManifest",
    "ProfileManifestError",
    "apply_to_config",
    "load_profile",
]
