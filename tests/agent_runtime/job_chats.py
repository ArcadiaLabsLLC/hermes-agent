"""The chat a schedule runs in, for a test that is about something else."""

from __future__ import annotations


def every_job_has_a_chat(monkeypatch, *, agent: str = "inst-1", chat: str = "chat-1") -> None:
    """Every chat a schedule names, or leaves unnamed (``chat``), is there and ``agent``'s."""
    from agent_runtime.work_schedules import serve_scheduler
    from agent_runtime.work_schedules.job_chat import JobChat

    monkeypatch.setattr(serve_scheduler, "chat_to_run_in", lambda named: JobChat(named or chat, agent, None))
