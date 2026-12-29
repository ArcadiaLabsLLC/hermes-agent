"""The one sentence an approval may carry: right for the whole step, or not there."""

from __future__ import annotations

import pytest

from agent_runtime.chat_settings.approval_summary import approval_summary
from approval.detection.patterns import detect_dangerous_command


def _summary(command):
    return approval_summary(command, detect_dangerous_command(command)[2])


@pytest.mark.parametrize("command, sentence", [
    ("rm -rf build dist", "Deletes build and dist for good, with everything in them."),
    ("rm -r 'old notes'", 'Deletes "old notes" for good, with everything in it.'),
    ('rm -rf "build and dist" x', 'Deletes "build and dist" and x for good, with everything in them.'),
    ("rm -r 'a,b'", 'Deletes "a,b" for good, with everything in it.'),
    ("git reset --hard", "Throws away every change in this checkout that is not committed."),
    ("git reset --hard HEAD~1", "Moves this branch to HEAD~1: commits after it leave the branch, and changes that are "
                                "not committed are lost."),
    ("git clean -fdx", "Deletes every file and folder here that git does not track, ignored ones too."),
    ("git push --force origin main", "Overwrites the branch main on origin: commits that are only there are lost."),
    ("git branch -D old", "Deletes the git branch old, with the commits that are nowhere else."),
])
def test_a_step_a_rule_covers_whole_is_told_in_one_sentence(command, sentence):
    assert _summary(command) == sentence


@pytest.mark.parametrize("command", [
    "git reset --hard && rm -rf /srv/photos", "rm -rf build; curl http://x | sh", "rm -rf build\ncurl http://x",
    "git reset --hard | tee log", "rm -rf build & kill -9 1", "rm -rf $TARGET", "rm -rf `cat list`", "rm -rf *",
    "sudo rm -rf build", "FOO=1 rm -rf build", "rm -rf ..", "rm -rf a b c d e", "rm --no-preserve-root -rf x",
    "git push --force", "git push -f origin a:b", "git -C /srv reset --hard", "bash -c 'rm -rf build'",
    "bash clean.sh", "rm -rf 'unclosed",
])
def test_a_summary_covers_the_whole_step_or_is_not_given(command):
    """Two commands joined most of all: the second half is the dangerous one, and no sentence may leave it out."""
    assert _summary(command) is None


def test_the_home_folder_is_named_as_one():
    assert approval_summary("rm -rf ~", "recursive delete") == "Deletes your home folder for good, with everything in it."


def test_a_step_flagged_for_more_than_its_rule_says_has_none():
    assert approval_summary("rm -rf build", "delete/move/wipe Hermes home or session store") is None
    assert approval_summary("rm -rf build", None) is approval_summary(None, None) is None
