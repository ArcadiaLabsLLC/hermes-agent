"""What leaves this computer for other people holds no key: a realm publish, a shared skill, a published website.

Every key here is made up. The refusal names the file and the line and never the key; placeholders pass; a file the
team already has stops neither its publish nor its pull.
"""

from __future__ import annotations

import json

import pytest

from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.realm_kit import RealmSyncError, file_key_line
from agent_runtime.realm_membership import RealmSyncCredential
from agent_runtime.realm_publishing import publish_folder
from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync
from agent_runtime.vocabulary import key_line
from tests.agent_runtime.skills.test_realm_folder_share import _persona, _rpc, _skill, _workspace
from tests.agent_runtime.test_realm_publishing import REALM, _payload, _site, asks, remote
from tests.agent_runtime.test_realm_sync import _git_in, _realm_with_remote, publish_shown

pytestmark = pytest.mark.usefixtures("isolate_agent_runtime_root")

MADE = "Zq7madeup0Value1For2Probe3xyz"
#: A bot's token as Telegram makes them; the second has no long run of letters and digits.
BOT, BOT_WITH_DASHES = "7093316482:AAF" + "k3Zq9Xw_Lm2Pd7-RtYvBn4Hs6JcQe1Gu", "7093316482:AAF" + "_q-Zr_bV-x9_kP-sD_f3-Gh_Jk-Lz_Xc-Wm"[:32]
KEYS = {
    "a name in a longer name": f"OPENAI_API_KEY={MADE}",
    "after export": f"export AWS_SECRET_ACCESS_KEY='{MADE}'",
    "a plain key name": f"DEEPGRAM_KEY={MADE}",
    "a short password": "DB_PASSWORD=tr0mbone9",
    "json": json.dumps({"env": {"GITHUB_TOKEN": MADE}}),
    "yaml": f"openai:\n  api_key: {MADE}",
    "a bare key": f"use sk-proj-{MADE} for it",
    "a private key": f"-----BEGIN OPENSSH PRIVATE KEY-----\n{MADE}\n",
    "a header": f"curl -H 'Authorization: Bearer {MADE}' https://api.team.io",
    "a header in json": json.dumps({"Authorization": f"Bearer {MADE}"}),
    "another scheme": f"Authorization: Basic {MADE}==",
    "bearer with a colon": f"Bearer: {MADE}",
    "a key that begins like a path": f"AWS_SECRET_ACCESS_KEY=/{MADE}/ab+cd",
    "a password that begins with a sign": f"DB_PASSWORD=@{MADE}",
    "a bot's token": f"the bot has {BOT} now",
    "a bot's token with dashes": f"`{BOT_WITH_DASHES}`",
    "a bot's address": f"curl https://api.telegram.org/bot{BOT}/getMe",
    "an address": f"postgres://joe:{MADE}@db.team.io/main",
}
NO_KEYS = [
    "OPENAI_API_KEY=sk-...", "OPENAI_API_KEY=your-key-here-1234567", "GITHUB_TOKEN=xxxxxxxxxxxxxxxx1", "API_TOKEN=<token>",
    "OPENAI_API_KEY=$OPENAI_API_KEY_2026", "OPENAI_API_KEY=${KEY_FROM_VAULT_1}", "OPENAI_API_KEY=", "DB_PASSWORD=postgres",
    "sk-your-key-here-0123", "AKIAIOSFODNN7EXAMPLE", "postgres://user:password@localhost:5432/db",
    "https://user:pass1234@example.com/x", "-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----",
    'token_expires_at: "2026-07-26T18:04:11.402Z"', "course_key: ocw:18-06sc-linear-algebra-fall-2011",
    '"key": "undo:0b2b2c57281c92cb2d24f0768a0d2daa35f7211136f918c1b8df872c5cb6fe45"',
    "row_key: 728daf98-226c-4555-9757-a37e4f81739b", 'api_key = os.environ["OPENAI_API_KEY_2026"]',
    "SSL_KEY=/etc/ssl/private/server2026key01.pem", "TLS_KEY=./certs/abc123def456ghi", "SSH_PRIVATE_KEY=~/.ssh/id_ed25519abc123def",
    "API_TOKEN=%MY_TOKEN_2026%", "Authorization: Bearer <token>", "Authorization: Bearer $API_TOKEN_2026_LONG1",
    "123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11", "bot7093316482:AAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
    "Authorization: Bearer your-token-here-12345678", "raw_token = base64.urlsafe_b64encode(raw)",
]


