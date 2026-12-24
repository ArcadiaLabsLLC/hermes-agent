"""The default brain: a workspace with no repo brain still gets a board (plan §4, §6.1 W1), as a
MACHINE-LOCAL binding — never a declared slot (owner ruling 2026-10-18).

Real ``git`` in the test's own store root; the machine id is this test home's install id.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from agent_runtime.prompt_observability import load_workspace_agents_context
from agent_runtime.workspaces import workspace_slots
from agent_runtime.workspaces import workspace_slots_path
from agent_runtime.work import work_workspace_dir, default_brain_dir
from agent_runtime.work import board, default_brain
from agent_runtime.work.boards.work_store import brain_naming, brain_promotion, brain_remote, brain_skeleton
from agent_runtime.work import is_queue
from agent_runtime.work import Reason, WorkRefused
from agent_runtime.workspaces import bound_path, install_id, load_document
from agent_runtime.workspace_admin import show
from work_store_support import ISSUED, LATER, bind_here, checkout, declare_slots, slot_decl


def _git(root, *args) -> str:
    # git prints the notes' bytes (UTF-8 em dashes, middle dots); the locale codec (cp1252 on Windows
    # without PYTHONUTF8) turned them into mojibake the row assertions never matched.
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout


def test_skeleton_writes_todo_and_queue_with_frontmatter(tmp_path):
    todo, queue = brain_skeleton.skeleton(tmp_path)
    assert todo == tmp_path / "Work_Brain" / "TODO.md"
    assert queue == tmp_path / "Work_Brain" / "20 — Active Initiatives" / "work-queue.md"
    assert todo.read_text(encoding="utf-8").startswith("---\ntype: moc\n")
    assert "work-queue" in todo.read_text(encoding="utf-8") and "```dataview" in todo.read_text(encoding="utf-8")
    text = queue.read_text(encoding="utf-8")
    assert is_queue(text) and "program: work" in text and "tags: [queue, program/work]" in text
    queue.write_text(text + "- **`WORK-AAAAAA` — kept** · READY 2026-10-18\n", encoding="utf-8")
    brain_skeleton.skeleton(tmp_path)  # an existing note is never overwritten
    assert "WORK-AAAAAA" in queue.read_text(encoding="utf-8")


def test_ensure_default_brain_inits_commits_and_records_a_machine_local_binding(workspace):
    made = default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    root = default_brain_dir(workspace)
    assert made.slot == "brain" and made.is_default and made.local and made.bound_here
    assert made.read_root == root == made.checkout and made.brain_dir == "Work_Brain/20 — Active Initiatives"
    assert made.clone_url is None and made.default_branch == "main"
    assert _git(root, "log", "--format=%an <%ae>|%s").strip() == (
        f"Eternia Harness <harness+{install_id()}@eternia.local>|work: default brain for {workspace}")
    assert _git(root, "rev-parse", "--abbrev-ref", "HEAD").strip() == "main"
    assert _git(root, "remote").strip() == "" and _git(root, "status", "--porcelain") == ""
    assert "brain" not in (load_document(workspace).get("slots") or {})
    assert "brain" not in show(workspace, load=load_workspace_agents_context)["here"]
    record = json.loads(board.binding_path(workspace).read_text(encoding="utf-8"))
    assert record == {"slot": "brain", "path": str(root), "brain_dir": "Work_Brain/20 — Active Initiatives",
                      "default_branch": "main", "created_at": ISSUED, "machine": install_id(),
                      "remote_url": None}
    assert [b.slot for b in board.workspace_boards(workspace)] == ["brain"]
    assert all(board.has_brain_here(b) for b in board.workspace_boards(workspace))


def test_ensure_is_idempotent(workspace):
    first = default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    head = _git(first.read_root, "rev-parse", "HEAD")
    again = default_brain.ensure_default_brain(workspace, issued_at=LATER)
    assert again == first and _git(first.read_root, "rev-parse", "HEAD") == head
    assert json.loads(board.binding_path(workspace).read_text(encoding="utf-8"))["created_at"] == ISSUED


def test_a_workspace_with_a_brain_slot_still_gets_its_own(workspace, tmp_path):
    """RT-WORK-WORKSPACE-BRAIN-KEPT. Mutation: restore the early return of the repo board -> got.slot is hermes, red."""
    declare_slots(workspace, slot_decl("hermes"))
    bind_here(workspace, hermes=checkout(tmp_path / "hermes"))
    got = default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    assert got.slot == "brain" and got.is_default
    assert "brain" not in load_document(workspace)["slots"]
    assert (default_brain_dir(workspace) / ".git").is_dir()
    assert [b.slot for b in board.workspace_boards(workspace)] == ["hermes", "brain"]


def test_a_server_bound_realm_builds_its_brain_without_the_publish_right(monkeypatch):
    from agent_runtime.realm_kit import MembershipDecision, RealmMembershipProvider
    from agent_runtime.store import RealmStore, WorkspaceStore

    realm = RealmStore().create(name="Server realm")
    gated = WorkspaceStore().create(name="In realm", realm_id=realm.id).id
    monkeypatch.setattr(RealmMembershipProvider, "authorize",
                        lambda self, realm, action: MembershipDecision(False, "membership_denied", "no credential"))
    made = default_brain.ensure_default_brain(gated, issued_at=ISSUED)
    assert made.is_default and (default_brain_dir(gated) / ".git").is_dir()
    assert "brain" not in (load_document(gated).get("slots") or {})


def test_the_binding_can_carry_a_remote(workspace):
    default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    record = json.loads(board.binding_path(workspace).read_text(encoding="utf-8"))
    board.binding_path(workspace).write_text(json.dumps({**record, "remote_url": "https://example.invalid/b.git"}),
                                             encoding="utf-8")
    listed = board.default_board(workspace)
    assert listed.clone_url == "https://example.invalid/b.git" and not listed.local


def test_a_server_less_realm_gets_its_brain(monkeypatch):
    from agent_runtime.store import RealmStore, WorkspaceStore

    realm = RealmStore().create(name="Local realm")
    local = WorkspaceStore().create(name="In local realm", realm_id=realm.id).id
    assert default_brain.ensure_default_brain(local, issued_at=ISSUED).is_default


def test_identity_pairs_are_hermes_own():
    assert brain_skeleton.IDENTITY_PAIRS("m-1") == ("user.name=Eternia Harness", "user.email=harness+m-1@eternia.local")


def test_every_writer_refuses_an_unidentified_machine_through_this_machine(monkeypatch):
    """RT-MACHINE-ID-REFUSAL-WRAPPER: ``work.store.writer_for`` reads ``this_machine``, the one owner of the
    machine-id → ``WorkRefused(MACHINE_UNIDENTIFIED)`` wrapper. Killing mutation: re-inline the wrapper in
    ``writer_for`` over ``workspace_slot_machine.install_id`` (the commit identity is per namespace, RT-MACHINE-ID) — this test goes red (the patched door is bypassed)."""

    from agent_runtime.work import sync as work_sync

    def unidentified():
        raise workspace_slots.SlotRefused(workspace_slots.REASON_MACHINE_UNIDENTIFIED, "")

    monkeypatch.setattr(brain_skeleton, "install_id", unidentified)
    with pytest.raises(WorkRefused) as refused:
        work_sync.writer_for(None)  # refused before the board is read
    assert refused.value.reason is Reason.MACHINE_UNIDENTIFIED


# ── promotion: RT-WORK-DEFAULT-BRAIN-REMOTE (p10-work §2.5) ────────────────────────────────────────
#
# A local bare repository plays GitHub: ``https://github.example/octo/<name>.git`` is rewritten to it by
# a one-process ``url.<bare dir>.insteadOf`` (GIT_CONFIG_* env), and ``connected_github`` /
# ``create_private_repo`` are faked. Nothing reaches a network or a real account.

HOST = "https://github.example/octo/"
QUEUE_NOTE_PATH = "Work_Brain/20 — Active Initiatives/work-queue.md"


class FakeHost:
    def __init__(self, root, monkeypatch) -> None:
        from agent_runtime.work.boards.work_store import git_host_account

        self.root, self.created, self.connected = root, [], True
        # Names that exist but the free-name read does not see (a repository made between the offer and the press).
        self.unseen: set[str] = set()
        self.probed: list[str] = []
        root.mkdir()
        brain_naming.reset_free_name_cache()
        monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
        monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{root.as_posix()}/.insteadOf")
        monkeypatch.setenv("GIT_CONFIG_VALUE_0", HOST)
        monkeypatch.setattr(git_host_account, "connected_github", self.account)
        monkeypatch.setattr(git_host_account, "create_private_repo", self.create)
        monkeypatch.setattr(git_host_account, "repo_exists", self.exists)

    def exists(self, account, name):
        self.probed.append(name)
        return self.bare(name).exists() and name not in self.unseen

    def account(self, timeout=10.0):
        from agent_runtime.work.boards.work_store.git_host_account import GitHubAccount

        return GitHubAccount("octo", "test") if self.connected else None

    def bare(self, name: str):
        return self.root / f"{name}.git"

    def make(self, name: str) -> None:
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.bare(name))], check=True)

    def create(self, account, name):
        from agent_runtime.work.boards.work_store.git_host_account import GitHostRefused

        if self.bare(name).exists():
            raise GitHostRefused(Reason.REMOTE_EXISTS, f"{HOST}{name}.git")
        self.make(name)
        self.created.append(name)
        return f"{HOST}{name}.git"


@pytest.fixture
def host(tmp_path, monkeypatch) -> FakeHost:
    return FakeHost(tmp_path / "host", monkeypatch)


def _record(ws) -> dict:
    return json.loads(board.binding_path(ws).read_text(encoding="utf-8"))


def _promoted(ws, at=ISSUED):
    """The brain made, then promoted by the press (``promote_default_brain``); the board ``ensure`` lists after."""
    default_brain.ensure_default_brain(ws, issued_at=at)
    brain_promotion.promote_default_brain(ws, issued_at=at)
    return default_brain.ensure_default_brain(ws, issued_at=at)


def _unbind_brain(ws) -> None:
    from agent_runtime.install_roots import load_machine_roots, write_machine_roots

    current = load_machine_roots(refresh=True)
    roots = dict(current.roots)
    roots.pop("brain", None)
    scoped = {key: dict(fills) for key, fills in current.workspace_roots.items()}
    scoped.get(ws, {}).pop("brain", None)
    write_machine_roots(roots, workspace_roots=scoped, dry_run=False)


def _commit_row(repo, row_id: str, *, push: bool) -> None:
    note = repo / QUEUE_NOTE_PATH
    note.write_text(note.read_text(encoding="utf-8") + f"- **`{row_id}` — carried** · READY 2026-10-19\n",
                    encoding="utf-8", newline="\n")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", f"row {row_id}")
    if push:
        _git(repo, "push", "-q", "origin", "HEAD:main")


def _become_a_second_machine(ws, tmp_path) -> None:
    """Drop this machine's half: the binding, the brain directory, the root and Hermes's worktrees."""

    import shutil

    board.binding_path(ws).unlink()
    default_brain_dir(ws).rename(tmp_path / "machine-one-brain")
    shutil.rmtree(work_workspace_dir(ws) / "worktrees", ignore_errors=True)
    _unbind_brain(ws)


def test_promotion_creates_a_private_repo_pushes_and_declares_the_slot_in_a_no_realm_workspace(workspace, host):
    declare_slots(workspace, slot_decl("tools"))  # declared, not bound here: the brain stays needed, and it survives
    made = _promoted(workspace, LATER)
    root = default_brain_dir(workspace)
    name = brain_naming.brain_repo_name(workspace)
    assert host.created == [name] and name.startswith("eternia-work-")
    record = _record(workspace)
    assert record["remote_url"] == f"{HOST}{name}.git" and record["remote_owner"] == "octo"
    assert record["declaration"] == {"state": "declared"} and record["promoted_at"] == LATER
    assert sorted(workspace_slots.live_slots(load_document(workspace))) == ["brain", "tools"]
    slot = workspace_slots.live_slots(load_document(workspace))["brain"]
    assert slot["repo"]["clone_url"] == record["remote_url"] and slot["context"]["brain_dir"] == brain_skeleton.QUEUE_DIR
    assert bound_path("brain", workspace_id=workspace) == root
    assert board.default_board(workspace) is None
    listed = [b for b in board.workspace_boards(workspace) if b.slot == "brain"]
    assert len(listed) == 1 and board.has_brain_here(listed[0]) and not listed[0].is_default
    assert made == listed[0]
    assert _git(host.bare(name), "rev-parse", "main") == _git(root, "rev-parse", "HEAD")
    assert _git(root, "rev-parse", "--abbrev-ref", "@{u}").strip() == "origin/main"
    assert brain_remote.remote_state(workspace) == {"state": "remote", "clone_url": record["remote_url"]}


def test_promotion_in_a_server_bound_realm_stages_the_declaration(workspace, host, monkeypatch):
    from agent_runtime.work import service

    def denied(ws, credential=None):
        raise workspace_slots.SlotRefused(workspace_slots.REASON_REALM_PUBLISH_DENIED, "membership_denied")

    monkeypatch.setattr(workspace_slots, "require_publish_right", denied)
    _promoted(workspace)
    record = _record(workspace)
    assert "brain" not in (load_document(workspace).get("slots") or {})
    assert record["declaration"]["state"] == "pending"
    assert record["declaration"]["slot"]["repo"]["clone_url"] == record["remote_url"]
    listed = board.default_board(workspace)
    assert listed.is_default and not listed.local and listed.clone_url == record["remote_url"]
    state = service._brain_state(workspace, observe=False)
    assert state["state"] == "remote_pending_declare" and state["slot"]["name"] == "brain"
    # The Launcher's credentialed declare carries the entry: the next ensure binds it here.
    declare_slots(workspace, record["declaration"]["slot"], issued_at=LATER)
    assert default_brain.ensure_default_brain(workspace, issued_at=LATER).slot == "brain"
    assert _record(workspace)["declaration"] == {"state": "declared"}
    assert bound_path("brain", workspace_id=workspace) == default_brain_dir(workspace)
    assert [b.slot for b in board.workspace_boards(workspace)] == ["brain"]


def test_not_connected_is_a_receipt_and_the_brain_stays_local(workspace, host, caplog):
    import logging

    host.connected = False
    made = default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    assert made.is_default and made.local and host.created == []
    assert brain_remote.remote_state(workspace) == {"state": "present", "reason": "needs_git_account"}
    caplog.set_level(logging.INFO, logger="agent_runtime.observability.receipts")
    with pytest.raises(WorkRefused) as refused:
        brain_promotion.promote_default_brain(workspace, issued_at=LATER)
    assert refused.value.reason is Reason.NEEDS_GIT_ACCOUNT
    assert "work.brain_promote_refused" in caplog.text and "needs_git_account" in caplog.text
    assert "promote_refused" not in _record(workspace)  # nothing to back off from


def test_remote_exists_is_refused_never_adopted(workspace, host):
    """A name the free-name read saw as free but the press finds taken (made in between) is refused, never adopted."""
    host.make(brain_naming.brain_repo_name(workspace))
    host.unseen.add(brain_naming.brain_repo_name(workspace))
    made = default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    with pytest.raises(WorkRefused) as refused:
        brain_promotion.promote_default_brain(workspace, issued_at=ISSUED)
    assert refused.value.reason is Reason.REMOTE_EXISTS
    assert made.is_default and host.created == []
    root = default_brain_dir(workspace)
    assert subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"], capture_output=True,
                          check=False).returncode != 0
    assert _record(workspace)["promote_refused"]["reason"] == "remote_exists"
    state = brain_remote.remote_state(workspace)
    assert state["state"] == "remote_refused" and state["reason"] == "remote_exists"
    assert state["retry_after"].startswith("2026-10-19T12:00:00")


def test_a_refused_press_is_reported_and_the_next_press_retries_at_once(workspace, host):
    """No automatic path is left to back off (RT-BRAIN-REMOTE-ONLY-WHEN-ASKED): a refused press is recorded and
    read as ``remote_refused``; ensuring again makes nothing, and the next press promotes."""
    import shutil

    name = brain_naming.brain_repo_name(workspace)
    host.make(name)
    host.unseen.add(name)
    default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    with pytest.raises(WorkRefused):
        brain_promotion.promote_default_brain(workspace, issued_at=ISSUED)
    shutil.rmtree(host.bare(name))
    default_brain.ensure_default_brain(workspace, issued_at=LATER)
    assert host.created == [] and not _record(workspace).get("remote_url")
    assert brain_remote.remote_state(workspace)["state"] == "remote_refused"
    promoted = brain_promotion.promote_default_brain(workspace, issued_at=LATER)
    assert promoted["outcome"] == "promoted" and host.created == [name]
    assert _record(workspace)["promote_refused"] is None


def test_second_machine_adopts_the_declared_remote_instead_of_creating_a_brain(workspace, host, tmp_path):
    _promoted(workspace)
    url = _record(workspace)["remote_url"]
    _commit_row(default_brain_dir(workspace), "WORK-ONEAAA", push=True)
    _become_a_second_machine(workspace, tmp_path)
    made = default_brain.ensure_default_brain(workspace, issued_at=LATER)
    root = default_brain_dir(workspace)
    assert made.slot == "brain" and not made.is_default and bound_path("brain", workspace_id=workspace) == root
    assert host.created == [brain_naming.brain_repo_name(workspace)]  # no second repo
    assert _git(root, "config", "--get", "remote.origin.url").strip() == url
    assert "work: default brain" not in _git(root, "log", "-1", "--format=%s")
    assert len(_git(root, "rev-list", "HEAD").split()) == 2  # machine one's two commits, nothing new
    assert not board.binding_path(workspace).exists()
    assert "WORK-ONEAAA" in board.ids_in_brain(made)


def _private_repos(host, monkeypatch) -> None:
    from agent_runtime.work.boards.work_store import git_host_account

    monkeypatch.setattr(git_host_account, "private_repo_url",
                        lambda account, name: f"{HOST}{name}.git" if host.bare(name).exists() else None)


def test_a_second_machines_personal_press_joins_its_first_machines_repository(workspace, host, tmp_path, monkeypatch):
    """RT-PERSONAL-BRAIN-PRESS-ON-A-SECOND-MACHINE-HITS-ITS-OWN-REPOSITORY: the personal board declares no slot, so
    a second machine's press met its first machine's ``eternia-work-personal`` and was refused ``remote_exists``.
    It joins it: the local rows land in ONE commit, IDs kept, and the board pushes to that repository."""
    _private_repos(host, monkeypatch)
    ws, name = board.PERSONAL_BOARD_ID, brain_naming.PERSONAL_REPO_NAME
    _promoted(ws)
    _commit_row(default_brain_dir(ws), "WORK-ONEAAA", push=True)
    _become_a_second_machine(ws, tmp_path)
    local = default_brain.ensure_default_brain(ws, issued_at=LATER)
    _commit_row(local.checkout, "WORK-TWOAAA", push=False)
    before = len(_git(host.bare(name), "rev-list", "main").split())

    joined = brain_promotion.promote_default_brain(ws, issued_at=LATER)

    url = f"{HOST}{name}.git"
    assert joined["outcome"] == "joined" and joined["url"] == url and host.created == [name]
    remote = _git(host.bare(name), "show", f"main:{QUEUE_NOTE_PATH}")
    assert "`WORK-ONEAAA`" in remote and "- **`WORK-TWOAAA` — carried** · READY 2026-10-19" in remote
    assert len(_git(host.bare(name), "rev-list", "main").split()) == before + 1  # one commit
    made = default_brain.ensure_default_brain(ws, issued_at=LATER)
    assert made.is_default and made.clone_url == url and made.checkout == local.checkout.with_name("brain-remote")
    assert _git(made.checkout, "config", "--get", "remote.origin.url").strip() == url
    assert brain_remote.remote_state(ws) == {"state": "remote", "clone_url": url}


def test_a_second_machine_never_joins_a_repository_that_is_not_a_personal_brain(workspace, host, tmp_path, monkeypatch):
    """The join reads the repository first: one of that name WITHOUT the personal skeleton's notes stays refused
    ``remote_exists``, and the local brain and its binding are left as they were."""
    _private_repos(host, monkeypatch)
    ws, name = board.PERSONAL_BOARD_ID, brain_naming.PERSONAL_REPO_NAME
    host.make(name)
    other = tmp_path / "other"
    _git(tmp_path, "init", "-q", "-b", "main", str(other))
    (other / "README.md").write_text("someone else's\n", encoding="utf-8")
    _git(other, "add", "README.md")
    _git(other, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "other")
    _git(other, "push", "-q", str(host.bare(name)), "HEAD:main")
    local = default_brain.ensure_default_brain(ws, issued_at=ISSUED)
    record = _record(ws)

    with pytest.raises(WorkRefused) as refused:
        brain_promotion.promote_default_brain(ws, issued_at=ISSUED)

    assert refused.value.reason is Reason.REMOTE_EXISTS
    assert {k: v for k, v in _record(ws).items() if k != "promote_refused"} == record
    assert not local.checkout.with_name("brain-remote").exists()
    assert _git(host.bare(name), "log", "-1", "--format=%s", "main").strip() == "other"


def test_personal_join_never_replaces_an_existing_sibling(workspace, host, monkeypatch):
    _private_repos(host, monkeypatch)
    ws = board.PERSONAL_BOARD_ID
    host.make(brain_naming.PERSONAL_REPO_NAME)
    local = default_brain.ensure_default_brain(ws, issued_at=ISSUED)
    sibling = local.checkout.with_name("brain-remote")
    sibling.mkdir()
    sentinel = sibling / "keep"
    sentinel.write_bytes(b"other checkout")

    with pytest.raises(WorkRefused) as refused:
        brain_promotion.promote_default_brain(ws, issued_at=LATER)

    assert refused.value.reason is Reason.WORKTREE_DIRTY
    assert sentinel.read_bytes() == b"other checkout"
    assert board.default_board(ws) == local


def test_personal_join_keeps_the_local_binding_until_the_fold_succeeds(workspace, host, tmp_path, monkeypatch):
    _private_repos(host, monkeypatch)
    ws = board.PERSONAL_BOARD_ID
    _promoted(ws)
    _become_a_second_machine(ws, tmp_path)
    local = default_brain.ensure_default_brain(ws, issued_at=LATER)
    target = local.checkout.with_name("brain-remote")

    def refuse_fold(adopted, source, workspace_id):
        assert board.default_board(ws) == source == local
        assert adopted.checkout == adopted.read_root == target and not adopted.local
        raise WorkRefused(Reason.PUSH_REFUSED, "refused fold")

    monkeypatch.setattr(brain_promotion, "_append_rows", refuse_fold)
    with pytest.raises(WorkRefused) as refused:
        brain_promotion.promote_default_brain(ws, issued_at=LATER)

    assert refused.value.reason is Reason.PUSH_REFUSED
    assert board.default_board(ws) == local
    assert not target.exists()


def test_second_machine_with_a_local_brain_folds_its_rows_into_the_adopted_brain(workspace, host, tmp_path):
    """RT-WORK-ADOPTED-BRAIN-BESIDE-LOCAL: a machine that made its own local brain before the declaration synced
    in folds the local rows into the adopted ``brain`` once, in ONE commit, IDs kept; one ``brain`` board is
    listed after. Killing mutation: ``_adopt_declared_brain`` returning the declared board without
    ``_fold_local_brain`` — two ``brain`` boards, ``WORK-TWOAAA`` never reaches the remote."""
    from agent_runtime.work import sync as work_sync

    _promoted(workspace)
    name = brain_naming.brain_repo_name(workspace)
    _become_a_second_machine(workspace, tmp_path)
    slots_file = workspace_slots_path(workspace)
    declared = slots_file.read_text(encoding="utf-8")
    slots_file.unlink()  # this machine made its own local brain before the declaration synced in
    host.connected = False
    local = default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    assert local.is_default and local.local
    _commit_row(local.checkout, "WORK-TWOAAA", push=False)
    _commit_row(local.checkout, "WORK-TWOBBB", push=False)
    slots_file.write_text(declared, encoding="utf-8")
    before = len(_git(host.bare(name), "rev-list", "main").split())
    made = default_brain.ensure_default_brain(workspace, issued_at=LATER)
    assert made.slot == "brain" and not made.is_default
    assert made.checkout == default_brain_dir(workspace).with_name("brain-remote")
    remote = _git(host.bare(name), "show", f"main:{QUEUE_NOTE_PATH}")
    assert "- **`WORK-TWOAAA` — carried** · READY 2026-10-19" in remote and "`WORK-TWOBBB`" in remote
    assert len(_git(host.bare(name), "rev-list", "main").split()) == before + 1  # one commit
    assert [b.is_default for b in board.workspace_boards(workspace)] == [False]
    record = _record(workspace)
    assert record["folded_into"] == record["remote_url"] and record["declaration"] == {"state": "declared"}
    work_sync.synced(workspace)
    again = default_brain.ensure_default_brain(workspace, issued_at=LATER)
    assert again.checkout == made.checkout and len(board.workspace_boards(workspace)) == 1
    assert len(_git(host.bare(name), "rev-list", "main").split()) == before + 1  # folded once


def test_a_fold_that_clashes_keeps_both_boards_and_backs_off(workspace, host, tmp_path):
    """An ID already in the adopted brain refuses the fold whole: both boards stay listed, no row lost."""

    made = _promoted(workspace)
    name = brain_naming.brain_repo_name(workspace)
    _commit_row(made.checkout, "WORK-SAMEAA", push=True)
    _become_a_second_machine(workspace, tmp_path)
    slots_file = workspace_slots_path(workspace)
    declared = slots_file.read_text(encoding="utf-8")
    slots_file.unlink()
    host.connected = False
    local = default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    _commit_row(local.checkout, "WORK-SAMEAA", push=False)
    slots_file.write_text(declared, encoding="utf-8")
    default_brain.ensure_default_brain(workspace, issued_at=LATER)
    assert [b.is_default for b in board.workspace_boards(workspace)] == [False, True]
    assert _record(workspace)["fold_refused"]["reason"] == "id_exists"
    assert "WORK-SAMEAA" in board.ids_in_brain(board.default_board(workspace))
    assert _git(host.bare(name), "show", f"main:{QUEUE_NOTE_PATH}").count("`WORK-SAMEAA`") == 1


def test_the_writer_pushes_to_the_promoted_brain(workspace, host):
    from agent_runtime.work import sync as work_sync
    from agent_runtime.work import Op, RowRef
    from agent_runtime.work import OPERATOR, RowOp

    made = _promoted(workspace)
    raw = "- **`WORK-PUSHAA` — pushed** · READY 2026-10-19"
    receipt = work_sync.writer_for(made).apply(RowOp(RowRef("brain", QUEUE_NOTE_PATH, "WORK-PUSHAA"), Op.APPEND,
                                                      OPERATOR, "req-push-1", {"rows": [raw], "files": {}}))
    assert receipt.pushed
    assert "WORK-PUSHAA" in _git(host.bare(brain_naming.brain_repo_name(workspace)), "show", f"main:{QUEUE_NOTE_PATH}")


def test_create_brain_promote_is_the_manual_door(workspace, host):
    from types import SimpleNamespace

    from agent_runtime.work import store as work_store

    host.connected = False
    default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    scope = SimpleNamespace(workspace_id=workspace)
    with pytest.raises(WorkRefused) as refused:
        work_store.create_brain(scope, {"request_id": "r-1", "promote": True}, "operator")
    assert refused.value.reason is Reason.NEEDS_GIT_ACCOUNT
    host.connected = True
    reply = work_store.create_brain(scope, {"request_id": "r-2", "promote": True}, "operator")
    assert reply["promotion"]["outcome"] == "promoted" and reply["promotion"]["declaration"] == {"state": "declared"}
    assert reply["board"]["slot"] == "brain" and reply["receipt"]["promote"] is True
    again = work_store.create_brain(scope, {"request_id": "r-3", "promote": True}, "operator")
    assert again["promotion"]["outcome"] == "already"


def test_two_workspaces_promoting_keep_their_own_brain(workspace, host):
    """RT-SLOT-ROOT-NAME-GLOBAL (plan work-slot-roots-per-workspace-2026-10-21 R4): each promotion binds slot
    ``brain`` for its own workspace. Killing mutation: ``bind`` writing the global ``roots.brain`` — the second
    promotion repoints the first workspace's board at the second workspace's brain."""

    from agent_runtime.store import WorkspaceStore

    other = WorkspaceStore().create(name="Second workspace").id
    _promoted(workspace, LATER)
    _promoted(other, LATER)
    assert len(host.created) == 2
    for ws in (workspace, other):
        assert _record(ws)["declaration"] == {"state": "declared"}
        assert bound_path("brain", workspace_id=ws) == default_brain_dir(ws)
        (declared,) = [b for b in board.declared_boards(ws) if b.slot == "brain"]
        assert declared.read_root == default_brain_dir(ws) and board.has_brain_here(declared)
        assert board.default_board(ws) is None


def _leave_a_connected_realm(ws, host) -> tuple[str, object, str, str]:
    """:func:`_connected_realm`, then left through ``make_realm_local``: ``(team url, team bare repo, brain HEAD,
    team tip)`` as they were before the leave."""
    from agent_runtime.realms import make_realm_local
    from agent_runtime.realm_kit import RealmRevokedReason

    realm, url, team = _connected_realm(ws, host)
    history, team_tip = _git(default_brain_dir(ws), "rev-parse", "HEAD"), _git(team, "rev-parse", "main")
    assert make_realm_local(realm.id, RealmRevokedReason.MEMBERSHIP_LEFT)[1] is True
    return url, team, history, team_tip


def _connected_realm(ws, host) -> tuple[object, str, object]:
    """The brain promoted to the team's repository (two repositories): ``(realm, team url, team bare repo)``."""
    from agent_runtime.store import RealmStore, WorkspaceStore

    _promoted(ws)
    url = _record(ws)["remote_url"]
    team = host.bare(brain_naming.brain_repo_name(ws))
    realm = RealmStore().create(name="Team", server_id="srv_team")
    item = WorkspaceStore().get(ws)
    item.realm_id = realm.id
    WorkspaceStore().save(item)
    realm = RealmStore().get(realm.id)
    realm.workspace_ids = [ws]
    RealmStore().save(realm)
    return realm, url, team


