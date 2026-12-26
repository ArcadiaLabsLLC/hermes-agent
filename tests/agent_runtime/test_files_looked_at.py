"""A person may say "I looked, this is no password or key" of a file that stopped a publish, a shared skill or a website:
for that file as it is, that realm and that place. Nobody else can say it, and the team's computers take the file too.

Every key here is made up.
"""

from __future__ import annotations

import json
import shutil

import pytest

from agent_runtime.install_roots import get_shared_skills_dir, roots
from agent_runtime.realm_git import file_mark, realm_skills_dir
from agent_runtime.realm_kit import RealmSyncError
from agent_runtime.realm_membership import RealmSyncCredential
from agent_runtime.realm_publishing import publish_folder
from agent_runtime.realm_families.profile_artifact_sync import read_remote_profile_files
from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.skills import resolve_skill_pointer
from agent_runtime.vocabulary import SkillPointer
from tests.agent_runtime.skills.test_realm_folder_share import _persona, _rpc, _skill
from tests.agent_runtime.test_keys_do_not_leave import KEYS, MADE, _pushed, _shared_realm
from tests.agent_runtime.test_realm_publishing import REALM, _payload, _site, asks, remote  # noqa: F401
from tests.agent_runtime.test_realm_sync import _git_in, _realm_with_remote, publish_shown

pytestmark = pytest.mark.usefixtures("isolate_agent_runtime_root")

STRICT = f"api_key = {MADE}"  # the shape a pull and a skill's loading ask for too


def _looked(realm_id: str, contents: dict, place: str = "realm") -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "l", "method": "runtime.realm.files.looked",
                                     "params": {"realm_id": realm_id, "place": place, "files": contents}})


def _refused(call) -> dict:
    with pytest.raises(RealmSyncError) as refused:
        call()
    assert refused.value.code == "sync_secret_excluded" and MADE not in str(refused.value) + json.dumps(refused.value.safe_details)
    return refused.value.safe_details["contents"]


def _forget(realm_id: str) -> None:
    """Another computer of the team: it has the realm's repository and nobody's word."""
    shutil.rmtree(roots.store_root() / "realm_sync_state" / f"{realm_id}.looked-at")


def test_a_file_looked_at_goes_out_until_it_changes(tmp_path):
    """MUTATION: leave ``tell_the_team`` out -> the team's computers refuse the file, red."""
    realm, _repo, home = _shared_realm(tmp_path)
    soul = home / "SOUL.md"
    soul.write_text(STRICT + "\n", encoding="utf-8")
    contents = _refused(lambda: publish_realm_sync(realm.id))
    assert list(contents) == ["store/profile_files/qa/SOUL.md"]
    assert _looked(realm.id, contents)["result"] == {"realm_id": realm.id, "looked_at": 1}

    assert publish_realm_sync(realm.id)["publication"] == "pushed" and MADE in _pushed(tmp_path)

    _forget(realm.id)
    assert pull_realm_sync(realm.id)["files_with_keys"] == []
    entries, refusals, *_rest = read_remote_profile_files(realm_skills_dir(realm).parent)
    assert list(entries) and not refusals  # each of the team's computers takes it
    soul.write_text(STRICT + "\nand another\n", encoding="utf-8")
    assert _refused(lambda: publish_realm_sync(realm.id)) != contents


def test_a_shared_skill_looked_at_is_loaded_by_the_team(tmp_path):
    """MUTATIONS: leave the realm out of ``package_admission_refusal`` -> refused for every agent, red; leave
    ``tell_the_team`` out -> refused on the team's computers, red."""
    realm, _repo = _realm_with_remote(tmp_path)
    (_skill(get_shared_skills_dir(), "review", "mine").parent / "notes.md").write_text(STRICT + "\n", encoding="utf-8")
    _persona(["local/review"])

    def share():
        return _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer="local/review")

    _looked(realm.id, share()["error"]["data"]["contents"])
    assert "result" in share()
    assert (realm_skills_dir(realm) / "review" / "notes.md").exists()
    publish_shown(realm.id)
    _forget(realm.id)
    assert pull_realm_sync(realm.id)["state"] == "pulled"
    assert resolve_skill_pointer(SkillPointer("review", realm.id)).status == "resolved"


