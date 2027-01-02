"""What ``scripts/memory_report.py`` prints beside the saved report; the measuring itself is run by hand."""

from scripts.memory_report import MB, told


def test_what_changed_stands_first_and_small_changes_do_not(capsys):
    def stop(**lists):
        return {"5 agents": {"largest lists": {name: size * MB for name, size in lists.items()}}}

    told(stop(prices=26, words=3, new=2), stop(prices=8, words=2.5, gone=4))
    changed = capsys.readouterr().out.split("\n\n")[0]
    assert [line.split()[:3] for line in changed.splitlines()[2:]] == [["+18.0", "MB", "prices"], ["-4.0", "MB", "gone"], ["+2.0", "MB", "new"]]