def test_a_left_realms_promoted_brain_pushes_nowhere(workspace, host):
    """RT-LEFT-REALM-BRAIN-STILL-PUSHES-TO-THE-TEAM. A workspace brain promoted to the team's shared task repository
    kept that repository as its remote after the member left the server (``make_realm_local`` dropped only the
    realm's own sync address), so Work written in the local copy was pushed to the team. Through
    ``make_realm_local``, with two repositories (the brain, the team's): the brain loses the remote and keeps its
    history, the declared slot ``brain`` is tombstoned, the board is the local default board, and a Work write
    commits here and leaves the team's repository where it was.

    Mutation: skip the ``remote remove`` in ``detach_left_remote`` -> the brain still names the team's
    repository as ``origin``, red; drop ``_detach_brains`` from ``make_realm_local`` -> the same, red (both
    recorded in the commit)."""
    from agent_runtime.work import sync as work_sync
    from agent_runtime.work import Op, RowRef
    from agent_runtime.work import OPERATOR, RowOp

    url, team, history, team_tip = _leave_a_connected_realm(workspace, host)
    root = default_brain_dir(workspace)

    assert _git(root, "remote").strip() == ""
    assert _git(root, "rev-parse", "HEAD") == history
    record = _record(workspace)
    assert (record["remote_url"], record["declaration"]) == (None, None)
    assert record["left_remote"]["url"] == url
    assert "brain" not in workspace_slots.live_slots(load_document(workspace))
    [listed] = [b for b in board.workspace_boards(workspace) if b.slot == "brain"]
    assert listed.is_default and listed.local and listed.clone_url is None
    raw = "- **`WORK-LOCALA` — written in the local copy** · READY 2026-11-12"
    receipt = work_sync.writer_for(listed).apply(RowOp(RowRef("brain", QUEUE_NOTE_PATH, "WORK-LOCALA"), Op.APPEND,
                                                        OPERATOR, "req-left-1", {"rows": [raw], "files": {}}))
    assert receipt.pushed is False
    assert "WORK-LOCALA" in _git(root, "show", f"main:{QUEUE_NOTE_PATH}")
    assert _git(team, "rev-parse", "main") == team_tip
    assert brain_remote.detach_left_remote(workspace, at=LATER) is None  # a replay finds nothing to let go


