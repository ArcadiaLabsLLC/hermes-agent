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

from agent_runtime.agents.identity.persona_templates import rows as template_rows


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
