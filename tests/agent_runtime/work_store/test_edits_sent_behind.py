"""A task edit is saved here and answered; its push comes behind it (``runtime.work.*``, owner 2026-12-27).

A bare origin, the person's checkout of it bound as the slot, and a teammate's clone. What a person must be able to trust:
the edit is there at once and stays through a restart, a lost network and a teammate's push, and one the board moved past
is said, not forced and not lost."""

from __future__ import annotations

import shutil
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.office import office_surface_path
from agent_runtime.vocabulary import git_cmd
from agent_runtime.work import WorkRefused, WorkScope, send_unsent
from agent_runtime.work.boards import listing, service, store
from agent_runtime.work.boards.work_store import writer as writer_module
from agent_runtime.work.boards.work_store import worktrees
from tests.waiting import wait_until

from work_store_support import bind_here, declare_slots, list_with_times, slot_decl

NOTE = "Harness_Brain/20 — Active Initiatives/q.md"
ROWS = [f"- **`RT-{name}` — the {name} task** · READY 2026-12-01\n" for name in "ABC"]
HEAD = "---\ntype: queue\nprogram: test\n---\n\n## Open\n\n"
LATER = "DEFERRED 2026-12-27: later"


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True, encoding="utf-8").stdout


@pytest.fixture(scope="module")
def seeded(tmp_path_factory) -> Path:
    """The remote every test starts from, made once and copied."""
    made, bare = tmp_path_factory.mktemp("seed") / "made", tmp_path_factory.mktemp("bare") / "origin.git"
    (made / NOTE).parent.mkdir(parents=True)
    (made / NOTE).write_text(HEAD + "".join(ROWS), encoding="utf-8", newline="\n")
    git("init", "-q", "-b", "main", cwd=made)
    git("add", "-A", cwd=made)
    git("commit", "-q", "-m", "seed", cwd=made)
    git("clone", "-q", "--bare", str(made), str(bare), cwd=made)
    git("remote", "remove", "origin", cwd=bare)
    return bare


@pytest.fixture
def desk(tmp_path, workspace, monkeypatch, seeded):
    origin, mate, clone = (tmp_path / name for name in ("origin.git", "mate", "clone"))
    shutil.copytree(seeded, origin)
    git("clone", "-q", str(origin), str(mate), cwd=tmp_path)
    git("clone", "-q", str(origin), str(clone), cwd=tmp_path)
    declare_slots(workspace, slot_decl("hermes"))
    bind_here(workspace, hermes=clone)
    office_surface_path(workspace).parent.mkdir(parents=True, exist_ok=True)
    office_surface_path(workspace).write_text("{}", encoding="utf-8")
    scope = WorkScope("install", workspace)
    monkeypatch.setattr(writer_module, "SEND_AGAIN_SECONDS", (0.05, 0.1))
    gate = threading.Event()
    gate.set()
    pushes: list = []
    answers: list = []
    asked: list = []
    silent = threading.Event()  # cleared: the remote answers nothing
    silent.set()
    real = git_cmd.run_git

    def run(args, *rest, **kwargs):
        if args[0] in ("ls-remote", "fetch", "push"):
            asked.append(args[0])
            assert silent.wait(20)
        if args[0] == "push":
            pushes.append(args)
            assert gate.wait(20)
            if answers:
                return subprocess.CompletedProcess(args, 128, "", answers[0])
        return real(args, *rest, **kwargs)

    monkeypatch.setattr(git_cmd, "run_git", run)

    def status(name: str, request: str, segment: str = LATER) -> dict:
        return store.set_status(scope, {"slot": "hermes", "task_id": f"RT-{name}", "status": segment,
                                        "request_id": request}, "operator")

    def board(**params) -> dict:
        return listing.list_work(scope, params)["boards"][0]

    def mates(old: str, new: str, also: dict[str, str] | None = None) -> None:
        git("pull", "-q", "--ff-only", "origin", "main", cwd=mate)
        note = mate / NOTE
        text = note.read_text(encoding="utf-8")
        assert old in text
        note.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
        for name, body in (also or {}).items():
            (mate / name).parent.mkdir(parents=True, exist_ok=True)
            (mate / name).write_text(body, encoding="utf-8", newline="\n")
        git("add", "-A", cwd=mate)
        git("commit", "-q", "-m", "a teammate's", cwd=mate)
        git("push", "-q", "origin", "HEAD:main", cwd=mate)

    def sent() -> str:
        wait_until(lambda: board(observe=True)["unsent"]["count"] == 0, timeout=20)
        return git("show", f"main:{NOTE}", cwd=origin)

    yield SimpleNamespace(scope=scope, origin=origin, clone=clone, gate=gate, pushes=pushes, asked=asked, silent=silent, answers=answers,
                          status=status, board=board, mates=mates, sent=sent, remote=lambda: git("show", f"main:{NOTE}", cwd=origin))
    gate.set()
    silent.set()
    wait_until(lambda: not any(job.alive for job in writer_module._SENDING.values()), timeout=20)