@pytest.mark.parametrize(("computer", "reason"), [
    ("made the board", "membership_left"), ("joined it", "membership_kicked"), ("joined it", "realm_deleted"),
    ("joined it in a folder of its own", "membership_left"), ("joined it and made another", "membership_left"),
    ("never opened it", "membership_left")])
def test_a_leave_keeps_new_work_here_and_a_second_call_finishes_it(workspace, host, tmp_path, computer, reason):
    """Through ``runtime.realm.revoked``, while another workspace's record cannot be read: the call answers an error,
    Work written next stays on this machine and the realm waits, still bound. Once the record reads, the same call
    finishes the leave; it finishes a realm saved as local that owes no ids of its own as well. The same on the
    computer that made the shared repository and on one that joined it; a folder the person had already keeps its
    other remotes, and the board stays in it. A press of the board meanwhile joins and sends nothing, also when the
    realm writes the same address another way; a second repository its record names is let go of too, and the task
    only that one had stays listed."""
    from agent_runtime.realm_kit import read_rekey_journal
    from agent_runtime.realm_kit.rekey_journal import rekey_journal_path
    from agent_runtime.serve_methods import serve_rpc
    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.store.locations import workspace_path
    from agent_runtime.work import OPERATOR, Op, RowOp, RowRef
    from agent_runtime.work import sync as work_sync
    from tests.agent_runtime.realm_reviews import reviewed

    realm, url, team = _connected_realm(workspace, host)
    root = default_brain_dir(workspace)
    if computer != "made the board":
        _become_a_second_machine(workspace, tmp_path)
        if computer == "never opened it":
            pass
        elif computer == "joined it":
            default_brain.ensure_default_brain(workspace, issued_at=LATER)
        else:
            root = tmp_path / "mine"
            subprocess.run(["git", "clone", "-q", url, str(root)], check=True, capture_output=True)
            _git(root, "remote", "add", "backup", str(tmp_path / "elsewhere.git"))
            bind_here(workspace, brain=root)
            if computer == "joined it and made another":
                other = tmp_path / "other"
                subprocess.run(["git", "clone", "-q", url, str(other)], check=True, capture_output=True)
                _git(other, "remote", "set-url", "origin", f"{url}-other")
                _commit_row(other, "WORK-OTHERA", push=False)
                brain_remote._write_binding(workspace, {
                    "slot": "brain", "path": str(other), "brain_dir": board.workspace_boards(workspace)[0].brain_dir, "default_branch": "main",
                    "remote_url": f"{url}-other", "declaration": {"state": "pending"}})
    remotes = _git(root, "remote").split() if root.exists() else []
    team_tip = _git(team, "rev-parse", "main")
    unreadable = workspace_path(WorkspaceStore().create(name="Elsewhere").id)
    good = unreadable.read_bytes()
    unreadable.write_text("{broken", encoding="utf-8")

    def leave():
        frame = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.realm.revoked", "params": reviewed(
            "runtime.realm.revoked", {"realm_id": realm.id, "reason": reason})})
        return frame.get("result")

    assert leave() is None
    default_brain.ensure_default_brain(workspace, issued_at=LATER)  # a press
    [listed] = [b for b in board.workspace_boards(workspace) if b.slot == "brain"]
    raw = "- **`WORK-LOCALA` — written after the leave** · READY 2026-11-12"
    receipt = work_sync.writer_for(listed).apply(RowOp(RowRef("brain", QUEUE_NOTE_PATH, "WORK-LOCALA"), Op.APPEND,
                                                        OPERATOR, "req-left-2", {"rows": [raw], "files": {}}))
    assert (receipt.pushed, _git(team, "rev-parse", "main")) == (False, team_tip)
    assert _git(root, "remote").split() == [name for name in remotes if name != "origin"]
    assert "WORK-LOCALA" in _git(root, "show", f"main:{QUEUE_NOTE_PATH}")
    assert RealmStore().get(realm.id).server_id == "srv_team"
    document = load_document(workspace)
    document["slots"]["brain"]["repo"]["clone_url"] = url + "/"
    workspace_slots.write_document(workspace, document)
    pressed = default_brain.ensure_default_brain(workspace, issued_at=LATER)
    assert (pressed.checkout, pressed.clone_url, _git(team, "rev-parse", "main")) == (root, None, team_tip)
    if computer == "joined it and made another":
        assert _git(tmp_path / "other", "remote").strip() == ""
        assert "WORK-OTHERA" in board.ids_in_brain(pressed)

    unreadable.write_bytes(good)
    assert leave()["became_local"] is True
    assert RealmStore().get(realm.id).server_id is None and _record(workspace)["left_remote"]["url"] == url
    # MUTATION: drop ``_unfinished`` and the realm below owes no ids of its own.
    rekey_journal_path(realm.id).unlink()
    assert leave()["became_local"] is False and read_rekey_journal(realm.id)["state"] == "owed"
    assert _git(team, "rev-parse", "main") == team_tip
    # The next press of the board finds the same one, not a new empty board.
    assert default_brain.ensure_default_brain(workspace, issued_at=LATER).checkout == root


