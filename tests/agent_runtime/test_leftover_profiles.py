"""A Hermes profile is an agent only once a person picks it, and its agent leaves with it (owner 2026-12-31)."""
import pytest

from agent_runtime.agent_lifecycle import perform, perform_agent_create
from agent_runtime.agents import AgentStore, PersonaInstanceStore
from agent_runtime.install_roots import ensure_install_identity, roots
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.store import RealmStore
from hermes_cli import profiles
from tests.agent_runtime.persona_samples import save_discovered_profile_persona
from tests.agent_runtime.test_serve_rpc_agent_create import WORKSPACE, _actors, _instances, _seed_workspace

AGENT = "profile_old-helper"
PICK = {"persona_id": AGENT, "workspace_id": WORKSPACE, "placement_id": "old_map_agent_1", "display_name": "Helper",
        "idempotency_key": "pick"}


def _call(method, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


def _listed():
    return {row["persona_id"] for row in _call("runtime.persona.list")["result"]["agents"]}


def _offered():
    return [row["id"] for row in _call("runtime.agent.templates")["result"]["templates"]]


def _records():
    return {persona.id for persona in AgentStore().list_all()}


def _make(name):
    home = profiles.get_profile_dir(name)
    home.mkdir(parents=True)
    (home / "config.yaml").write_text("{}\n", encoding="utf-8")


@pytest.fixture(autouse=True)
def no_look_at_this_computers_processes(monkeypatch):
    """A real delete or rename, less its walk over every process of the computer (four seconds)."""
    monkeypatch.setattr(profiles, "_stop_profile_backends", lambda *_a: None)


@pytest.fixture
def old_profile():
    ensure_install_identity(roots.store_root())
    _seed_workspace()
    _make("old-helper")


@pytest.fixture
def its_agent(old_profile):
    save_discovered_profile_persona("old-helper")
    seat = _call("runtime.agent.place", **PICK)
    assert "result" in seat, seat


def test_an_old_profile_is_no_agent_and_is_offered_last_as_a_source(old_profile):
    save_discovered_profile_persona("mine", make_profile=True)
    for name in ("base", "neko", "gone"):  # two are the shipped agents', one is deleted
        _make(name)
    profiles.delete_profile("gone", yes=True)

    assert AGENT not in _listed() and not _call("runtime.agent.directory")["result"]["agents"]
    assert _records() == {"profile_mine"}
    assert _offered() == ["profile_mine", AGENT]


def test_picking_the_profile_makes_it_the_agent_once(old_profile):
    before = set(profiles.list_profile_names())

    made = _call("runtime.agent.create", **PICK)["result"]

    assert (made["persona_id"], made["profile_id"], made["display_name"]) == (AGENT, "old-helper", "Helper")
    # MUTATION: always run ``AgentCreate`` and a copy without the profile's memory is made here.
    assert set(profiles.list_profile_names()) == before
    assert AGENT in _listed() and len(_instances()) == len(_actors()) == 1
    assert _call("runtime.agent.create", **PICK)["result"]["idempotent_replay"]
    again = _call("runtime.agent.create", **{**PICK, "idempotency_key": "2", "placement_id": "b_map_agent_1",
                                             "display_name": "Second"})["result"]
    assert again["persona_id"] != AGENT, "an agent that exists is copied, as before"


def test_a_pick_cut_short_is_finished_by_the_same_press(old_profile, monkeypatch):
    def die(*_args, **_kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(perform, "add_instance", die)
        with pytest.raises(KeyboardInterrupt):
            _call("runtime.agent.create", **PICK)

    assert _call("runtime.agent.create", **PICK)["result"]["persona_id"] == AGENT
    assert _records() == {AGENT} and len(_instances()) == 1


def test_a_refused_pick_leaves_no_agent(old_profile):
    save_discovered_profile_persona("mine", make_profile=True)
    taken = _call("runtime.agent.create", **{**PICK, "display_name": "Mine"})["error"]["data"]
    assert (taken["reason"], taken["rolled_back"]) == ("agent_name_taken", True)
    assert perform_agent_create(PICK, authority=None).result is None
    assert _records() == {"profile_mine"} and not _instances()


def test_deleting_a_profile_takes_its_agent_and_its_copies_away(its_agent):
    profiles.delete_profile("old-helper", yes=True)

    assert AGENT not in _listed()
    assert not _records() and not _instances() and not _actors()
    assert list((roots.store_root() / "agents_archive").glob("*_delete/*/persona.json")), "archived, not erased"


def test_the_directory_new_chat_reads_drops_it_too(its_agent):
    profiles.delete_profile("old-helper", yes=True)

    assert not _call("runtime.agent.directory")["result"]["agents"]


@pytest.mark.parametrize("why", ["renamed", "answering", "held by a realm"])
def test_an_agent_that_must_stay_stays(its_agent, monkeypatch, why):
    if why == "answering":
        monkeypatch.setattr(PersonaInstanceStore, "turn_in_flight", staticmethod(lambda *_a, **_k: True))
    if why == "held by a realm":
        realm = RealmStore().create(name="Team")
        RealmStore().set_agent_selection(realm.id, mode="selected", selection=[AGENT])
    if why == "renamed":
        # MUTATION: count any record of the old name as a delete and this reddens.
        profiles.rename_profile("old-helper", "new-name")
    else:
        profiles.delete_profile("old-helper", yes=True)

    assert AGENT in _listed()
    assert len(_instances()) == 1