def _branch(desk) -> str:
    return git("for-each-ref", "--format=%(refname:short)", "refs/heads/work", cwd=desk.clone).strip()


def _rows(board: dict) -> dict[str, str]:
    return {row["id"]: row["status"] for queue in board["queues"] for row in queue["rows"]}


def test_an_edit_is_answered_before_its_push(desk):
    desk.gate.clear()
    answer = desk.status("A", "r1")
    assert answer["task"]["status"] == "DEFERRED" and answer["receipt"]["pushed"] is False
    seen = desk.board()
    assert _rows(seen)["RT-A"] == "DEFERRED"
    assert (seen["unsent"]["count"], seen["unsent"]["state"], seen["unsent"]["attention"]) == (1, "sending", [])
    assert seen["unsent"]["since"]
    # An observation right after the save is current: Eternia fetches when it is not.
    # MUTATION: ask ``at_tip`` whether HEAD is the tip itself -> stale, red.
    observed = listing.list_work(desk.scope, {"observe": True})
    assert observed["stale"] is False and _rows(observed["boards"][0])["RT-A"] == "DEFERRED"
    assert observed["boards"][0]["queues"][0]["rows"][0]["board"]["offers"]["edit"]["offered"] is True
    # The same request again is the same edit, still to be sent; the next edit does not wait for the push either.
    again = desk.status("A", "r1")["receipt"]
    assert (again["replayed"], again["pushed"], again["commit"]) == (True, False, answer["receipt"]["commit"])
    desk.status("B", "r2")
    assert LATER not in desk.remote()
    desk.gate.set()
    assert desk.sent().count(LATER) == 2
    assert desk.status("A", "r1")["receipt"]["pushed"] is True


def _claim(desk, task_id: str) -> dict:
    from tests.agent_runtime.persona_instance_mint import mint_instance

    turns = SimpleNamespace(claimant=lambda instance, branch=None: f"persona:{instance} on box",
                            refusal=lambda *a: None, start=lambda *a, **k: None)
    return store.claim(desk.scope, {"slot": "hermes", "task_id": task_id, "who": f"persona:{mint_instance('alice').id}",
                                    "request_id": f"c-{task_id}", "_turns": turns}, "operator")


