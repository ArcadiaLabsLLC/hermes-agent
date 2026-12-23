"""W0-G6's feature-map arms read on the live tree: upward edges, reaches past a door, same-layer cycle edges,
edges against the written feature order and import cycles inside one feature's modules.

Split out of ``scripts/god_file_probe.py`` so the probe stays under its W0-G1 size ceiling (row
``RT-PKG-A-NEW-SIDEWAYS-IMPORT-THAT-CLOSES-A-FEATURE-CYCLE-IS-CAUGHT``). Each arm's rule lives in its own module
(``god_file_domain_layers``, ``god_file_door_only``, ``god_file_sideways_cycles``); this one reads the fork feature map
once, walks the import edges once (``god_file_domain_layers.feature_edges``, shared by the domain and sideways arms, so
the map and the gate agree), and hands each arm's ``{"importer feature|target feature": [(path, line)]}`` sites and
its baseline counts to the probe, which compares them (``god_file_domain_layers.compare``: exact, shrink-only).
"""

from __future__ import annotations

import json
from pathlib import Path

try:  # imported as ``scripts.god_file_feature_arms`` (the gates)
    from scripts import god_file_domain_layers as _domain
    from scripts import god_file_door_only as _door_only
    from scripts import god_file_feature_order as _order
    from scripts import god_file_inner_cycles as _inner
    from scripts import god_file_sideways_cycles as _sideways
    from scripts.god_file_scope import module_name, resolve_from, tree
    from scripts.source_cache import source
except ImportError:  # run as a script: ``scripts/`` is sys.path[0]
    import god_file_domain_layers as _domain
    import god_file_door_only as _door_only
    import god_file_feature_order as _order
    import god_file_inner_cycles as _inner
    import god_file_sideways_cycles as _sideways
    from god_file_scope import module_name, resolve_from, tree
    from source_cache import source

#: The arms' fixture keys, in the order the probe reports them.
KEYS = (_domain.FIXTURE_KEY, _door_only.FIXTURE_KEY, _sideways.FIXTURE_KEY, _order.FIXTURE_KEY, _inner.FIXTURE_KEY)

Sites = dict[str, list[tuple[str, int]]]


def censuses(root: Path) -> dict[str, Sites]:
    """``{fixture key: sites}`` for the five arms, from one read of the map and one feature edge walk."""
    try:  # the map imports the domain arm, so it is read here, not at import
        from scripts import fork_feature_map as _map
        from scripts.fork_feature_facts import kept_facts
    except ImportError:
        import fork_feature_map as _map
        from fork_feature_facts import kept_facts
    homes = _map.feature_homes(root)
    read = kept_facts(root)

    def imports_of(path: str) -> list:
        facts = read(path, source(root / path)) if (root / path).is_file() else None
        return facts[0] if facts else []

    edges = _domain.edges_from(homes, imports_of, module_name)
    read.save()
    layers = {home.feature: home.layer for home in homes.values()}
    data, features, _problems = _map.load_source((root / _map.SOURCE).read_text(encoding="utf-8"))
    doors = _door_only.door_files({f.id: f.door for f in features}, [d for f in features for d in f.doors])
    published = _door_only.published_names(module_name(door) for door in doors if (root / door).is_file())
    scopes = _inner.packages(homes, lambda f: (root / f).is_file())
    inner_doors = [module_name(door) for door in sorted(f"{scope}/{_inner.DOOR}" for scope in scopes) if door in homes]
    return {
        _domain.FIXTURE_KEY: _domain.census(edges, layers),
        _door_only.FIXTURE_KEY: _door_only.inner_reaches(homes, doors, imports_of, module_name, published),
        _sideways.FIXTURE_KEY: _sideways.census(edges, layers),
        _order.FIXTURE_KEY: _order.census(edges, [str(f) for f in data.get("order") or []]),
        _inner.FIXTURE_KEY: _inner.census(homes, scopes, imports_of, lambda f: tree(root, f), module_name, resolve_from,
                                          _door_only.lazy_tables(inner_doors)),
    }


def fixture(key: str, path: Path) -> dict[str, int]:
    """The baseline counts of arm ``key`` in the layer fixture at ``path``."""
    return dict(json.loads(path.read_text(encoding="utf-8-sig")).get(key, {}))
