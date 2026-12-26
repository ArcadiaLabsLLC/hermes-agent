"""A phone's own agents, workspaces and skills, packed for the copy on its owner's computer and taken back on a new one.

The old phone is made once for the file; each test takes its packed files to a new home of its own."""

from __future__ import annotations

import json
import shutil
from dataclasses import replace

import pytest

from agent_runtime.agent_lifecycle import delete_agent_copy, perform_agent_create, place_agent_seat
from agent_runtime.agents import (
    AgentStore, PersonaInstanceStore, persona_instance_path, ensure_persisted_personas)
from agent_runtime.install_roots import ensure_install_identity, get_shared_skills_dir, roots
from agent_runtime.office import OfficeStore, office_actor_path
from agent_runtime.phone_copies import agents as copies
from agent_runtime.phone_copies.pieces import PhoneCopyRefused
from agent_runtime.realm_families import retire_replica
from agent_runtime.realm_kit import level_path
from agent_runtime.store import RealmStore, WorkspaceStore
from hermes_cli.profiles import get_profile_dir
from tests.serve_authority import authorized_verb
from tools.skill_manager_tool import skill_manage

create = authorized_verb(perform_agent_create, "runtime.agent.create")
LEVEL = '{"map":"","sceneId":"ws-%s","version":7}'
SKILL = "---\nname: map-reader\ndescription: reads maps\n---\nBody\n"


def _use(monkeypatch, home):
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(home / "agent-runtime"))


def _start():
    """What a phone's first start makes: the shipped agents and the Default workspace."""
    from hermes_cli.harness_parts.init_commands import init_harness_store

    ensure_install_identity(roots.store_root())
    init_harness_store()


@pytest.fixture(scope="module")
def old_phone(tmp_path_factory):
    """``(its home, its packed files, what was left out, the ids)``."""

    home = tmp_path_factory.mktemp("phones") / "old"
    with pytest.MonkeyPatch.context() as patch:
        _use(patch, home)
        _start()
        trips = WorkspaceStore().create(name="Trips", realm_id="realm_default")
        level_path(trips.id).parent.mkdir(parents=True, exist_ok=True)
        level_path(trips.id).write_text(LEVEL % trips.id)
        made = create({"persona_id": "base", "workspace_id": trips.id, "position": [3.5, -1.25], "idempotency_key": "k1",
                       "display_name": "Scout"})
        assert made.result, vars(made)
        made = made.result
        neko = place_agent_seat({"persona_id": "neko_supervisor", "workspace_id": "ws_default", "position": [1, 1],
                                 "idempotency_key": "k2"}).result
        second = place_agent_seat({"persona_id": made["persona_id"], "workspace_id": "ws_default", "position": [2, 2],
                                   "idempotency_key": "k3"}).result
        scout = get_profile_dir(made["profile_id"])
        (scout / "SOUL.md").write_text("You are Scout, edited.\n")
        (scout / "memories").mkdir(exist_ok=True)
        (scout / "memories" / "MEMORY.md").write_text(
            "Tony likes maps.\nOPENAI_API_KEY=sk-Zk39fjQpd83LmcXa92bTTq81Zk39\nGITHUB_TOKEN=ghp_Zk39fjQpd83LmcXa92bTTq81Zk39fjQpd8\n")
        (scout / "memories" / "USER.md").write_text("The person is Tony.\n")
        (scout / ".env").write_text("OPENAI_API_KEY=sk-Zk39fjQpd83LmcXa92bTTq81Zk39\n")
        (scout / "config.yaml").write_text("model:\n  default: claude-q\n  provider: anthropic\n  api_key: Zk39fjQpd83LmcXa92bTTq81\n")
        nekos = get_profile_dir("neko") / "memories"
        nekos.mkdir(exist_ok=True)
        (nekos / "MEMORY.md").write_text("Neko remembers the harbour.\n")
        skill = get_shared_skills_dir() / "map-reader"
        (skill / "scripts").mkdir(parents=True)
        (skill / "SKILL.md").write_text(SKILL)
        (skill / "scripts" / "sort.py").write_text("rows.sort(key=lambda row: row.name)\ntoken = os.environ['GITHUB_TOKEN']\n")
        (skill / "scripts" / "call.py").write_text("client = Client('sk-proj-" + "Zk39fjQpd83LmcXa92bTTq81Zk39" * 2 + "')\n")
        (skill / "notes.md").write_text("export AWS_SECRET_ACCESS_KEY=Zk39fjQpd83LmcXa92bTTq81Zk39\n")
        (skill / "scripts" / "push.sh").write_text("GITHUB_TOKEN=Zk39fjQpd83LmcXa92bTTq81Zk39 ./push\n")
        packed = copies.pack_agents()
        assert [file.data for file in copies.pack_agents().files] == [file.data for file in packed.files]
    ids = {"scout": made["persona_instance_id"], "persona": made["persona_id"], "neko": neko["persona_instance_id"],
           "trips": trips.id, "second": second["persona_instance_id"]}
    return home, {file.key: file.data for file in packed.files}, packed.left_out, ids