def test_an_edit_waits_for_no_remote(desk, monkeypatch):
    """The remote never answers: every write that claims nothing is committed and answered while the first one's push is
    still asking it, and a claim is refused. MUTATION: hold the admission while the sender fetches -> red."""
    desk.board()
    desk.asked.clear()
    desk.silent.clear()
    where = {"slot": "hermes", "task_id": "RT-B"}
    desk.status("A", "r1")
    wait_until(lambda: desk.asked == ["ls-remote"], timeout=20)
    store.move(desk.scope, {**where, "to": "DEFERRED", "request_id": "r2"}, "operator")
    store.lend_skills(desk.scope, {**where, "skills": ["qa"], "request_id": "r3"}, "operator")
    made = store.start(desk.scope, {"slot": "hermes", "title": "One more", "request_id": "r4"}, "operator")["task"]["id"]
    store.done(desk.scope, {"slot": "hermes", "task_id": "RT-C", "result": "did it", "request_id": "r5"}, "operator")
    kept = desk.board(observe=True)
    assert desk.asked == ["ls-remote"] and kept["unsent"]["count"] == 5
    assert _rows(kept)["RT-A"] == _rows(kept)["RT-B"] == "DEFERRED" and "RT-C" not in _rows(kept)
    with monkeypatch.context() as short, pytest.raises(WorkRefused) as refused:
        short.setattr(worktrees, "ASK_REMOTE_SECONDS", 0.2)
        _claim(desk, "RT-A")
    assert refused.value.reason == "fetch_failed"
    desk.silent.set()
    assert "`RT-C`" not in desk.sent()
    wait_until(lambda: not any(job.alive for job in writer_module._SENDING.values()), timeout=20)
    desk.asked.clear()
    assert _claim(desk, made)["receipt"]["pushed"] is True and desk.asked == ["ls-remote", "push"]


def test_an_edit_a_restart_cut_off_is_sent_at_the_next_start(desk, monkeypatch):
    """MUTATION: reset to the tip whatever waits -> the edit is gone from the list and never sent, red."""
    with monkeypatch.context() as stopped:
        stopped.setattr(writer_module.Writer, "send_soon", lambda self, **_: None)
        desk.status("A", "r1")
        assert _rows(desk.board())["RT-A"] == "DEFERRED" and desk.pushes == []
    send_unsent()
    assert LATER in desk.sent()


def test_a_teammates_push_first_and_every_edit_still_lands(desk, monkeypatch):
    """The teammate changed the row beside, and added one where ours was added.
    MUTATION: compare whole notes, not rows, in ``_merge_rows`` -> attention, red;
    take the note that was in use once for the remote's refusal -> never sent, red."""
    desk.gate.clear()
    desk.status("B", "r1")
    desk.status("B", "r2", "READY 2026-12-27")
    made = store.start(desk.scope, {"slot": "hermes", "title": "One more", "request_id": "r3"}, "operator")["task"]["id"]
    desk.mates(ROWS[2], ROWS[2].replace("READY", "DEFERRED") + "- **`RT-D` — a fourth** · READY 2026-12-01\n")
    head = git("rev-parse", "HEAD", cwd=desk.clone)
    in_use, again = [PermissionError(13, "Access is denied")], writer_module.Writer._make_again

    def make_again(self, commit):
        if in_use:
            raise in_use.pop()
        again(self, commit)

    monkeypatch.setattr(writer_module.Writer, "_make_again", make_again)
    desk.gate.set()
    text = desk.sent()
    assert "`RT-B` — the B task** · READY 2026-12-27" in text and "`RT-C` — the C task** · DEFERRED" in text
    assert "`RT-D`" in text and f"`{made}`" in text
    assert desk.board()["unsent"]["attention"] == []
    log = git("log", "--reverse", "--format=%s", "main", cwd=desk.origin).splitlines()
    assert [line.split()[1] for line in log if line.startswith("work: ")] == ["set_status", "set_status", "append"]
    assert git("rev-parse", "HEAD", cwd=desk.clone) == head and git("status", "--porcelain", cwd=desk.clone) == ""


def test_an_edit_the_board_moved_past_waits_for_the_person(desk):
    desk.gate.clear()
    desk.status("A", "r1")
    desk.status("C", "r2")
    desk.mates(ROWS[0], ROWS[0].rstrip("\n") + " · **TAKEN 2026-12-27 lane-x on box as me in tree**\n")
    desk.gate.set()
    text = desk.sent()
    assert "`RT-A` — the A task** · READY 2026-12-01 · **TAKEN" in text and f"`RT-C` — the C task** · {LATER}" in text
    (kept,) = desk.board()["unsent"]["attention"]
    assert {key: kept[key] for key in ("row_id", "title", "action", "reason")} == {
        "row_id": "RT-A", "title": "the A task", "action": "set_status", "reason": "already_taken"}
    with pytest.raises(WorkRefused) as refused:
        desk.status("A", "r1")
    assert refused.value.reason == "already_taken"
    # Kept until the person lets it go.
    # MUTATION: drop ``unsent.dismiss`` from ``service._WRITES`` -> KeyError, red.
    answer = service._WRITES["unsent.dismiss"](desk.scope, {"board": "hermes", "id": kept["id"]}, "operator")
    assert answer["unsent"]["attention"] == [] and desk.board()["unsent"]["attention"] == []


