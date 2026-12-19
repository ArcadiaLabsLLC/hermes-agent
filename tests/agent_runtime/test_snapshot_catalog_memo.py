"""Snapshot catalog TTL memos (Stage 14 slice 1).

One snapshot core measured 2026-07-09: ~963 YAML parses, 15 identical
installed-skill catalog walks (one per persona chat session) and a full
profile-template re-parse — ~1.5s of a ~4s build, re-paid on EVERY event
delta because serve rebuilds a full core per delta. The skill catalog memo
collapses that walk to once per TTL window; it is an observability row, never
authority, and keys on the fetcher's IDENTITY as well as the TTL, so a
monkeypatch (tests) or hot reload invalidates instantly. The profile templates
need no memo since their read stopped parsing each profile's config (its
per-profile meta read is mtime-cached upstream).
"""

from agent_runtime import prompt_observability as po
from agent_runtime.agents.identity.persona_templates import rows as template_rows
from tools import skills_tool


def test_skill_catalog_memo_collapses_repeat_walks(monkeypatch):
    calls: list[int] = []

    def fake_walk(**_kwargs):
        calls.append(1)
        return [{"name": "alpha", "description": "demo", "category": "skills"}]

    monkeypatch.setattr(skills_tool, "find_all_skills", fake_walk)

    first = po.skills_context.available_skills_context()
    second = po.skills_context.available_skills_context()

    assert len(calls) == 1
    assert first == second
    assert first and first[0]["name"] == "alpha"


def test_skill_catalog_memo_invalidates_when_walker_is_swapped(monkeypatch):
    """Identity keying: replacing the walker (monkeypatch, hot reload) must
    bypass the memo instantly — a warm memo never masks the swap."""
    monkeypatch.setattr(skills_tool, "find_all_skills", lambda **_: [
        {"name": "alpha", "description": "", "category": "skills"},
    ])
    assert [row["name"] for row in po.skills_context.available_skills_context()] == ["alpha"]

    monkeypatch.setattr(skills_tool, "find_all_skills", lambda **_: [
        {"name": "beta", "description": "", "category": "skills"},
    ])
    assert [row["name"] for row in po.skills_context.available_skills_context()] == ["beta"]


def test_skill_catalog_memo_expires_after_ttl(monkeypatch):
    """Past the TTL the read answers with the rows it has and the walk that
    replaces them runs off the reader's thread (h-turn1-again)."""

    calls: list[int] = []

    def fake_walk(**_kwargs):
        calls.append(1)
        return [{"name": f"skill-{len(calls)}", "description": "", "category": "skills"}]

    monkeypatch.setattr(skills_tool, "find_all_skills", fake_walk)
    monkeypatch.setattr(po.skills_resolver, "_SKILL_CATALOG_TTL_SECONDS", 0.0)

    first = po.skills_context.available_skills_context()
    second = po.skills_context.available_skills_context()
    refresh = po.skills_resolver._skill_catalog_memo["refresh"]
    if refresh is not None:
        refresh.join(5)

    assert [row["name"] for row in first] == [row["name"] for row in second] == ["skill-1"]
    assert len(calls) == 2
    monkeypatch.setattr(po.skills_resolver, "_SKILL_CATALOG_TTL_SECONDS", 60.0)
    assert [row["name"] for row in po.skills_context.available_skills_context()] == ["skill-2"]


def test_skill_catalog_memo_caches_empty_catalog(monkeypatch):
    """An empty catalog is a valid answer — it must be memoized too, not
    re-walked every call (the no-skills install case)."""
    calls: list[int] = []

    def fake_walk(**_kwargs):
        calls.append(1)
        return []

    monkeypatch.setattr(skills_tool, "find_all_skills", fake_walk)

    po.skills_context.available_skills_context()
    po.skills_context.available_skills_context()

    assert len(calls) == 1


def test_skill_observability_resolver_is_linear_across_production_shaped_roster(
    monkeypatch, tmp_path
):
    """Eight personas × sixty assigned skills must still perform one registry
    walk and one package hash per skill, not 480 exhaustive walks/hashes.

    This is a deterministic complexity gate for the live 2026-07-22 regression;
    it avoids a flaky wall-clock assertion while pinning the operation count that
    made a snapshot exceed the Launcher's 30-second liveness budget.
    """

    from types import SimpleNamespace

    from agent import skill_utils
    from agent_runtime.skills import resolution as skill_resolution
    from agent_runtime.skills import content_hash

    root = tmp_path / "shared"
    names = [f"skill-{index}" for index in range(60)]
    for name in names:
        manifest = root / name / "SKILL.md"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(
            f"---\nname: {name}\nmetadata:\n  hermes:\n"
            "    surfaces: [mission_chat]\n    modes: [standard]\n---\nbody\n",
            encoding="utf-8",
        )

    monkeypatch.setattr(skill_utils, "get_all_skills_dirs", lambda: [root])
    monkeypatch.setattr("agent_runtime.install_roots.get_shared_skills_dir", lambda: root)
    real_resolve_skills = skill_resolution.resolve_skills
    real_content_hash = content_hash.skill_package_content_hash
    resolve_calls = 0
    hash_calls = 0

    from agent_runtime.skills import root_registry

    root_registry.reset_skill_root_walks_for_tests()

    def counting_resolve(identifiers, *, roots=None, **kwargs):
        nonlocal resolve_calls
        resolve_calls += 1
        return real_resolve_skills(identifiers, roots=roots, **kwargs)

    def counting_hash(skill_dir, skill_md):
        nonlocal hash_calls
        hash_calls += 1
        return real_content_hash(skill_dir, skill_md)

    monkeypatch.setattr(skill_resolution, "resolve_skills", counting_resolve)
    monkeypatch.setattr(content_hash, "skill_package_content_hash", counting_hash)

    resolver = po._SkillObservabilityResolver()
    for index in range(8):
        rows = po.skills_resolver._accessible_skills_context(
            SimpleNamespace(
                id=f"persona-{index}",
                hermes_profile="base",
                skills=[f"local/{name}" for name in names],
            ),
            "base",
            skill_resolver=resolver,
        )
        assert len(rows) == 60

    # Pointers resolve each in its own folder (resolve_skill_pointer), so the physical walks are the witness.
    assert root_registry.skill_root_walks_this_thread() == 1
    assert hash_calls == 60


def test_the_template_rows_read_the_profiles_as_they_are_now(monkeypatch):
    """No memo between the profile templates and their rows (the per-profile meta read is already
    mtime-cached upstream): a profile made a moment ago is listed by the next read, and a template
    read that fails yields no template rows instead of failing the read.

    KILLING MUTATION (seen red): keep the templates in a module memo -- the second read still lists
    ``alpha``."""

    class _Template:
        def __init__(self, name):
            self.name = name
            self.description = ""

    class _Owner:  # the stored profile_<name> row discovery saves for each profile
        def __init__(self, name):
            self.id, self.hermes_profile = f"profile_{name}", name

    def names() -> list[str]:
        owners = [_Owner("alpha"), _Owner("beta")]
        return [row["hermes_profile"] for row in template_rows.available_persona_summary(owners)]

    monkeypatch.setattr(template_rows, "available_profile_templates", lambda: [_Template("alpha")])
    assert names() == ["alpha"]
    monkeypatch.setattr(template_rows, "available_profile_templates", lambda: [_Template("beta")])
    assert names() == ["beta"]

    def broken():
        raise RuntimeError("profile store unavailable")

    monkeypatch.setattr(template_rows, "available_profile_templates", broken)
    assert names() == []
