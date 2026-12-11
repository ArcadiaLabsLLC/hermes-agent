from __future__ import annotations

import importlib.util


def test_stage_graph_implementation_modules_are_removed() -> None:
    # The whole package is gone (its last file, the profile-promotion re-export, went with
    # RT-PKG-DEAD-FORK-CODE-IS-DELETED-WITH-ITS-TESTS), so no stage-graph module can resolve under it.
    assert importlib.util.find_spec("agent_runtime.blueprints") is None