@pytest.mark.parametrize("shape", KEYS)
def test_a_key_is_found_whatever_way_it_is_written(shape):
    """KILLING MUTATIONS: drop any of the four questions in ``key_lines._key_places`` -> its shapes are None, red."""
    assert key_line(f"# notes\n\n{KEYS[shape]}\n") in (3, 4)


@pytest.mark.parametrize("text", NO_KEYS)
def test_what_only_stands_where_a_key_would_is_let_through(text):
    """KILLING MUTATION: answer False in ``is_made_up`` -> the placeholders are keys, red."""
    assert key_line(text) is None


def test_a_key_is_named_by_its_line_in_a_long_file(tmp_path):
    """KILLING MUTATION: count no lines between two pieces in ``file_key_line`` -> a small number, red."""
    long = tmp_path / "long.md"
    long.write_text("a line of words\n" * 150_000 + KEYS["json"] + "\n", encoding="utf-8")
    assert file_key_line(long) == 150_001


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8-sig", "utf-32"])
def test_a_key_in_a_file_of_windows_powershell_is_found(tmp_path, encoding):
    """KILLING MUTATION: read every file as UTF-8 -> UTF-16's answers None, red."""
    file = tmp_path / "env.ps1"
    file.write_text(f"one\n$env:x\n{KEYS['a name in a longer name']}\n", encoding=encoding)
    assert file_key_line(file) == 3


def _shared_realm(tmp_path):
    from agent_runtime.agents import AgentStore
    from agent_runtime.store import WorkspaceStore
    from hermes_constants import get_hermes_home

    realm, repo = _realm_with_remote(tmp_path)
    _persona([])
    assert AgentStore().get("qa") is not None
    workspace = _workspace("W", realm.id, skills=())
    workspace.agent_ids = ["qa"]
    WorkspaceStore().save(workspace)
    home = get_hermes_home() / "profiles" / "qa"
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.yaml").write_text("{}\n", encoding="utf-8")
    return realm, repo, home


def _pushed(tmp_path) -> str:
    return _git_in(tmp_path / "origin.git", "log", "--all", "-p").stdout


def test_no_key_leaves_with_a_publish(tmp_path):
    """KILLING MUTATION: skip the ``leaving`` question in ``_assert_no_secret_artifacts`` -> published, red."""
    realm, _repo, home = _shared_realm(tmp_path)
    (home / "SOUL.md").write_text("You are kind.\n" + KEYS["a name in a longer name"] + "\n", encoding="utf-8")

    with pytest.raises(RealmSyncError) as refused:
        publish_realm_sync(realm.id)

    path = "store/profile_files/qa/SOUL.md"
    assert refused.value.code == "sync_secret_excluded" and f"{path} (line 2)" in str(refused.value)
    assert (refused.value.safe_details["paths"], refused.value.safe_details["lines"]) == ([path], {path: 2})
    assert MADE not in str(refused.value) + _pushed(tmp_path)

    (home / "SOUL.md").write_text("You are kind.\n", encoding="utf-8")
    publish_realm_sync(realm.id)
    assert "You are kind." in _pushed(tmp_path)


def test_a_file_the_team_already_has_stops_nobody(tmp_path):
    """Nobody's realm stops over a file they did not change. KILLING MUTATION: ask for every
    file of the skills folder -> the publish is refused, red."""
    realm, repo, home = _shared_realm(tmp_path)
    notes = _skill(repo / "realms" / realm.id / "skills", "review", "mine").parent / "notes.md"
    notes.write_text(KEYS["a bare key"] + "\n", encoding="utf-8")
    _git_in(repo, "add", "-A")
    _git_in(repo, "commit", "-m", "from another member")
    _git_in(repo, "push")

    assert pull_realm_sync(realm.id)["state"] == "pulled"
    (home / "SOUL.md").write_text("You are kind.\n", encoding="utf-8")
    publish_realm_sync(realm.id)
    assert "You are kind." in _pushed(tmp_path)

    notes.write_text(KEYS["a bare key"] + "\nand more\n", encoding="utf-8")
    with pytest.raises(RealmSyncError, match=r"skills/review/notes.md \(line 1\)"):
        publish_realm_sync(realm.id)


