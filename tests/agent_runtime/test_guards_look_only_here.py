"""Security: a guard that reads an agent's command looks only at this computer's folders, and still finds what it found.

Windows' rules run here through ``ntpath``, with the looks at the disk written down instead of made."""

from __future__ import annotations

import ntpath
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.public_access import turn_flags
from agent_runtime.tool_guards import execution_scope, flutter_build_guard, path_identity, saved_keys
from agent_runtime.tool_guards.self_repo_guard_vars import expand_target, is_unresolved
from approval.detection.self_repo_guard import detect_self_repo_git_mutation

HOME = "C:\\Users\\neko\\.hermes"
PROJECT = "C:\\work\\project"


@pytest.fixture
def windows(monkeypatch):
    """Where the guards looked; ``links`` is what is there and leads somewhere else."""
    looked, links = [], {PROJECT + "\\link": HOME + "\\.env"}
    paths = SimpleNamespace(**{name: getattr(ntpath, name) for name in dir(ntpath) if not name.startswith("__")})
    paths.lexists = lambda path: looked.append(path) or path in links
    paths.realpath = lambda path: looked.append(path) or links.get(path, path)
    system = SimpleNamespace(**{name: getattr(os, name) for name in dir(os) if not name.startswith("__")})
    system.name, system.sep, system.path = "nt", "\\", paths
    monkeypatch.setenv("USERPROFILE", "C:\\Users\\neko")
    monkeypatch.setattr(path_identity, "_IS_WINDOWS", True)
    monkeypatch.setattr("agent.file_safety.os_family", lambda: "win32")
    for module in (saved_keys, execution_scope, path_identity):
        monkeypatch.setattr(module, "os", system)
    monkeypatch.setattr("agent.file_safety.os", system)
    return SimpleNamespace(looked=looked, links=links)


def _opens(*words, folder=PROJECT):
    keys = saved_keys.SavedKeys()
    keys.__dict__["_stores"] = (frozenset({(HOME + "\\.env").casefold(), "\\\\files\\neko\\.hermes\\.env"}),
                                ((HOME + "\\mcp-tokens").casefold(),))
    return keys.opened_by(words, (), folder, piped=False, fed=False)


ELSEWHERE = ["\\\\far\\share\\x", "//far/share/x", "/\\far\\share\\x", "\\/far/share/x", "\\\\?\\UNC\\far\\share\\x", "//?/UNC/far/share/x",
             "\\\\.\\UNC\\far\\share\\x", "\\\\?\\GLOBALROOT\\x", "\\\\?\\C:\\x", "\\\\far\\share\\a\\..\\x"]
#: A word with one of them in it, and the usual ones that were taken for one.
AROUND = ["{}", "--file={}", "-Fa=@{}", "-T{}", "a:{}", "a,{}", "{}:/data", "{}\\*.json", "x=a,b:{}"]


@pytest.mark.parametrize("program", ["cat", "python3", "grep", "tar"])
def test_such_a_word_is_compared_as_written(windows, program):
    """MUTATION: drop ``only_as_written`` from ``_spellings`` and each of them is looked up."""
    for place in ELSEWHERE:
        for around in AROUND:
            assert not _opens(program, "-r", "x", around.format(place))
    assert [path for path in windows.looked if path_identity.only_as_written(path)] == []


def test_a_folder_elsewhere_is_not_looked_into(windows):
    assert not _opens("cat", "notes.md", folder="\\\\far\\share")
    assert not _opens("grep", "-r", "x", ".", folder="\\\\far\\share")
    assert windows.looked == []


def test_an_address_and_a_drive_are_no_list(windows):
    """MUTATION: split at each colon again and what stands behind it is looked up by itself."""
    for word in ("https://far.test/share/x", "HTTP://far.test/x", "D:\\\\wt\\\\..", "D:/wt/x", "--file=D:\\wt\\x", "@D:\\wt\\x"):
        assert list(saved_keys._paths(word, False))[1:] in (
            [""], ["", ""], ["D:\\\\wt\\\\..", ""], ["D:/wt/x", ""], ["--file", "", "D:\\wt\\x", ""], ["D:\\wt\\x", ""]), word
        _opens("cat", word)
    assert {ntpath.splitdrive(path)[0] for path in windows.looked} <= {"C:", "D:"}


KEY = HOME + "\\.env"


@pytest.mark.parametrize("word", [
    KEY, KEY.replace("\\", "/"), KEY.upper(), f"--file={KEY}", f"-Fa=@{KEY}", f"-T{KEY}", f"@{KEY}", f"a:{KEY}", f"a,{KEY}", f"{KEY}:/data",
    f"x=a,b:{KEY}", f"file:///{KEY}", "file:///C:/Users/neko/.hermes/.env", "file://localhost/C:/Users/neko/.hermes/.env", "~/.hermes/.env",
    "..\\..\\Users\\neko\\.hermes\\.env", "\\Users\\neko\\.hermes\\.env", "link", "--file=link", "a:link", HOME + "\\mcp-tokens\\x.json",
    HOME + "\\.e*", "\\\\?\\" + KEY, "\\\\localhost\\C$\\Users\\neko\\.hermes\\.env", "\\\\files\\neko\\.hermes\\.env",
    "//files/neko/.hermes/.env", f"https://x.test/?f={KEY}", f"https://x.test,{KEY}",
])
def test_a_key_named_in_any_of_them_is_found(windows, word):
    assert _opens("cat", word)
    assert [path for path in windows.looked if path_identity.only_as_written(path)] == []