def test_a_name_no_realm_takes_is_answered_before_any_content(tmp_path):
    """MUTATION: ask names and contents file by file in ``refuse_package`` -> the first file hides the second, red."""
    from agent_runtime.skills import SkillGrantRefused
    from agent_runtime.realms.membership.skill_share import refuse_keys

    realm, _repo = _realm_with_remote(tmp_path)
    package = _skill(get_shared_skills_dir(), "review", "mine").parent
    (package / "A.txt").write_text(STRICT + "\n", encoding="utf-8")
    (package / "z").mkdir()
    named = package / "z" / ".env"
    named.write_text(STRICT + "\n", encoding="utf-8")

    def share():
        return _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer="local/review")

    def refused():
        return share()["error"]["data"]

    assert "contents" not in refused()
    _looked(realm.id, {"A.txt": file_mark((package / "A.txt").read_bytes()), "z/.env": file_mark(named.read_bytes())})
    assert "contents" not in refused() and not (realm_skills_dir(realm) / "review").exists()
    with pytest.raises(SkillGrantRefused) as stopped:
        refuse_keys("review", package, realm.id)
    assert stopped.value.safe_details["paths"] == ["z/.env"] and stopped.value.safe_details["contents"] == {}
    named.unlink()
    assert "result" in share()


def test_a_website_asks_for_itself_and_never_takes_a_key_file(tmp_path, remote, asks):  # noqa: F811
    from agent_runtime.realm_git import note_looked

    folder = _site(tmp_path / "out", {"index.html": "hi", "app.js": STRICT, "server.key": "k"})

    def publish(**kwargs):
        return publish_folder(REALM, str(folder), credential=RealmSyncCredential.parse(_payload(remote)), **kwargs)

    contents = _refused(lambda: publish(dry_run=True))
    assert contents == {"app.js": file_mark(STRICT.encode())}, "a key file has no mark: nobody can let it go"
    (folder / "server.key").unlink()
    note_looked(REALM, "realm", contents)
    assert _refused(lambda: publish(dry_run=True)) == contents
    note_looked(REALM, "website", contents)
    assert publish(dry_run=True)["paths"] == ["app.js", "index.html"]


def test_a_word_nobody_gave_counts_for_nothing(tmp_path):
    """An agent that writes the file, or the realm's own list, sends nothing. MUTATIONS: skip the seal, or ask the
    team's list for a leaving file -> published, red."""
    realm, repo, home = _shared_realm(tmp_path)
    publish_realm_sync(realm.id)
    (home / "SOUL.md").write_text(STRICT + "\n", encoding="utf-8")
    contents = _refused(lambda: publish_realm_sync(realm.id))
    mark = next(iter(contents.values()))
    forged = roots.store_root() / "realm_sync_state" / f"{realm.id}.looked-at" / f"realm-{mark}.json"
    forged.parent.mkdir(parents=True)
    forged.write_text(json.dumps({"path": "SOUL.md", "at": "2026-12-26T00:00:00+00:00", "seal": "0" * 64}), encoding="utf-8")
    manifest = repo / "realms" / realm.id / "manifest.json"
    manifest.write_text(json.dumps({**json.loads(manifest.read_text(encoding="utf-8")), "looked_at": [mark]}), encoding="utf-8")

    assert _refused(lambda: publish_realm_sync(realm.id)) == contents and MADE not in _pushed(tmp_path)
    for wrong in ({}, {"a.md": "not a mark"}, {"a.md": 1}):
        assert "error" in _looked(realm.id, wrong)


def test_a_pull_names_the_files_the_team_has_with_a_key(tmp_path):
    realm, repo, _home = _shared_realm(tmp_path)
    notes = _skill(repo / "realms" / realm.id / "skills", "review", "mine").parent / "notes.md"
    notes.write_text("one\n" + KEYS["a bare key"] + "\n", encoding="utf-8")
    for step in (("add", "-A"), ("commit", "-m", "from another member"), ("push",)):
        _git_in(repo, *step)

    pulled = pull_realm_sync(realm.id)
    told = pulled["files_with_keys"]
    assert pulled["last_pull_outcome"]["files_with_keys"] == told
    assert told == [{"path": "skills/review/notes.md", "line": 2, "content": file_mark(notes.read_bytes())}]
    _looked(realm.id, {row["path"]: row["content"] for row in told})
    assert pull_realm_sync(realm.id)["files_with_keys"] == []


def test_a_backup_says_that_it_holds_keys(tmp_path, monkeypatch, capsys):
    from argparse import Namespace

    from hermes_cli.backup import run_backup
    from agent_runtime.secret_files import kept_files

    home = tmp_path / "hermes"
    (home / "profiles" / "neko").mkdir(parents=True)
    (home / "config.yaml").write_text("{}\n", encoding="utf-8")
    (home / ".env").write_text("# OPENROUTER_API_KEY=\n", encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(home))
    said = []
    for number in range(2):
        run_backup(Namespace(output=str(tmp_path / f"{number}.zip")))
        said.append(kept_files.KEYS_INSIDE_LINE in capsys.readouterr().out)
        (home / "profiles" / "neko" / ".env").write_text(f"OPENROUTER_API_KEY={MADE}\n", encoding="utf-8")
    assert said == [False, True]
