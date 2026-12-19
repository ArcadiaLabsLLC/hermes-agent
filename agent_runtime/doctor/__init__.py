"""``harness doctor`` — the chat runtime's health report (the package map, rule 16).

The door of the fork feature ``doctor``: the doctor commands (``harness doctor`` and upstream's
``hermes doctor`` downstream checks) import only the names in ``__all__``; the modules here import
one another, never this door. Served lazily (PEP 562, ``lazy_door``) so reading the door loads
nothing until a name is read.

Entry points (what calls in):

* ``run_harness_doctor`` (``harness_parts/doctor_commands``) → ``run`` → the
  probe that answers a section (``probes`` or ``census``).
* ``doctor_detail_sources`` — the CLI printer's per-section detail line →
  ``run``.
* A test asking one section its question → ``probes`` / ``census`` directly
  (a probe takes a context or ``None``, which is why each stays a bare seam).

Modules, lowest layer first (no module imports one above it — W0-G6):

======  ======  ===============================================================
module  layer   owns
======  ======  ===============================================================
model   models  the ``HEALTH_*`` vocabulary, ``DEFAULT_WORKTREE_MIN_AGE_SECONDS``,
                the probe context, ``DoctorSection``, ``_error_text``
probes  lanes   the five one-question probes (worktrees, event log, persona
                binding, root-config misplacement, model authority)
census  lanes   the roster/office join: the orphan and duplicate classifiers,
                the per-workspace sweeps, ``_placement_census_report``
run     lanes   ``run_harness_doctor``, the payload publish helpers, and
                ``DOCTOR_SECTIONS`` — THE table (it names every probe, so it
                lives with the one module that imports them all)
======  ======  ===============================================================

Payload schema history
----------------------

``schema_version`` is stamped by ``run_harness_doctor``. This is a HISTORY of
the schema, not a description of the current one (it moved here from the
payload literal's comment, 2026-09-25):

    3: ``ok``/``needs_fix`` became derived, ``summary.section_health`` /
    ``defective_sections`` / ``unexamined_sections`` are new, a
    ``finding_counts`` value may now be ``None`` (class not observed), and
    ``findings.snapshot_build`` separates a snapshot CRASH from an
    observation of null-id rows.
    4: ``findings.root_config_misplacement`` is new — root-only keys an
    operator set in a PROFILE config, where the reader never looks. It is
    a DEFECT rather than a notice because the value is silently inert:
    the 2026-08-13 case left the S7-A patch producer dark for its whole
    life while ``harness status`` reported the flag as on.
    5: ``findings.placement_census`` is new — the roster/office join
    (plan D8), read-only, with ``summary.finding_counts`` gaining
    ``orphan_actors`` and ``unplaced_rows``.
    6: ``findings.placement_census.desk_litter`` is new (plan DL-H1) —
    the ITEM-level desk sweep the actor-level join is blind to, with
    ``summary.finding_counts`` gaining ``desk_litter``. No new section:
    the census's own health absorbs it, at ``notice``.
    (RETIRED at 10, below. Kept in this list because the list is a
    HISTORY of the schema, not a description of the current one.)
    7: ``findings.placement_census.duplicate_placements`` is new (H-H8) —
    item ids held by more than one live actor, with
    ``summary.finding_counts`` gaining ``duplicate_placements``. No new
    section again, and the census's health absorbs it at ``notice``
    EXCEPT for the ``same_instance`` reason, which is a defect.
    8: every ``findings.placement_census.orphan_actors`` row gains a
    ``reason`` (H-H4), one of the three ``ORPHAN_ACTOR_*`` tokens. No new
    section, no new count and no health change — the split the
    remediation string described in prose is now a field, and
    ``retire_incomplete`` is the standing detector for the "row archived,
    desk still live" half-state the retire ack alone used to witness.
    (7 and 8 were authored concurrently on two branches and BOTH claimed
    7; they are two independent schema-visible additions, so the merge
    numbered them in landing order rather than folding two contracts into
    one version an operator could not tell apart.)
    9: ``findings.root_config_misplacement`` gains ``remediation`` (the
    class's one cure, present even when the section is ``ok``) and
    ``scope`` (``profiles_examined`` / ``root_only_key_patterns`` — the
    denominator a misplacement COUNT has to be read against before two
    machines' numbers are compared). Additive only: no health change, no
    new section, no new count.
    10: ``findings.placement_census.desk_litter`` is REMOVED, and with it
    ``summary.finding_counts.desk_litter`` and the per-workspace key —
    the first REMOVAL this schema has made, which is why it moves the
    version rather than riding as an additive change. The census existed
    to pair a desk with the agent that "owned" it; the owner ruled on
    2026-09-18 that a desk is one generic furniture object every agent can
    use, addressed by its own synthetic id, so there is no pairing left to
    be broken and every one of the four ``DESK_LITTER_*`` reasons would
    have fired on every correctly-placed generic desk forever. A finding
    class that cannot be cleared is a finding class that stops being read.
    ``orphan_actors``, ``unplaced_rows`` and ``duplicate_placements`` are
    untouched — they are kind-agnostic and ask about ACTORS, not desks.
    11: ``findings.snapshot_null_id_rows``, ``findings.snapshot_build`` and
    ``summary.finding_counts.snapshot_null_id_rows`` are REMOVED with the
    snapshot frame they inspected (row
    RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL).

Outside code imports this door, never its modules.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "_census_duplicate_placements": "agent_runtime.doctor.census",
    "_census_join_workspace": "agent_runtime.doctor.census",
    "_census_live_actor_bindings": "agent_runtime.doctor.census",
    "_check_gateway_launcher_interpreter": "agent_runtime.doctor.doctor_extensions",
    "_duplicate_placement_reason": "agent_runtime.doctor.census",
    "_persona_binding_report": "agent_runtime.doctor.probes",
    "_root_config_misplacement_report": "agent_runtime.doctor.probes",
    "CENSUS_REMEDIATION": "agent_runtime.doctor.census",
    "check_gateway_launcher": "agent_runtime.doctor.doctor_extensions",
    "doctor_detail_sources": "agent_runtime.doctor.run",
    "DoctorSection": "agent_runtime.doctor.model",
    "HEALTH_DEFECT": "agent_runtime.doctor.model",
    "HEALTH_NOTICE": "agent_runtime.doctor.model",
    "HEALTH_OK": "agent_runtime.doctor.model",
    "HEALTH_UNKNOWN": "agent_runtime.doctor.model",
    "ORPHAN_ACTOR_INSTANCE_UNKNOWN": "agent_runtime.doctor.census",
    "run_harness_doctor": "agent_runtime.doctor.run",
}

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
