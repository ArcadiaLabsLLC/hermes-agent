"""``plugins/eternia-harness/dashboard``'s door: the three runtime names the harness dashboard routes use.

Its own module, not ``harness.py``: the dashboard is a ``stores``-layer module, and a door may sit no
higher than its importer (W0-G6), while the plugin's door is ``wiring``. The fork names are ``stores`` or
lower, imported plainly so the layer gate checks them; upstream's ``hermes_cli.profiles`` names are read at
call time (a module ``__getattr__``), as the route's own import did, so a profile
store replaced on that module is the one the route asks. Published in ``hermes_cli/data/plugin_api_fork.json``.
"""

from __future__ import annotations

from agent_runtime.install_roots import gate_model_download_routes
from agent_runtime.agent_lifecycle import promote_profile_to_persona
from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"
__all__ = ["gate_model_download_routes", "normalize_profile_name", "profile_exists", "promote_profile_to_persona"]
__getattr__ = lazy_door(__name__, {"normalize_profile_name": "hermes_cli.profiles", "profile_exists": "hermes_cli.profiles"})
