"""Where the Lens recipe shelf keeps its files under the store root: one folder per workspace, one document per
shared monitor recipe.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "lens_recipe_path",
    "LENS_RECIPES_DIRNAME",
    "lens_recipes_root",
]


#: The Lens RECIPE shelf: what each workspace SHARES of its Lens monitors (plan
#: ``docs/agent-runtime-harness/planned/lens-shared-recipes-2026-11-15.md`` §2). One folder per
#: workspace token, one document per shared monitor. It is not the Lens store (``<head
#: home>/lens/``, what this PC runs): nothing here is ever polled.
LENS_RECIPES_DIRNAME = "lens_recipes"


def lens_recipes_root() -> Path:
    """Every workspace's shelf: ``store/lens_recipes/<workspace>/`` — the recipe family's store
    root (its token is ``<workspace>/<recipe>``)."""

    return install_roots.store_root() / LENS_RECIPES_DIRNAME


def lens_recipe_path(workspace_id: str, recipe_id: str) -> Path:
    """One shared recipe's document, keyed by the workspace's and the monitor id's path tokens."""

    return lens_recipes_root() / install_roots.safe_path_token(workspace_id) / f"{install_roots.safe_path_token(recipe_id)}.json"
