"""Stage 4 — cold-init ATTRIBUTION, not remedy.

Is first-turn-per-profile cold init dominated by duplicate tool-registry probing?
(the storm ran the registry checks more than once, read off repetition patterns
in a shared, pid-less log). Not settled here. These counters exist to say whether
the suspect was even present, and the rows below defend the one property that
makes such a count worth having: **``0`` is a verdict and ABSENT is a shrug, and
the record must never confuse them.**
"""

from __future__ import annotations






# --------------------------------------------------------------------------- #
# The registry's probe-round counter                                           #
# --------------------------------------------------------------------------- #
def test_a_pass_that_really_probes_counts_one_round_and_a_cached_pass_counts_none():
    """A round is WORK, not a call.

    The 30 s TTL cache is what makes the second pass free; counting it would
    inflate exactly the number the "is cold init duplicate probing?" decision
    turns on, and inflate it in the direction that argues for the remedy.
    """

    from tools import registry as registry_module

    probes = {"n": 0}

    def _check():
        probes["n"] += 1
        return True

    # A private registry instance and a closure nothing else holds: this row
    # must not reach for ``invalidate_check_fn_cache()``, which would clear the
    # TTL cache the WHOLE process shares and hand every later test in the run a
    # cold re-probe of docker/playwright/sockets. The closure is unique, so its
    # cache entry starts absent and is evicted by name below.
    reg = registry_module.ToolRegistry()
    reg.register(
        "phase_probe_tool",
        "phase_probe_toolset",
        {"description": "d", "parameters": {}},
        lambda **kw: "ok",
        check_fn=_check,
    )
    before = registry_module.probe_rounds_this_thread()

    reg.get_definitions({"phase_probe_tool"})
    assert registry_module.probe_rounds_this_thread() == before + 1
    assert probes["n"] == 1

    reg.get_definitions({"phase_probe_tool"})
    assert registry_module.probe_rounds_this_thread() == before + 1, (
        "a pass served entirely from the TTL cache did no probing and is not a round"
    )
    assert probes["n"] == 1

    cache_key = (_check, registry_module.check_fn_cache_scope())
    registry_module._check_fn_cache.pop(cache_key, None)
    reg.get_definitions({"phase_probe_tool"})
    assert registry_module.probe_rounds_this_thread() == before + 2
    assert probes["n"] == 2
    registry_module._check_fn_cache.pop(cache_key, None)
    registry_module._check_fn_last_good.pop(_check, None)