def test_a_key_in_a_commit_that_never_arrived_stays_here(tmp_path):
    """An older publish committed the file and its push was refused. KILLING MUTATIONS: yield 0 always in
    ``joined_unsent`` -> the first publish is not refused, red; do not put the commit back when refused -> red."""
    realm, repo, home = _shared_realm(tmp_path)
    publish_realm_sync(realm.id)
    folder = repo / "realms" / realm.id
    soul = folder / "store" / "profile_files" / "qa" / "SOUL.md"
    notes = _skill(folder / "skills", "review", "mine").parent / "notes.md"
    soul.parent.mkdir(parents=True)
    for file in (soul, notes, home / "SOUL.md"):
        file.write_text(f"You are kind.\n{KEYS['a bare key']}\n", encoding="utf-8")
    _git_in(repo, "add", "-A")
    _git_in(repo, "commit", "-m", "never arrived")
    commit = _git_in(repo, "rev-parse", "HEAD").stdout

    with pytest.raises(RealmSyncError) as refused:
        publish_realm_sync(realm.id)
    assert "SOUL.md (line 2)" in str(refused.value)
    assert _git_in(repo, "rev-parse", "HEAD").stdout == commit
    (home / "SOUL.md").write_text("You are kind.\n", encoding="utf-8")
    with pytest.raises(RealmSyncError, match=r"skills/review/notes.md \(line 2\)"):
        publish_realm_sync(realm.id)

    notes.write_text("no more\n", encoding="utf-8")
    published = publish_shown(realm.id)

    pushed = _pushed(tmp_path)
    assert (published["publication"], published["unsent_commits_joined"]) == ("pushed", 1)
    assert "You are kind." in pushed and "no more" in pushed and MADE not in pushed
    assert not _git_in(repo, "status", "--porcelain").stdout and "ahead" not in _git_in(repo, "status", "-sb").stdout


def test_what_the_commit_held_beside_the_key_still_arrives(tmp_path):
    """KILLING MUTATION: leave ``left`` out of the changes in ``_stage_commit_and_push`` -> nothing is sent, red."""
    realm, repo, home = _shared_realm(tmp_path)
    publish_realm_sync(realm.id)
    (home / "SOUL.md").write_text("You are kind.\n", encoding="utf-8")
    (tmp_path / "origin.git").rename(tmp_path / "away.git")
    with pytest.raises(RealmSyncError):
        publish_realm_sync(realm.id)
    (tmp_path / "away.git").rename(tmp_path / "origin.git")
    old = repo / "realms" / realm.id / "store" / "old.json"
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(KEYS["yaml"] + "\n", encoding="utf-8")
    _git_in(repo, "add", "-A")
    _git_in(repo, "commit", "--amend", "-m", "never arrived")
    old.unlink()

    assert publish_realm_sync(realm.id)["publication"] == "pushed"
    assert "You are kind." in _pushed(tmp_path) and MADE not in _pushed(tmp_path)


def test_a_key_a_broken_off_publish_left_in_the_folder_stays_here(tmp_path):
    """The folder holds the file as the store does, and nobody else does. KILLING MUTATION: ask only what differs from
    the folder -> published, red."""
    realm, repo, home = _shared_realm(tmp_path)
    soul = repo / "realms" / realm.id / "store" / "profile_files" / "qa" / "SOUL.md"
    soul.parent.mkdir(parents=True)
    for file in (soul, home / "SOUL.md"):
        file.write_text(KEYS["a bare key"] + "\n", encoding="utf-8")
    with pytest.raises(RealmSyncError, match=r"SOUL.md \(line 1\)"):
        publish_realm_sync(realm.id)
    assert MADE not in _pushed(tmp_path)