def test_somebody_let_in_again_before_the_leave_was_finished(workspace, host, monkeypatch):
    """The board let go and the leave stopped there; then the server grants the realm again. The person's press joins
    the shared board as any computer does, with the one task written here since, and makes no second repository. A
    grant asked for before the let-go changes nothing."""
    from datetime import UTC, datetime, timedelta

    from agent_runtime.realms.membership import realm_adopt

    realm, url, team = _connected_realm(workspace, host)
    _commit_row(default_brain_dir(workspace), "WORK-SHAREA", push=True)
    left_at = datetime.now(UTC)
    brain_remote.detach_left_remote(workspace, at=left_at.isoformat())
    _commit_row(default_brain_dir(workspace), "WORK-SINCEA", push=False)
    tip = _git(team, "rev-parse", "main")
    monkeypatch.setattr(realm_adopt, "fetch_realm_grants",
                        lambda _: [{"id": realm.id, "server_id": "srv_team", "name": "Team",
                                      "git_url": "https://git.example/realm.git"}])

    def granted(at):
        monkeypatch.setattr(realm_adopt, "now", lambda: at)
        realm_adopt.adopt_realms(None)
        default_brain.ensure_default_brain(workspace, issued_at=LATER)
        return [(b.clone_url, b.bound_here) for b in board.workspace_boards(workspace)]

    assert granted(left_at - timedelta(seconds=1)) == [(None, True)] and _git(team, "rev-parse", "main") == tip
    assert granted(left_at + timedelta(seconds=1)) == [(url, True)] and len(host.created) == 1
    queue = _git(team, "show", f"main:{QUEUE_NOTE_PATH}")
    assert (queue.count("`WORK-SHAREA`"), queue.count("`WORK-SINCEA`")) == (1, 1)


