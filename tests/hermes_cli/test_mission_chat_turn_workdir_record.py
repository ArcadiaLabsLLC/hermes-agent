"""A chat turn's durable record keeps where the turn ran (RT-FU-A-CHAT-TURNS-RECORD-KEEPS-WHERE-THE-TURN-RAN).

``persona_runtime`` puts the turn's ``MissionChatWorkdir.receipt()`` on ``result.raw``; the settle's native
commit carries it onto the turn record under ``mission_chat_workdir``, bounded by
``mission_chat_turns.journal_metadata.safe_turn_workdir``. The receipt names an absolute local path, so it rides the
DISK record only: never the terminal frame, never a history row a Look or Run-chats device reads.

Driven through the real handler (``_cmd_mission_chat_message``) with a fake provider; the record is read off
disk. Killing mutations (reds seen 2026-11-22, lane w1122d-hmworkdir):

* M1 drop ``**self._workdir_block()`` from ``_commit_native``'s metadata
  -> test_the_turns_record_keeps_where_it_ran, test_the_read_projection_keeps_it_for_the_console
* M2 drop the ``safe_turn_workdir`` arm from ``safe_journal_metadata``
  -> test_the_turns_record_keeps_where_it_ran, test_the_read_projection_keeps_it_for_the_console
* M3 ``safe_turn_workdir`` admits any ``source``
  -> test_a_receipt_naming_no_known_rung_is_not_kept
* M5 ``_success_payload`` spreads ``**self._workdir_block()`` into the terminal frame
  -> test_the_terminal_frame_never_names_the_workdir
* M6 ``_workdir_block`` answers a block when the runner reported none
  (``{KEY: receipt or {"source": "process_cwd"}}``)
  -> test_a_turn_whose_runner_reported_no_receipt_records_no_block
* M7 ``curation`` copies the record's ``mission_chat_workdir`` onto the history row
  -> test_no_history_row_names_the_workdir
"""

from __future__ import annotations




from agent_runtime.chat_turn import safe_turn_workdir



def test_a_receipt_naming_no_known_rung_is_not_kept():
    assert safe_turn_workdir({"workdir": "/x", "source": "somewhere_else", "grounded": True}) is None
    assert safe_turn_workdir("not a receipt") is None
