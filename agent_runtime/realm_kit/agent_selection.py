"""Which agent definitions a realm publishes: the realm noun that every reader shares.

A realm's required agents (its workspace rosters and office placements) always
travel; in ``selected`` mode its explicit selection travels too. What resolves to
a definition in the local catalog is published, the rest is reported missing. The
caller brings the catalog and the required ids it read, so this answer is the same
for the publish and for any feature that asks who a realm holds.
"""

from __future__ import annotations

from typing import Any, Iterable

from agent_runtime.vocabulary import Realm

__layer__ = "policy"


def realm_agent_selection(realm: Realm, catalog: Iterable[str], required: Iterable[str]) -> dict[str, Any]:
    """The realm's publish mode, selection, catalog, required, published and missing agent ids, each sorted."""

    catalog = sorted(set(catalog))
    required = sorted(set(required))
    selection = sorted(set(getattr(realm, "agent_selection", None) or []))
    mode = getattr(realm, "agent_publish_mode", "workspace") or "workspace"
    effective = set(required)
    if mode == "selected":
        effective.update(selection)
    return {
        "mode": mode,
        "selection": selection,
        "catalog": catalog,
        "required": required,
        "published": sorted(effective & set(catalog)),
        "missing": sorted(effective - set(catalog)),
    }