def test_a_board_lets_go_after_the_write_under_way(workspace, host):
    """The let-go waits for a write that holds the board, so nothing is sent after it is said to be done.

    Mutation: let go without the board's admission -> the remote is gone while the write still runs, red."""
    import threading

    from agent_runtime.work import sync as work_sync

    _connected_realm(workspace, host)
    [listed] = [b for b in board.workspace_boards(workspace) if b.slot == "brain"]
    root, waiting = default_brain_dir(workspace), threading.Thread(
        target=brain_remote.detach_left_remote, args=(workspace,), kwargs={"at": LATER})
    with work_sync.writer_for(listed).admitted():
        waiting.start()
        waiting.join(0.4)
        assert waiting.is_alive() and _git(root, "remote").strip() == "origin"
    waiting.join(20)
    assert not waiting.is_alive() and _git(root, "remote").strip() == ""


def test_a_let_go_never_reaches_the_shared_realm(host, tmp_path, monkeypatch):
    """Alice's board, joined by Bob. Bob's lets go while the realm is still bound, and he publishes: Alice sends as
    before, and Dave, who joins after it, still finds the board to join.

    Mutation: call ``retire_left_slot`` from ``detach_left_remote`` -> Dave's workspace declares no board, red."""
    from agent_runtime.realm_sync import publish_realm_sync, pull_realm_sync
    from agent_runtime.store import WorkspaceStore
    from tests.agent_runtime.test_workspace_move_out_of_server_realm import _Team

    team = _Team(tmp_path, monkeypatch)
    shared = team.found("alice", "Team Realm", "srv_team")
    ws = WorkspaceStore().create(name="Roadmap", realm_id=shared.id).id
    _promoted(ws)
    publish_realm_sync(shared.id)

    def boards(member):
        team.be(member)
        return [(b.clone_url, b.bound_here) for b in board.workspace_boards(ws)]

    url = _record(ws)["remote_url"]
    team.join("bob", shared)
    default_brain.ensure_default_brain(ws, issued_at=LATER)
    assert boards("bob") == [(url, True)]
    assert brain_remote.detach_left_remote(ws, at=LATER) == url and boards("bob") == [(None, True)]
    publish_realm_sync(shared.id)
    team.be("alice")
    pull_realm_sync(shared.id)
    assert boards("alice") == [(url, True)]
    assert _git(default_brain_dir(ws), "config", "--get", "remote.origin.url").strip() == url
    team.join("dave", shared)
    assert boards("dave") == [(url, False)]


