"""RT-COURSE-TURN-SECRETS — a turn's secret is read inside that turn only. How the course credential is lent to one, and
refused when it is bad: ``test_submission_lends.py``."""

from __future__ import annotations

from agent_runtime.chat_turn import turn_secrets

SECRET = "Basic c2VjcmV0LWNvdXJzZS1naXQtYXV0aA=="


def _credential(**overrides) -> dict:
    return {"schema_version": 1, "realm_id": "course:crs_demo", "api_base": "https://api.test.invalid/api",
            "api_token": "etk_course_bearer", "git_url": "https://github.com/o/r.git",
            "git_authorization": SECRET, "expires_at": "2999-01-01T00:00:00Z", **overrides}


def test_an_unbound_context_reads_nothing():
    """Positive control for ``get``: the same secret, read with no turn bound."""

    assert turn_secrets.get("course_credential") is None
    with turn_secrets.bound("turn-course-3", {"course_credential": "held"}):
        assert turn_secrets.get("course_credential") == "held"
