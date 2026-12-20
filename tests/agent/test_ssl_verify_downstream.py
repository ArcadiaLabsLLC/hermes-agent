"""Fork versions of tests from ``test_ssl_verify.py``: the fork's default verify is one shared context, not ``True``."""

import logging
import ssl
import sys
from pathlib import Path

import httpx

from agent import ssl_verify
from agent.ssl_verify import resolve_httpx_verify
from tests.agent.test_ssl_verify import (  # noqa: F401  (fixtures and helpers)
    _client_ssl_context,
    _rotated_certifi,
    _ssl_verify_warnings,
    no_ca_env,
)


def test_missing_explicit_bundle_falls_back_to_the_platform_store(tmp_path, caplog, no_ca_env):
    missing = str(tmp_path / "nope.pem")

    assert resolve_httpx_verify(ca_bundle=missing) is resolve_httpx_verify()
    assert "does not exist" in caplog.text


def test_replaced_install_environment_re_resolves_certifi_in_place(tmp_path, monkeypatch, caplog, no_ca_env):
    """A process that outlives an environment rotation holds certifi's path into the
    deleted directory, and httpx builds every SSL context through it. The package is
    re-imported against the live ``sys.path``, so client construction succeeds again
    for this process and every other certifi consumer in it."""
    import logging
    import ssl
    import sys

    import httpx

    rotation = _rotated_certifi(tmp_path, monkeypatch, replacement=True)
    stale_core = sys.modules["certifi.core"]

    with caplog.at_level(logging.WARNING, logger="agent.ssl_verify"):
        verify = resolve_httpx_verify()

    assert verify is resolve_httpx_verify()  # one shared answer, backed by a bundle that exists
    with httpx.Client(verify=verify) as client:  # the construction that raised FileNotFoundError
        assert _client_ssl_context(client).verify_mode == ssl.CERT_REQUIRED
    # The repair reaches certifi itself, not just this call's return value: httpx
    # resolves verify=True through certifi.where() at every construction.
    assert rotation.live_package is not None
    live_bundle = Path(sys.modules["certifi"].where())
    assert sys.modules["certifi"] is not rotation.module
    assert sys.modules["certifi.core"] is not stale_core
    assert live_bundle.is_file() and live_bundle.parent.resolve() == rotation.live_package.resolve()
    live_core_file = Path(str(getattr(sys.modules["certifi.core"], "__file__", "")))
    assert live_core_file.parent.resolve() == rotation.live_package.resolve()
    logged = _ssl_verify_warnings(caplog)
    assert len(logged) == 1 and "re-resolved" in logged[0].getMessage()
    assert str(rotation.stale_package) in logged[0].getMessage()


def test_rotation_repair_and_warning_happen_once(tmp_path, monkeypatch, caplog, no_ca_env):
    """A gateway builds a TLS client per turn, per cron run and per model-metadata
    fetch: the repair re-executes third-party module code, so it — and the single
    warning an operator needs — must not repeat per client."""
    import logging

    from agent import ssl_verify

    _rotated_certifi(tmp_path, monkeypatch, replacement=True)
    reloads: list[int] = []
    real_reload = ssl_verify._reload_certifi_bundle

    def counting_reload():
        reloads.append(1)
        return real_reload()

    monkeypatch.setattr(ssl_verify, "_reload_certifi_bundle", counting_reload)

    with caplog.at_level(logging.WARNING, logger="agent.ssl_verify"):
        first = ssl_verify.resolve_httpx_verify()
        for _ in range(5):
            assert ssl_verify.resolve_httpx_verify() is first
            ssl_verify.requests_verify()

    assert len(reloads) == 1
    assert len(_ssl_verify_warnings(caplog)) == 1


def test_platform_store_is_one_shared_context_under_truststore(monkeypatch, no_ca_env):
    """With truststore in force every default caller gets the SAME context, so httpx
    does not build a new SSLContext per transport (~30 ms each) — and it keeps
    ``verify=True``'s trust: certifi's bundle on top of the platform store."""
    import ssl

    import certifi

    from agent import ssl_verify

    monkeypatch.setattr(ssl_verify, "_installed", True)
    monkeypatch.setattr(ssl_verify, "_CA_CONTEXTS", {})

    first = resolve_httpx_verify()
    assert isinstance(first, ssl.SSLContext)
    assert resolve_httpx_verify(base_url="https://example.invalid") is first
    assert first is ssl_verify._CA_CONTEXTS[(str(Path(certifi.where()).resolve()), True)]


def test_platform_store_stays_httpx_default_without_truststore(monkeypatch, no_ca_env):
    """Positive control: without truststore httpx keeps its own default trust."""
    from agent import ssl_verify

    monkeypatch.setattr(ssl_verify, "_installed", False)
    assert resolve_httpx_verify() is True
