"""The persona spellings ``available_persona_summary`` may advertise.

The summary mints one row per profile template with
``persona_id = "profile_<name>"``, and the launcher's Presets lane carries that
id verbatim into ``runtime.agent.create``. But ``profile_<name>`` is not
uniformly accepted: ``agent_create.accepted_persona_spellings`` — the ONE
authority for "how may an operator name this row" — withholds it for a profile
that two personas declare, because the resolver names no persona for an
ambiguously-owned profile.

So each row carries ``persona_spellings``: the spellings ``--persona`` actually
accepts, routed through that authority rather than re-derived here.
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


def test_an_ambiguously_owned_profile_withholds_the_profile_spelling(monkeypatch):
    """Two personas declare one profile_ ``profile_<name>`` parses but inherits
    nothing, so it is NOT among the spellings the row advertises. The owner ids
    are, because each of them names the agent it actually mints."""
    rows = _rows(
        monkeypatch,
        [_Template("shared")],
        [_Agent("alice", "shared"), _Agent("bob", "shared")],
    )

    row = rows["profile_shared"]
    assert "profile_shared" not in row["persona_spellings"]
    assert row["persona_spellings"] == ["alice", "bob"]


def test_a_uniquely_owned_profile_advertises_both_spellings(monkeypatch):
    """One owner: the bare id and the profile spelling both resolve to the same
    persona's defaults, and the bare id comes first (the authority's order)."""
    rows = _rows(monkeypatch, [_Template("solo")], [_Agent("alice", "solo")])

    assert rows["profile_solo"]["persona_spellings"] == ["alice", "profile_solo"]


def test_a_profile_no_stored_persona_owns_is_not_offered_as_a_template(monkeypatch):
    """Only a stored persona is placed, so a profile no persona owns has nothing to
    place and is no row (profile discovery stores its ``profile_<name>`` owner)."""
    rows = _rows(monkeypatch, [_Template("orphan"), _Template("solo")], [_Agent("alice", "solo")])

    assert list(rows) == ["profile_solo"]


def test_the_backing_persona_is_named_only_when_ownership_is_unique(monkeypatch):
    """``backs_persona_id`` answers "which persona's defaults does this row
    place"; for two owners there is no such persona, and naming an arbitrary
    one of them is the same silent lie the spellings list exists to stop."""
    rows = _rows(
        monkeypatch,
        [_Template("shared"), _Template("solo")],
        [_Agent("alice", "shared"), _Agent("bob", "shared"), _Agent("carol", "solo")],
    )

    assert "backs_persona_id" not in rows["profile_shared"]
    assert rows["profile_solo"]["backs_persona_id"] == "carol"
