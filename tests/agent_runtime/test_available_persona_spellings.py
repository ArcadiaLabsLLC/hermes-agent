"""The template rows ``available_persona_summary`` offers, each named by its persona's own id.

The launcher's Presets lane carries a row's ``persona_id`` verbatim into
``runtime.agent.create``, and a persona is named by its own id only, never by its
profile: so a row is one stored persona that owns a profile template.
"""

from agent_runtime.agents.identity.persona_templates import rows as template_rows


class _Template:
    def __init__(self, name, description=""):
        self.name = name
        self.description = description


class _Agent:
    def __init__(self, persona_id, profile):
        self.id = persona_id
        self.hermes_profile = profile


def _rows(monkeypatch, templates, agents):
    monkeypatch.setattr(
        template_rows, "available_profile_templates", lambda: list(templates)
    )
    return {row["persona_id"]: row for row in template_rows.available_persona_summary(agents)}


def test_a_template_row_names_its_persona_by_its_own_id(monkeypatch):
    """A profile two personas own is two rows, each its owner's id; ``profile_<name>`` is no row."""
    rows = _rows(
        monkeypatch,
        [_Template("neko"), _Template("shared")],
        [_Agent("neko_supervisor", "neko"), _Agent("alice", "shared"), _Agent("bob", "shared")],
    )

    assert sorted(rows) == ["alice", "bob", "neko_supervisor"]
    assert rows["neko_supervisor"]["hermes_profile"] == "neko"


def test_a_profile_no_stored_persona_owns_is_not_offered_as_a_template(monkeypatch):
    """Only a stored persona is placed, so a profile no persona owns has nothing to
    place and is no row (profile discovery stores its ``profile_<name>`` owner)."""
    rows = _rows(monkeypatch, [_Template("orphan"), _Template("solo")], [_Agent("alice", "solo")])

    assert list(rows) == ["alice"]