def test_a_left_realms_brain_stays_local_until_the_member_promotes_it(workspace, host, tmp_path):
    """RT-LEFT-REALM-BRAIN-PROMOTED-AGAIN-BEFORE-ITS-REKEY (owner 2026-11-12: "yes stay local because its related
    to the team its irreelvant to you alone"). After a leave on a connected machine (two repositories), the next
    ``ensure_default_brain`` used to promote the copy's brain to a private ``eternia-work-<slug>``: refused
    ``remote_exists`` every day on the account that made the team's repository, a new repository on any other.
    Now neither: nothing promotes on its own (RT-BRAIN-REMOTE-ONLY-WHEN-ASKED), and the left copy is not even
    offered a remote. The manual door still promotes it and clears ``left_remote``.

    Mutation (moved with ``_auto_promote``'s retirement, RT-BRAIN-REMOTE-ONLY-WHEN-ASKED): drop the ``left_remote``
    check in ``remote_state`` -> the left copy is offered (``remote_offered``), red. Keep ``left_remote`` on a
    manual promote -> red (seen: the hold still set after the promotion)."""
    url, team, _, team_tip = _leave_a_connected_realm(workspace, host)
    name = brain_naming.brain_repo_name(workspace)
    assert host.created == [name]

    made = default_brain.ensure_default_brain(workspace, issued_at=LATER)  # the account that made the team's repo
    assert made.is_default and made.local and made.clone_url is None
    record = _record(workspace)
    assert record["left_remote"]["url"] == url and not record.get("remote_url")
    assert not record.get("promote_refused")
    assert brain_remote.remote_state(workspace) is None
    team.rename(tmp_path / "team-elsewhere.git")  # any other account: the name is free there
    default_brain.ensure_default_brain(workspace, issued_at=LATER)
    assert host.created == [name] and not _record(workspace).get("remote_url")

    promoted = brain_promotion.promote_default_brain(workspace, issued_at=LATER)  # the member asks
    assert promoted["outcome"] == "promoted" and host.created == [name, name]
    record = _record(workspace)
    assert record["remote_url"] == promoted["url"] and record["left_remote"] is None
    assert _git(tmp_path / "team-elsewhere.git", "rev-parse", "main") == team_tip  # the team's copy untouched
    assert default_brain.ensure_default_brain(workspace, issued_at=LATER).slot == "brain"
    assert host.created == [name, name]


