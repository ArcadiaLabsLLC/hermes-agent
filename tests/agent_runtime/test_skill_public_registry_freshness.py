from agent_runtime.skills import resolve_skill, skill_root_manifests
from agent_runtime.chat_tools.chat_lane_skill_index import compact_skill_categories


def test_public_manifests_preserve_resolver_aliases_and_category_scope(tmp_path):
    root = tmp_path / "skills"
    directory = root / "group" / "directory-name"
    directory.mkdir(parents=True)
    manifest = directory / "SKILL.md"
    manifest.write_text("---\nname: public-alias\ndescription: first\n---\nBody", encoding="utf-8")
    entries = skill_root_manifests(root)
    entry = next(item for item in entries if item.manifest == manifest)
    assert "public-alias" in entry.aliases
    assert resolve_skill("public-alias", roots=[root]).candidate.skill_md == entry.manifest
    assert compact_skill_categories(["public-alias"], roots=[root]) == frozenset()
    assert compact_skill_categories([], roots=[root]) == frozenset({"group"})
