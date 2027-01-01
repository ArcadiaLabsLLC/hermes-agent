"""A plugin's manifest is parsed once a process, not once more for each agent.

Upstream looks for its plugins again for every profile and every profile's chat store, and parses each manifest twice at
that. What is kept goes by the text, so a changed file is read anew. ``shipped_plugins`` puts it in place.
"""

from __future__ import annotations

import copy
import functools

#: Texts kept: every bundled plugin's manifest and as many again of the agents' own.
_MANIFESTS = 256


@functools.cache
def _kept(parse):
    """One for each parser, whichever module asks."""
    return functools.lru_cache(maxsize=_MANIFESTS)(parse)


def _parsed_once(parse):
    kept = _kept(parse)

    def parsed(text):
        # MUTATION: hand out the kept one and test_each_agents_plugins_are_found_with_one_parse_a_manifest sees the
        # other agent's change.
        return copy.deepcopy(kept(text))

    return parsed


#: Module, function, and what holds it. Each of these two modules parses nothing but manifests.
HELD = (
    ("hermes_cli.plugins_manifest", "fast_safe_load", _parsed_once),
    ("hermes_cli.plugins_manifest", "declared_version", _parsed_once),
    ("gateway.config", "fast_safe_load", _parsed_once),
)