def test_a_connected_machine_makes_no_repository_on_its_own_and_offers_one(workspace, host):
    """RT-BRAIN-REMOTE-ONLY-WHEN-ASKED (owner sitting 2026-11-02 on Eternia ``MC-BRAIN-MAKE-REMOTE-ON-GIT-CONNECT``:
    "never silent, never automatic"; seen 2026-11-12: QA serves made five ``eternia-work-*`` repositories in a
    signed-in account). With a connected (fake) account, making the brain and reading it again — directly and
    through ``capabilities`` as Eternia reads it — creates nothing and leaves no remote.

    Mutation: restore ``_auto_promote`` and its calls in ``ensure_default_brain`` -> ``host.created`` is
    ``[eternia-work-…]``, red."""
    from agent_runtime.work import service

    made = default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    default_brain.ensure_default_brain(workspace, issued_at=LATER)
    assert host.created == []
    assert service._brain_state(workspace, observe=False)["state"] == "present" and host.created == []
    assert made.is_default and made.local and made.clone_url is None
    assert _git(default_brain_dir(workspace), "remote").strip() == ""
    assert not _record(workspace).get("remote_url") and not _record(workspace).get("promote_refused")


def test_a_local_brain_on_a_connected_machine_is_offered_a_remote_under_its_login(workspace, host):
    """``remote_state`` says what a press would do: ``present`` + ``remote_offered`` + the login the private
    repository would be made under, which Eternia's "Make this brain remote" strip shows. Unconnected, it is
    still ``needs_git_account``.

    Mutation: return None in place of the ``remote_offered`` answer in ``remote_state`` -> red."""
    from agent_runtime.work import service

    default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    offered = {"state": "present", "reason": "remote_offered", "git_account": "octo",
               "repo_name": brain_naming.brain_repo_name(workspace)}
    assert brain_remote.remote_state(workspace) == offered
    assert service._brain_state(workspace, observe=False) == offered
    host.connected = False
    assert brain_remote.remote_state(workspace) == {"state": "present", "reason": "needs_git_account"}
    assert host.created == []