def test_a_process_that_died_while_edits_were_put_on_a_new_tip_loses_none(desk, monkeypatch):
    """Two edits wait, one of them a close; the teammate closed a task into the same month file. The process dies between
    the two. MUTATION: put each on the branch as it goes -> the second is lost, red."""
    with monkeypatch.context() as stopped:
        stopped.setattr(writer_module.Writer, "send_soon", lambda self, **_: None)
        desk.status("A", "r1")
        store.close(desk.scope, {"slot": "hermes", "task_id": "RT-C", "line": ROWS[2].rstrip(), "result": "ours",
                                 "request_id": "r2"}, "operator")
        (month,) = git("-c", "core.quotePath=false", "log", "-1", "--format=", "--name-only", "--diff-filter=A", _branch(desk), cwd=desk.clone).splitlines()
        text = git("show", f"{_branch(desk)}:{month}", cwd=desk.clone)
        desk.mates(ROWS[1], "", also={month: text.replace("RT-C", "RT-B").replace("the C task", "the B task")})
        real = writer_module.Writer._make_again
        done: list = []

        def dies(self, commit):
            if done:
                raise KeyboardInterrupt
            real(self, commit)
            done.append(commit)

        stopped.setattr(writer_module.Writer, "_make_again", dies)
        with pytest.raises(KeyboardInterrupt):
            desk.board()
    send_unsent()
    text = desk.sent()
    assert LATER in text and "`RT-B`" not in text and "`RT-C`" not in text
    archived = git("show", f"main:{month}", cwd=desk.origin)
    assert "`RT-B`" in archived and "`RT-C`" in archived and desk.board()["unsent"]["attention"] == []


def test_a_row_closed_twice_in_a_month_keeps_both_its_lines():
    """MUTATION: tell rows apart by ID alone -> the first closing is overwritten, red."""
    first, again, theirs = (ROWS[0].replace("2026-12-01", day) for day in ("2026-12-02", "2026-12-03", "2026-12-04"))
    theirs = theirs.replace("RT-A", "RT-B")
    assert writer_module._merge_rows(HEAD + first, HEAD + first + again, HEAD + first + theirs) == (
        HEAD + first + theirs + again)


def test_a_claim_is_pushed_before_its_answer_and_one_claimer_wins(desk, monkeypatch):
    """MUTATION: apply a claim ``later`` too -> both claimers are answered, red."""
    with monkeypatch.context() as stopped:
        stopped.setattr(writer_module.Writer, "send_soon", lambda self, **_: None)
        desk.status("C", "r1")
    assert _claim(desk, "RT-A")["receipt"]["pushed"] is True
    assert "persona:" in desk.remote() and LATER in desk.remote()  # what waited went first
    sync = writer_module.Writer.sync

    def beaten(self, **kwargs):
        out = sync(self, **kwargs)
        if threading.current_thread() is threading.main_thread() and "lane-x" not in desk.remote():
            desk.mates(ROWS[1], ROWS[1].rstrip("\n") + " · **TAKEN 2026-12-27 lane-x on box as me in tree**\n")
        return out

    monkeypatch.setattr(writer_module.Writer, "sync", beaten)
    with pytest.raises(WorkRefused) as lost:
        _claim(desk, "RT-B")
    assert lost.value.reason == "row_changed" and desk.remote().count("**TAKEN") == 2
    assert desk.board()["unsent"] | {"since": None} == writer_module.NOTHING_UNSENT