@pytest.fixture
def new_phone(tmp_path, monkeypatch, old_phone):
    _use(monkeypatch, tmp_path / "new")
    _start()
    return tmp_path / "new"


def _outcomes(files, **more):
    return {row.key: row.outcome for row in copies.take_back_agents(files, **more)}


def _home_of(persona_id):
    return get_profile_dir(AgentStore().get(persona_id).hermes_profile)


def test_a_new_phone_gets_its_agents_back(old_phone, new_phone, monkeypatch):
    """Mutation: note nothing in the journal before writing -> the next run calls the half-made agent another; red."""

    _home, files, _left_out, ids = old_phone
    make = copies.create_agent_profile

    def closed(*args, **kwargs):
        make(*args, **kwargs)
        raise KeyboardInterrupt

    with monkeypatch.context() as stopped:  # the app is closed when the agent has its profile and nothing else
        stopped.setattr(copies, "create_agent_profile", closed)
        with pytest.raises(KeyboardInterrupt):
            copies.take_back_agents(files)
    assert ids["scout"] not in {row.id for row in PersonaInstanceStore().list_all()}
    said = _outcomes(files)
    assert said.pop("workspace:ws_default") == said.pop("agent:template:base") == "already_here"
    assert set(said.values()) <= {"restored", "already_here"} and said[f"agent:{ids['scout']}"] == "restored"

    row, home = PersonaInstanceStore().get(ids["scout"]), _home_of(ids["persona"])
    assert (row.persona_id, row.display_name, row.workspace_id, row.realm_id) == (
        ids["persona"], "Scout", ids["trips"], "realm_default")
    assert (home / "SOUL.md").read_text() == "You are Scout, edited.\n"
    assert (home / "memories" / "USER.md").read_text() == "The person is Tony.\n"
    assert "Tony likes maps." in (home / "memories" / "MEMORY.md").read_text()
    assert "claude-q" in (home / "config.yaml").read_text()
    assert OfficeStore().get_actor(ids["trips"], ids["scout"]).items[0].position == [3.5, -1.25]
    assert level_path(ids["trips"]).read_text() == LEVEL % ids["trips"]
    assert (get_profile_dir("neko") / "memories" / "MEMORY.md").read_text() == "Neko remembers the harbour.\n"
    assert (get_shared_skills_dir() / "map-reader" / "SKILL.md").read_text() == SKILL
    assert copies.default_chats(files)[ids["scout"]].startswith(f"persona_chat_{ids['scout']}_")

    assert set(_outcomes(files).values()) == {"already_here"}
    assert {row.id for row in PersonaInstanceStore().list_all()} == {ids["scout"], ids["second"], ids["neko"]}
    # An agent of the person's own, as before: it can be deleted.
    assert delete_agent_copy(ids["persona"], requested_by="operator")["profile_kept"] is None