def test_a_list_is_still_taken_apart():
    for word, parts in (("a:b", ["a", "b"]), ("--file=x", ["--file", "x"]), ("a,b=@c", ["a", "b", "c"]), ("v:/home/a", ["v", "/home/a"]),
                        ("file:///home/a", ["file", "///home/a"])):
        assert list(saved_keys._paths(word, False))[1:] == parts


def test_the_settings_are_not_looked_for_elsewhere(windows):
    for place in ELSEWHERE:
        assert execution_scope.where_it_leads(place) == ntpath.normpath(place)
    assert windows.looked == []
    assert execution_scope.where_it_leads(PROJECT + "\\link") == KEY


def test_two_paths_that_begin_with_two_separators_are_compared_as_written(windows):
    assert path_identity.denotes_same_file("\\\\Far\\share\\x", "//far/share/a/../x")
    assert not path_identity.denotes_same_file("\\\\far\\share\\x", "\\\\far\\share\\y")
    assert windows.looked == []


@pytest.mark.skipif(os.name == "nt", reason="on Windows two separators begin no path of this computer")
def test_two_separators_are_an_ordinary_path_here(tmp_path):
    (tmp_path / "link").symlink_to(tmp_path / "there")
    assert not path_identity.only_as_written(f"/{tmp_path}")
    assert execution_scope.where_it_leads(f"/{tmp_path}/link") == str(tmp_path / "there")


@pytest.fixture
def looks(monkeypatch):
    """Where ``pathlib`` and ``realpath`` looked, with the rule for Windows on."""
    looked = []
    monkeypatch.setattr(path_identity, "_IS_WINDOWS", True)

    def noted(owner, name):
        real = getattr(owner, name)
        monkeypatch.setattr(owner, name, lambda path, *more, **named: looked.append(str(path)) or real(path, *more, **named))

    for name in ("exists", "is_dir", "iterdir", "resolve"):
        noted(Path, name)
    noted(os.path, "realpath")
    return looked


def test_a_build_elsewhere_is_judged_as_written(looks, monkeypatch):
    monkeypatch.setattr(flutter_build_guard, "primary_launcher_root", lambda: Path("//files/Launcher"))
    monkeypatch.setattr("psutil.process_iter", lambda _fields: [SimpleNamespace(
        info={"pid": 7, "exe": "//far/app/build/windows/x64/runner/Debug/app.exe"})])

    def refused(folder, mode="debug"):
        return flutter_build_guard.flutter_build_refusal(
            "terminal", {"command": f"cd {folder} && flutter build windows --{mode}", "workdir": "/"})

    assert "primary Launcher checkout" in refused("//files/Launcher/packages/a")
    assert "process 7" in refused("//far/app")
    assert refused("//far/app", "release") is None and refused("//far/other") is None
    assert [path for path in looks if path.startswith("//")] == []


def test_a_file_elsewhere_is_judged_as_written_for_somebody_elses_turn(looks, monkeypatch, tmp_path):
    monkeypatch.setattr(turn_flags, "_roots", lambda: (str(tmp_path), str(tmp_path / "store")))
    assert not turn_flags._is_secret_path("//far/share/notes.md")
    assert turn_flags._is_secret_path("//far/share/serve_auth_token")
    assert [path for path in looks if path.startswith("//")] == []
    assert turn_flags._is_secret_path(str(tmp_path / "x" / ".." / ".env"))


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "repo/sub").mkdir(parents=True)
    (tmp_path / "other/sub").mkdir(parents=True)
    return tmp_path / "repo"


def test_a_target_elsewhere_is_one_the_guard_cannot_know(looks, repo):
    def refused(command, cwd):
        return detect_self_repo_git_mutation(command, str(cwd), source_root=repo)[0]

    for command in ("cd //far/share && git reset --hard", "cd //far/share && git -C x reset --hard", "cd //far/share; cd x; git checkout main",
                    "git -C //far/share reset --hard", "git -C//far/share/../../../x reset --hard", "git --work-tree=//far/share reset --hard",
                    "GIT_WORK_TREE=//far/share git reset --hard", "A=//far; git -C $A/share reset --hard", "A=/; cd $A/far/share && git pull",
                    "bash -c 'cd //far/share && git reset --hard'"):
        for cwd in (repo, repo.parent / "other"):
            assert refused(command, cwd), command
    assert not refused("cd //far/share && git status", repo) and not refused("git -C //far/share log", repo)
    assert refused("cd //far/share && cd " + str(repo) + " && git reset --hard", repo.parent)
    assert not refused("cd sub && git reset --hard", repo.parent / "other") and refused("cd sub && git reset --hard", repo)
    assert [path for path in looks if path.startswith("//")] == []


def test_a_folder_elsewhere_that_the_person_works_in_is_as_before(looks, repo):
    """It is not the command that names it."""
    assert not detect_self_repo_git_mutation("git reset --hard && cd sub && git pull", f"/{repo.parent}/other", source_root=repo)[0]


def test_another_spelling_of_a_drive_is_that_drive(windows):
    for word in ("//localhost/C$/work/x", "\\\\localhost\\C$\\work\\x", "\\\\?\\C:\\work\\x", "//?/C:/work/x"):
        assert expand_target(word, {}) == "C:\\work\\x"
    for word in ELSEWHERE:
        assert is_unresolved(Path(expand_target(word, {}))) is (word != "\\\\?\\C:\\x")
    assert [expand_target(word, {}) for word in ("sub", "/home/a", "~/x", "D:/x")] == ["sub", "/home/a", "~/x", "D:/x"]
