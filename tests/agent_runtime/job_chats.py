"""The chat a schedule runs in, for a test that is about something else."""

from __future__ import annotations


def every_job_has_a_chat(monkeypatch, *, agent: str = "inst-1", chat: str = "chat-1") -> None:
    """Every chat a schedule names, or leaves unnamed (``chat``), is there and ``agent``'s."""
    from agent_runtime.work_schedules import job_chat, serve_scheduler
    from agent_runtime.work_schedules.job_chat import JobChat

    for module in (job_chat, serve_scheduler):
        monkeypatch.setattr(module, "chat_to_run_in", lambda named, **_: JobChat(named or chat, agent, None))