def test_a_copy_beside_is_made_once(old_phone, new_phone):
    """The agent, workspace and skill that are here stay as they are; the copy's stands beside them, once."""

    _home, files, _left_out, ids = old_phone
    copies.take_back_agents(files)
    memory = _home_of(ids["persona"]) / "memories" / "MEMORY.md"
    memory.write_text("New words.\n")
    WorkspaceStore().rename(ids["trips"], "Trips of mine")
    skill = get_shared_skills_dir() / "map-reader" / "SKILL.md"
    skill.write_text(SKILL + "more\n")
    # The words are the agent's, not the seat's: its second seat differs too, but is not asked for beside.
    second = {f"agent:{ids['second']}"}
    keys = {f"agent:{ids['scout']}", f"workspace:{ids['trips']}", "skill:map-reader"}

    assert {key for key, outcome in _outcomes(files).items() if outcome == "differs_here"} == keys | second
    for _again in range(2):
        said = _outcomes(files, beside=keys)
        assert {key for key, outcome in said.items() if outcome == "beside"} == keys
        spaces = WorkspaceStore()  # what the person then does with the copy is left alone too
        copied, = [space for space in spaces.list_all() if space.name == "Trips (copy)"]
        assert copied.agent_ids == (["base"] if _again else copied.agent_ids)
        spaces.save(replace(copied, agent_ids=["base"]))
    assert memory.read_text() == "New words.\n" and skill.read_text() == SKILL + "more\n"
    assert WorkspaceStore().get(ids["trips"]).name == "Trips of mine"
    copy, = [row for row in PersonaInstanceStore().list_all() if row.id not in (ids["scout"], ids["second"], ids["neko"])]
    assert copy.persona_id != ids["persona"] and copy.display_name == "Scout (copy)"
    assert "Tony likes maps." in (_home_of(copy.persona_id) / "memories" / "MEMORY.md").read_text()
    assert sorted(space.name for space in WorkspaceStore().list_all()) == ["Default", "Trips (copy)", "Trips of mine"]
    assert len([path for path in get_shared_skills_dir().iterdir() if path.name.startswith("map-reader")]) == 2


def test_a_shipped_agents_other_memory_is_kept_and_said(old_phone, new_phone):
    """Its seat comes back, so its chats have their agent; the words it has here stay, the old ones can come beside."""

    _home, files, _left_out, ids = old_phone
    key = f"agent:{ids['neko']}"
    memory = get_profile_dir("neko") / "memories" / "MEMORY.md"
    memory.parent.mkdir(exist_ok=True)
    memory.write_text("Words of the new phone.\n")
    assert _outcomes({key: files[key]}) == {key: "differs_here"}
    assert memory.read_text() == "Words of the new phone.\n"
    assert PersonaInstanceStore().get(ids["neko"]).persona_id == "neko_supervisor"
    assert _outcomes({key: files[key]}, beside=[key]) == {key: "beside"}
    copy, = [row for row in PersonaInstanceStore().list_all() if row.id != ids["neko"]]
    assert (_home_of(copy.persona_id) / "memories" / "MEMORY.md").read_text() == "Neko remembers the harbour.\n"


def test_a_deleted_agent_stays_deleted(old_phone, new_phone):
    """Only a delete somebody made here counts: what a realm took away, and what is just missing, is no delete."""

    _home, files, _left_out, ids = old_phone
    copies.take_back_agents(files)
    delete_agent_copy(ids["persona"], requested_by="operator")
    gone = {f"agent:{ids['scout']}", f"agent:template:{ids['persona']}"}
    assert gone <= copies.deleted_agents()
    assert _outcomes(files)[f"agent:{ids['scout']}"] == "deleted_here"
    assert ids["persona"] not in {persona.id for persona in ensure_persisted_personas()}
    retire_replica(PersonaInstanceStore(), ids["neko"])
    # A skill: the skills tool wrote down which one it deleted; one it only edited, and that is lost, is no delete.
    old = get_shared_skills_dir() / "old-notes"
    old.mkdir()
    (old / "SKILL.md").write_text(SKILL.replace("map-reader", "old-notes"))
    for call in ({"action": "patch", "name": "map-reader", "old_string": "Body", "new_string": "Words"},
                 {"action": "delete", "name": "old-notes"}):
        assert json.loads(skill_manage(**call))["success"], call
    shutil.rmtree(get_shared_skills_dir() / "map-reader")
    gone = copies.deleted_agents()
    assert "skill:old-notes" in gone and not {f"agent:{ids['neko']}", "skill:map-reader"} & gone


