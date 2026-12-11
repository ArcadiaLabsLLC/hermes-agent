"""Skills for every agent: finding, installing, searching and keeping them fresh, a workspace's and a realm's
skills, and the background review's skill changes held until you approve them.

The door of the fork feature ``skills``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. Its modules, by part:

Installed skills
- ``install``: installs the shipped harness skills into the shared skills folder and checks the copy.
- ``inventory``: the typed snapshot of the shared skills substrate the Skills console reads.
- ``inspection``: read-only skill facts; the tool owner supplies discovery and resolution.
- ``search``: compact skill search over installed skills and the hub.
- ``external_links``: links the shared canonical skills into external agent harnesses.
- ``view_result``: the ``skill_view`` result, applied through upstream's ``transform_tool_result`` hook.

Resolution and freshness
- ``resolution``: which file backs a skill name (a duplicate is a collision, never a winner), and the preloads.
- ``pointers``: which folder a skill pointer (``local/<skill>``, ``realm/<realm>/<skill>``) names, and its skill there.
- ``root_registry``: one skill root's manifests and aliases, kept per root and rebuilt when its markdown changes.
- ``policy``: a root's provenance and whether a skill may load on this turn's surface and mode.
- ``content_hash``: the one content hash of a skill package, and the files it covers.
- ``frontmatter``: a manifest's parsed frontmatter, memoized by mtime and kept across processes, and a request's
  one coherent read per manifest.
- ``scan``: one directory listing with its stats, and a path's resolved form.
- ``root_freshness``: a warm chat turn reads its skill roots from the process registry and re-walks them.
- ``freshness``: whether a skill's live copy is older than the source that ships it.
- ``activity``: evidence of skill loads, never a claim about the model's reasoning.
- ``queued``: skills queued for an agent's next turn.

Realms and workspaces
- ``workspace``: a workspace's own skills; adding one also puts it in the workspace's realm.
- ``realm_grant``: the realm's skills as a grant its agents may use, read at turn time, and the one
  write that gives an agent a skill from its realm (fetching the realm's copy when it is missing).
- ``refusals``: the refusal both writes raise and its reasons.
- ``sync``: the SKILL family's half of the three-way realm-sync model.
- ``promotion``: the realm skill inbox and hash-guarded promotion.
- ``publishability``: whether a resolvable skill can reach a realm and may be promoted.

Background review
- ``review_prompts``: the harness agents' background skill-review prompts.
- ``review_gate``: the background review never writes a shared skill directly.
- ``review_pending``: the owner's door onto staged skill writes across the namespace's profiles.
- ``review_changes``: which chat and turn a background-review skill change came from, and a skill's history.

The surface is served lazily (PEP 562, ``lazy_door``): upstream's ``agent.prompt_builder`` and
``tools.skills_tool`` import this door while the modules here import upstream code, so eager submodule
imports would close an import cycle, and most importers need one module of the twenty-five.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "activity": "agent_runtime.skills.activity",
    "add_workspace_skill": "agent_runtime.skills.workspace",
    "agent_realm_id": "agent_runtime.skills.realm_grant",
    "agent_skill_grant": "agent_runtime.skills.realm_grant",
    "approve_staged": "agent_runtime.skills.review_pending",
    "archive_package": "agent_runtime.skills.promotion",
    "arm_review_prompts": "agent_runtime.skills.review_prompts",
    "BASELINE_ADVANCING_BUCKETS": "agent_runtime.skills.sync",
    "BUCKET_ADOPTED": "agent_runtime.skills.sync",
    "BUCKET_CONVERGED": "agent_runtime.skills.sync",
    "BUCKET_HELD": "agent_runtime.skills.sync",
    "BUCKET_KEPT_LOCAL": "agent_runtime.skills.sync",
    "BUCKET_UPDATED": "agent_runtime.skills.sync",
    "build_publishability_rows": "agent_runtime.skills.publishability",
    "build_shared_catalog": "agent_runtime.skills.inventory",
    "build_skills_inventory": "agent_runtime.skills.inventory",
    "cached_skill_frontmatter": "agent_runtime.skills.frontmatter",
    "classify_inbox_package": "agent_runtime.skills.sync",
    "classify_promotion": "agent_runtime.skills.promotion",
    "consume_skills_for_next_turn": "agent_runtime.skills.queued",
    "current_skill_runtime_context": "agent_runtime.skills.policy",
    "execute_promotion": "agent_runtime.skills.promotion",
    "external_links": "agent_runtime.skills.external_links",
    "fold_review_timing": "agent_runtime.skills.review_prompts:on_post_tool_call",
    "format_report": "agent_runtime.skills.external_links",
    "give_agent_realm_skill": "agent_runtime.skills.realm_grant",
    "harness_required_skills_for_persona": "agent_runtime.skills.install",
    "harness_skill_destination": "agent_runtime.skills.install",
    "harness_skill_hash_absences": "agent_runtime.skills.install",
    "harness_skill_hash_mismatches": "agent_runtime.skills.install",
    "harness_skill_hash_states": "agent_runtime.skills.install",
    "harness_skill_size_overages": "agent_runtime.skills.install",
    "harness_skill_size_states": "agent_runtime.skills.install",
    "harness_skill_source": "agent_runtime.skills.install",
    "harness_skill_source_root": "agent_runtime.skills.install",
    "HARNESS_SKILLS": "agent_runtime.skills.install",
    "HarnessSkillInstallDiverged": "agent_runtime.skills.install",
    "inspection": "agent_runtime.skills.inspection",
    "install": "agent_runtime.skills.install",
    "install_and_verify_harness_skill": "agent_runtime.skills.install",
    "install_harness_skill": "agent_runtime.skills.install",
    "install_harness_skills": "agent_runtime.skills.install",
    "install_harness_skills_for_personas": "agent_runtime.skills.install",
    "installed_harness_skill_hash": "agent_runtime.skills.install",
    "inventory": "agent_runtime.skills.inventory",
    "is_shipped_harness_skill_copy": "agent_runtime.skills.install",
    "iter_skill_packages": "agent_runtime.skills.promotion",
    "link_shared_skills_into_external_harnesses": "agent_runtime.skills.external_links",
    "LinkReport": "agent_runtime.skills.external_links",
    "list_changes": "agent_runtime.skills.review_changes",
    "list_inbox_packages": "agent_runtime.skills.promotion",
    "list_staged": "agent_runtime.skills.review_pending",
    "MAX_DOCUMENT_BYTES": "agent_runtime.skills.inspection",
    "pending_skills_for_next_turn": "agent_runtime.skills.queued",
    "promotion_refusal": "agent_runtime.skills.publishability",
    "PromotionPlan": "agent_runtime.skills.promotion",
    "PromotionResult": "agent_runtime.skills.promotion",
    "provenance_root": "agent_runtime.skills.promotion",
    "publishability": "agent_runtime.skills.publishability",
    "queue_after_request_sent": "agent_runtime.skills.root_freshness",
    "queue_skills_for_next_turn": "agent_runtime.skills.queued",
    "read_skill_baseline": "agent_runtime.skills.sync",
    "realm_inbox_dir": "agent_runtime.skills.promotion",
    "realm_inbox_root": "agent_runtime.skills.promotion",
    "realm_skill_grant": "agent_runtime.skills.realm_grant",
    "RealmSkillGiven": "agent_runtime.skills.realm_grant",
    "REASON_EXTERNAL_DIR_ONLY": "agent_runtime.skills.publishability",
    "REASON_PROFILE_LOCAL_ONLY": "agent_runtime.skills.publishability",
    "REASON_SHARED_ROOT": "agent_runtime.skills.publishability",
    "REASON_UNKNOWN_ROOT": "agent_runtime.skills.publishability",
    "record_converged_skill_baselines": "agent_runtime.skills.sync",
    "record_review_skill_change": "agent_runtime.skills.review_changes:on_post_tool_call",
    "reject_staged": "agent_runtime.skills.review_pending",
    "remove_workspace_skill": "agent_runtime.skills.workspace",
    "REPLACED_ARCHIVE_DIR_NAME": "agent_runtime.skills.install",
    "required_preload_skill_ids": "agent_runtime.skills.resolution",
    "resolution": "agent_runtime.skills.resolution",
    "resolve_held_skill": "agent_runtime.skills.sync",
    "resolve_skill": "agent_runtime.skills.resolution",
    "resolve_skill_pointer": "agent_runtime.skills.pointers",
    "resolve_skill_runtime_defaults": "agent_runtime.skills.policy",
    "resolve_skills": "agent_runtime.skills.resolution",
    "revalidate_served_roots": "agent_runtime.skills.root_freshness",
    "REVALIDATE_THREAD_NAME": "agent_runtime.skills.root_freshness",
    "review_changes": "agent_runtime.skills.review_changes",
    "review_prompts": "agent_runtime.skills.review_prompts",
    "review_shared_skill_write": "agent_runtime.skills.review_gate",
    "root_freshness": "agent_runtime.skills.root_freshness",
    "shared_skill_names": "agent_runtime.skills.external_links",
    "skill_baseline_key": "agent_runtime.skills.sync",
    "skill_frontmatter_runtime_compatibility": "agent_runtime.skills.policy",
    "SKILL_HASH_MATCHES": "agent_runtime.skills.install",
    "SKILL_HASH_MISMATCH": "agent_runtime.skills.install",
    "SKILL_HASH_NO_SOURCE": "agent_runtime.skills.install",
    "SKILL_HASH_NOT_INSTALLED": "agent_runtime.skills.install",
    "skill_inspection_reader": "agent_runtime.skills.inspection",
    "SKILL_KEY_PREFIX": "agent_runtime.skills.sync",
    "skill_load_evidence": "agent_runtime.skills.activity",
    "skill_load_history": "agent_runtime.skills.activity",
    "skill_manifest_compatibility": "agent_runtime.skills.policy",
    "skill_package_content_hash": "agent_runtime.skills.content_hash",
    "skill_package_sync_hash": "agent_runtime.skills.promotion",
    "skill_pointer_folder": "agent_runtime.skills.pointers",
    "skill_root_manifests": "agent_runtime.skills.root_registry",
    "skill_root_registry_scope": "agent_runtime.skills.root_registry",
    "skill_runtime_compatibility": "agent_runtime.skills.policy",
    "skill_runtime_scope": "agent_runtime.skills.policy",
    "skill_runtime_snapshot_metadata": "agent_runtime.skills.policy",
    "skill_search": "agent_runtime.skills.search",
    "skill_search_roots": "agent_runtime.skills.resolution",
    "SKILL_SIZE_CEILINGS": "agent_runtime.skills.install",
    "SKILL_SIZE_NO_CEILING": "agent_runtime.skills.install",
    "skill_version": "agent_runtime.skills.freshness",
    "SkillGrantReason": "agent_runtime.skills.refusals",
    "SkillGrantRefused": "agent_runtime.skills.refusals",
    "SkillInspectionError": "agent_runtime.skills.inspection",
    "SkillInstallResult": "agent_runtime.skills.install",
    "SkillPendingError": "agent_runtime.skills.review_pending",
    "SkillPendingRefusal": "agent_runtime.skills.review_pending",
    "SkillPreparationEpoch": "agent_runtime.skills.frontmatter",
    "SkillResolutionCandidate": "agent_runtime.skills.resolution",
    "SkillResolveError": "agent_runtime.skills.sync",
    "split_skill_baseline_key": "agent_runtime.skills.sync",
    "stale_skill": "agent_runtime.skills.freshness",
    "stale_skills": "agent_runtime.skills.freshness",
    "sync_harness_skills": "agent_runtime.skills.install",
    "transform_skill_view_result": "agent_runtime.skills.view_result",
    "TurnRootRegistries": "agent_runtime.skills.root_freshness",
    "update_skill_baseline_after_publish": "agent_runtime.skills.sync",
    "workspace_skills": "agent_runtime.skills.workspace",
    "WorkspaceSkills": "agent_runtime.skills.workspace",
    "write_skill_baseline": "agent_runtime.skills.sync",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
