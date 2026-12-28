"""One scoped row and archive index shared by list, inspect and mutation review."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from hashlib import sha256

from agent_runtime.work.boards.model import binding, text
from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.row_policy import Authority, ref_wire
from agent_runtime.work.boards.work_store import board as storage
from agent_runtime.work.boards.work_store.grammar import local_day, parse_note
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.work_store.tasks import owning_task, task_holds_subtasks
from agent_runtime.work.boards.wire import _now, note_meta, project

__layer__ = "stores"


def selected_month(params):
    if "history_month" not in params:
        return None
    value = text(params["history_month"])
    try:
        if datetime.strptime(value, "%Y-%m").strftime("%Y-%m") != value:
            raise ValueError
    except ValueError as exc:
        raise WorkRefused(Reason.INVALID, "history_month must be YYYY-MM") from exc
    return value


#: The notes the last index read, by read root, slot, note and grammar: a digest of the text and its rows (frozen).
#: Every read opens the file and compares the whole text, so an edit by git or an editor is never missed, whatever its
#: time says; only the parsing is spared.
_PARSED: dict[tuple, tuple[bytes, tuple]] = {}


def archive_summary(row):
    outcome = row.outcome
    return {"outcome": outcome.kind.value, "date": outcome.date,
            "commit": None if outcome.commit == "here" else outcome.commit, "words": outcome.words,
            "result": row.result, "archive_note": row.ref.note}


def principal_of(scope, params) -> str:
    return fingerprint([scope.owner, params.get("_principal")])


class RowIndex:
    def __init__(self, scope, view, params, *, live=True):
        self.scope = scope
        self.month = selected_month(params)
        self.today = date.fromisoformat(local_day(_now()))  # the day a claim is stamped in
        kind = params.get("board_kind", "queues")
        if kind not in ("queues", "owned"):
            raise WorkRefused(Reason.INVALID)
        self.notes = defaultdict(list)
        self.refused = {}
        self.rows = []
        self.archive = []
        self.complete = not (view.stale or view.refused)
        self._parsed = {}
        for board in view.boards:
            if not view.writer_of(board) or not board.read_root:
                if board.brain_dir and params.get("slot") in (None, board.slot):
                    self.complete = False
                continue
            try:
                self._read(board, False)
                self._read(board, True)
            except (OSError, ValueError):
                self.complete = False
                self.refused[board.key] = WorkRefused(Reason.UNAVAILABLE, board.slot)
                self.notes.pop(board.slot, None)
                self.rows = [r for r in self.rows if r.ref.slot != board.slot]
                self.archive = [r for r in self.archive if r.ref.slot != board.slot]
        global _PARSED
        # MUTATION: keep the earlier notes too and test_an_unchanged_note_is_not_parsed_again reddens.
        _PARSED = self._parsed
        self.children = defaultdict(list)
        self.closed = defaultdict(list)
        slugs = {r.task for r in self.rows if r.task}
        for source, target in ((self.rows, self.children), (self.archive, self.closed)):
            for row in source:
                if row.group and not row.task:
                    target[owning_task(row.group, slugs)].append(row)

        parked = set()
        for task in self.rows:
            if task.task and task_holds_subtasks(task, (child.ref.id for child in self.children[task.task])):
                parked.update(child.ref for child in self.children[task.task])
        self.authority = Authority(
            principal=principal_of(scope, params), actor=params.get("_actor", ""),
            board_kind=kind, stale=view.stale_boards | self.refused.keys(),
            bindings={board.key: binding(board) for board in view.boards}, parked=frozenset(parked))
        self.runs, self.verified = (params["_runs"](scope)
                                    if live and not self.month and "_runs" in params else ({}, False))

    def _read(self, board, archived):
        paths = storage.archive_notes(board) if archived else storage.notes(board)
        for path in paths:
            note = path.relative_to(board.read_root).as_posix()
            rows = self._rows_of(board, note, path.read_text(encoding="utf-8"), archived)
            if archived:
                # How it ended is what counts it; old wording elsewhere on a closed line is nobody's to mend.
                valid = [row for row in rows if row.outcome and row.ref.id]
                self.complete &= len(rows) == len(valid)
                self.archive.extend(valid)
                rows = [row for row in valid if row.outcome.date[:7] == self.month]
                if not rows:
                    continue
            else:
                self.rows.extend(rows)
            if archived == bool(self.month):
                self.notes[board.slot].append((note, note_meta(path), rows))

    def _rows_of(self, board, note, content, archived):
        def parsed(brief=False):
            return parse_note(content, slot=board.slot, note=note, archived=archived, brief=brief)

        key, digest = (board.read_root, board.slot, note, archived), sha256(content.encode()).digest()
        kept = _PARSED.get(key)
        # MUTATION: skip the comparison and test_an_unchanged_note_is_not_parsed_again reads the row as it was.
        if kept is None or kept[0] != digest:
            # What a closed row is counted, filed and named by; a month's page reads its rows whole.
            kept = digest, tuple(parsed(brief=archived))
        self._parsed[key] = kept
        if archived and any(row.outcome and row.outcome.date[:7] == self.month for row in kept[1]):
            return parsed()
        return list(kept[1])

    def children_here(self, row):
        return [r for r in self.children[row.task] if r.ref.slot == row.ref.slot] if row.task else []

    def facts(self, row):
        children = self.children[row.task] if row.task and not row.outcome else []
        runs = [run for r in (row, *children) for run in self.runs.get(r.ref, ())]
        return self.authority.facts(self.scope, row, children, archived=self.closed[row.task] if row.task else [],
                                    complete=self.complete, runs=runs, verified=self.verified, today=self.today)

    def summary(self, keep, slot):
        def visible(row):
            return (slot is None or row.ref.slot == slot) and keep(row)

        outcomes = [r for r in self.archive if visible(r)]
        return {"board_kind": self.authority.board_kind,
                "counts": {"open": sum(visible(r) for r in self.rows), "done": len(outcomes),
                           "complete": self.complete},
                "history": {"months": sorted({r.outcome.date[:7] for r in outcomes}, reverse=True),
                            "selected": self.month, "complete": self.complete}}

    def card(self, row, writer, **kwargs):
        value = project(row, writer, **kwargs)
        value["board"] = self.facts(row)
        if row.outcome:
            value["ending"] = archive_summary(row)
        return value

    def details(self, row):
        children = self.children_here(row)
        related = self.children[row.task] + self.closed[row.task] if row.task else []
        return {"board": self.facts(row),
                "subtasks": [{"ref": ref_wire(self.scope, r.ref), "title": r.title,
                              "status": r.outcome.kind.value if r.outcome else r.status, "closed": bool(r.outcome)}
                             for r in related],
                "drop_targets": [{"drop_id": drop["drop_id"], "refs": [ref_wire(self.scope, x.ref) for x in targets]}
                                 for drop, targets in self.authority.drops(row, children) if targets]}