def test_keys_never_leave_the_phone(old_phone):
    _home, files, left_out, ids = old_phone
    assert not [key for key, data in files.items() for secret in (b"Zk39fjQpd83", b"api_key") if secret in data]
    assert {(row.title, row.part, row.why) for row in left_out} == {
        ("Scout", "memories/MEMORY.md", "key_blanked"), ("map-reader", "scripts/push.sh", "secret_file"),
        ("map-reader", "scripts/call.py", "secret_file"), ("map-reader", "notes.md", "key_blanked")}
    assert b"Tony likes maps." in files[f"agent:{ids['scout']}"]
    assert b"key=lambda row" in files["skill:map-reader"]


def test_a_hostile_file_writes_nothing(old_phone, new_phone):
    """The files come from another computer: nothing in one reaches outside what it is, or a server's workspace."""

    _home, files, _left_out, ids = old_phone
    team = RealmStore().create(name="Team", server_id="srv", realm_id="realm_team")
    shared = WorkspaceStore().create(name="Shared", realm_id=team.id, workspace_id="ws_shared")
    key = f"agent:{ids['scout']}"

    def changed(which, change):
        document = json.loads(files[which])
        change(document)
        return json.dumps(document).encode()

    def named(path):
        return lambda document: document["files"].update({path: {"text": "x"}})

    before = sorted(new_phone.rglob("*"))
    for which, change in [
        ("skill:map-reader", named("../../escaped.md")), ("skill:map-reader", named(".hidden/x")),
        (key, named("../escaped.md")), (key, named("config.yaml")), (key, named(".env")), (key, named("skills/../../x.md")),
        (key, lambda document: document["definition"].update(hermes_profile="../neko")),
        (key, lambda document: document["seat"]["row"].update(runtime_root="/tmp")),
        (f"workspace:{ids['trips']}", lambda document: document["maps"].update({"../m": '{"version":1,"name":"m"}'})),
        (f"workspace:{ids['trips']}", lambda document: document.update(level="no level")),
    ]:
        assert _outcomes({which: changed(which, change)}) == {which: "damaged"}
    bad = "agent:personainst_x/../../y_agent_1"
    assert _outcomes({bad: changed(key, lambda document: document["seat"]["row"].update(id=bad[6:])), "nonsense": b"{"}) == {
        bad: "damaged", "nonsense": "damaged"}
    assert [path for path in sorted(new_phone.rglob("*")) if path not in before and path.suffix != ".lock" and path.is_file()] == []

    # The good ones beside a bad one still come back, and one that names a server's workspace stands in Default.
    into = changed(key, lambda document: document["seat"]["row"].update(workspace_id=shared.id, realm_id=team.id))
    assert _outcomes({key: into, "skill:x": b"[]"}) == {key: "restored", "skill:x": "damaged"}
    row = PersonaInstanceStore().get(ids["scout"])
    assert (row.workspace_id, row.realm_id) == ("ws_default", "realm_default")


@pytest.mark.parametrize("broken", ["agent", "desk", "template"])
def test_a_damaged_store_is_never_packed(old_phone, tmp_path, monkeypatch, broken):
    """A record that does not read is not an agent that is gone; neither the pack nor the deletes answer over it."""

    home, _files, _left_out, ids = old_phone
    shutil.copytree(home, tmp_path / "broken")
    _use(monkeypatch, tmp_path / "broken")
    path = {"agent": persona_instance_path(ids["scout"]), "desk": office_actor_path(ids["trips"], ids["scout"]),
            "template": roots.store_root() / "agents" / f"{ids['persona']}.json"}[broken]
    assert path.is_file()
    path.write_text("{broken")
    for ask in (copies.pack_agents, copies.deleted_agents):
        with pytest.raises(PhoneCopyRefused) as refused:
            ask()
        assert refused.value.reason == "store_damaged" and str(tmp_path) not in str(refused.value)