def test_offline_edits_wait_and_go_once_the_remote_is_back(desk):
    desk.board()
    git("remote", "set-url", "origin", str(desk.origin.with_name("nowhere.git")), cwd=desk.clone)
    assert desk.status("A", "r1")["receipt"]["pushed"] is False
    wait_until(lambda: desk.board(observe=True)["unsent"]["state"] == "waiting", timeout=20)
    offline = desk.board()
    assert _rows(offline)["RT-A"] == "DEFERRED" and offline["refused"]["reason"] == "fetch_failed"
    assert (offline["unsent"]["count"], offline["unsent"]["reason"]) == (1, "fetch_failed")
    git("remote", "set-url", "origin", str(desk.origin), cwd=desk.clone)
    assert LATER in desk.sent()  # nobody asked for it


def test_a_refused_sign_in_is_said_at_once_and_waits_for_the_person(desk):
    """MUTATION: try every failure again -> more than one push, red."""
    desk.answers.append("fatal: Authentication failed for 'https://example.com/x.git/'")
    desk.status("A", "r1")
    wait_until(lambda: desk.board()["unsent"]["state"] == "failed", timeout=20)
    assert desk.board()["unsent"]["reason"] == "push_refused" and len(desk.pushes) == 1
    desk.answers.clear()
    assert service._WRITES["unsent.retry"](desk.scope, {"board": "hermes"}, "operator")["unsent"]["state"] == "sending"
    assert LATER in desk.sent()


def test_an_open_board_hears_a_teammates_rows_its_times_and_what_is_unsent(desk):
    """``runtime.lists.changed {kind: boards}``, read off the event log as the serve's follower reads it.
    MUTATION: drop any one ``tell`` -> its word is not heard, red; tell of every sync -> a quiet board is told, red."""
    from agent_runtime.serve.socket.list_changes import _list_move
    from agent_runtime.store import EventLog

    def heard() -> list[str]:
        moves = [_list_move(event) for _, event in EventLog().iter_from_offset(0)]
        told = [facts for kind, facts in filter(None, moves) if kind == "boards"]
        assert {facts["workspace_id"] for facts in told} <= {desk.scope.workspace_id}
        return [facts["change"] for facts in told]

    list_with_times(lambda: listing.list_work(desk.scope, {}))
    wait_until(lambda: heard() == ["times"], timeout=20)
    desk.board()
    assert heard() == ["times"]
    desk.mates(ROWS[1], ROWS[1].replace("READY", "DEFERRED"))
    assert "rows" not in heard()  # nobody looked: nothing is fetched
    desk.board()
    wait_until(lambda: sorted(heard()) == ["rows", "times", "times"], timeout=20)
    desk.status("A", "r1")
    desk.sent()
    wait_until(lambda: heard().count("unsent") == 2, timeout=20)  # saved here, then sent


def test_an_observation_asks_git_for_no_history_it_has_read(desk, monkeypatch):
    """Opening the history is what made it slow; what it says of the same commits cannot change, and new ones are counted.
    MUTATION: keep no answer in ``history`` -> asked again, red; key it by the verb alone -> behind stays 2, red."""
    desk.status("A", "r1")
    desk.sent()

    def mate_pushes(old: str, new: str) -> None:
        desk.mates(old, new)
        git("fetch", "-q", "origin", cwd=desk.clone)

    mate_pushes(ROWS[1], ROWS[1].replace("READY", "DEFERRED"))
    first = desk.board(observe=True)
    assert (first["sync"]["behind"], first["sync"]["ahead"], first["sync"]["dirty"]) == (2, 0, False)
    verbs: list[str] = []
    run = git_cmd.run_git

    def heard(args, *rest, **kwargs):
        verbs.append(args[0])
        return run(args, *rest, **kwargs)

    with monkeypatch.context() as listening:
        listening.setattr(git_cmd, "run_git", heard)
        again = desk.board(observe=True)
    assert verbs and not {"log", "rev-list", "merge-base"} & set(verbs)
    assert {**again["sync"], "checked_at": None} == {**first["sync"], "checked_at": None}
    mate_pushes(ROWS[2], ROWS[2].replace("READY", "DEFERRED"))
    assert desk.board(observe=True)["sync"]["behind"] == 3