def test_an_offer_skips_a_name_the_login_already_has(workspace, host):
    """RT-BRAIN-REMOTE-OFFER-NAMES-A-FREE-REPOSITORY (Eternia ``MC-TASKS-BRAIN-OFFER-NAMES-A-REPOSITORY-THAT-ALREADY-EXISTS``,
    seen 2026-11-15: the offer named ``eternia-work-default``, which the login already had, and the press could only
    answer ``remote_exists``). With ``<name>`` and ``<name>-2`` already under the login (another machine's brains),
    the offer names ``<name>-3``, the press creates exactly that, and neither existing repository is touched.
    The offer is memoised (a second ``capabilities`` read asks GitHub nothing).

    Mutation: treat every name as free in ``free_brain_repo_name`` -> the offer names ``<name>``, red."""
    base = brain_naming.brain_repo_name(workspace)
    host.make(base)
    host.make(f"{base}-2")
    default_brain.ensure_default_brain(workspace, issued_at=ISSUED)
    offered = brain_remote.remote_state(workspace)
    assert offered["reason"] == "remote_offered" and offered["repo_name"] == f"{base}-3"
    probes = len(host.probed)
    assert brain_remote.remote_state(workspace)["repo_name"] == f"{base}-3" and len(host.probed) == probes
    promoted = brain_promotion.promote_default_brain(workspace, issued_at=ISSUED)
    assert host.created == [f"{base}-3"] and promoted["url"] == f"{HOST}{base}-3.git"
    for taken in (base, f"{base}-2"):
        assert _git(host.bare(taken), "for-each-ref").strip() == ""  # never adopted, nothing pushed