def test_a_new_empty_repository_gets_no_old_key(tmp_path):
    """The realm moved to a repository that holds nothing, so the next publish sends the whole history. KILLING
    MUTATION: yield 0 always in ``joined_unsent`` -> the old commit goes with it, red."""
    realm, repo, home = _shared_realm(tmp_path)
    (home / "SOUL.md").write_text("You are kind.\n", encoding="utf-8")
    old = repo / "realms" / realm.id / "old.md"
    old.parent.mkdir(parents=True)
    old.write_text(KEYS["yaml"] + "\n", encoding="utf-8")
    _git_in(repo, "add", "-A")
    _git_in(repo, "commit", "-m", "with a key")
    old.unlink()
    _git_in(repo, "commit", "-am", "and without")
    _git_in(tmp_path, "init", "--bare", "new.git")
    _git_in(repo, "remote", "remove", "origin")
    _git_in(repo, "remote", "add", "origin", str(tmp_path / "new.git"))

    publish_realm_sync(realm.id)

    pushed = _git_in(tmp_path / "new.git", "log", "--all", "-p").stdout
    assert "You are kind." in pushed and MADE not in pushed


def test_a_package_with_a_key_is_not_shared_and_names_the_line(tmp_path):
    """KILLING MUTATION: skip ``refuse_keys`` in ``skill_share_plan`` -> the share answers a result, red."""
    realm, repo = _realm_with_remote(tmp_path)
    (_skill(get_shared_skills_dir(), "review", "mine").parent / "notes.md").write_text(
        "one\n" + KEYS["after export"] + "\n", encoding="utf-8")
    _persona(["local/review"])

    error = _rpc("runtime.realm.skills.share", realm_id=realm.id, pointer="local/review")["error"]

    assert (error["data"]["reason"], error["data"]["detail"]) == ("skill_stays_local", "package_refused")
    assert (error["data"]["paths"], error["data"]["lines"]) == (["notes.md"], {"notes.md": 2}) and MADE not in json.dumps(error)
    assert not list((repo / "realms").rglob("notes.md"))


def test_no_key_goes_up_with_a_site(tmp_path, remote, asks):
    """KILLING MUTATION: leave the line out of the question in ``_refuse_secrets`` -> it goes up, red."""
    folder = _site(tmp_path / "out", {"index.html": "hi", "app.js": "let a;\nconst k = {'STRIPE_SECRET_KEY': '" + MADE + "'}"})
    with pytest.raises(RealmSyncError) as refused:
        publish_folder(REALM, str(folder), credential=RealmSyncCredential.parse(_payload(remote)),
                       confirmed_paths=["app.js", "index.html"])
    assert (refused.value.safe_details["paths"], refused.value.safe_details["lines"]) == (["app.js"], {"app.js": 2})
    assert MADE not in str(refused.value) and not _git_in(remote, "for-each-ref").stdout


def test_a_bots_token_and_its_people_stay_on_this_computer(tmp_path):
    """The agent goes to the team; the token, which stands in its profile's ``.env``, and who may write to it do not."""
    from agent_runtime.messaging.platforms import bots
    from agent_runtime.messaging.platforms.models import Platform

    realm, _repo, home = _shared_realm(tmp_path)
    (home / "SOUL.md").write_text("You are kind.\n", encoding="utf-8")
    (home / ".env").write_text(f"TELEGRAM_BOT_TOKEN={BOT}\n", encoding="utf-8")

    def change(bot):
        bot.update(persona_instance_id="personainst_qa_1", client_scope="a" * 64, people={"5550042": {"name": "Ana Bot", "owner": True}})

    bots.change_bot("qa", Platform.TELEGRAM, change, make=True)
    publish_realm_sync(realm.id)

    pushed = _pushed(tmp_path)
    assert "You are kind." in pushed
    assert [secret for secret in (BOT, BOT.split(":")[1], "5550042", "Ana Bot", ".env") if secret in pushed] == []

    (home / "SOUL.md").write_text(f"You are kind.\nMy bot: https://api.telegram.org/bot{BOT}/getMe\n", encoding="utf-8")
    with pytest.raises(RealmSyncError) as refused:
        publish_realm_sync(realm.id)
    assert refused.value.code == "sync_secret_excluded" and BOT not in str(refused.value) + _pushed(tmp_path)
