"""The fork's version of the Python-candidate identity test from test_python_release_identity.py: the fork picks the download flavor per target."""
from urllib.parse import unquote, urlparse

import pytest

from pm import packages, update
from hermes_cli.fork_postinstall.python_flavor import pbs_flavor


@pytest.mark.parametrize('target,triple', [
    ('linux-x64', 'x86_64-unknown-linux-gnu'),
    ('win32-arm64', 'aarch64-pc-windows-msvc'),
    ('darwin-arm64', 'aarch64-apple-darwin'),
])
def test_python_candidate_preserves_the_advertised_patch_and_build(monkeypatch, target, triple):
    tag = '20990102'
    identity = f'3.14.8+{tag}'
    advertised = f'cpython-{identity}-{triple}-install_only.tar.gz'
    release = {'tag_name': tag, 'assets': [{'name': name} for name in [
        f'cpython-3.15.0+{tag}-{triple}-install_only.tar.gz',
        f'cpython-{identity}-{triple}-freethreaded-install_only.tar.gz',
        f'cpython-{identity}-freethreaded-{triple}-install_only.tar.gz',
        advertised,
    ]]}
    monkeypatch.setattr(update, '_get_json', lambda _url: [release])
    package = packages.Python()
    result = package.latest_versions(target, locked='3.14.7+20981231')
    assert result == [identity]
    download = urlparse(package.fetch_url(result[0], target))
    assert unquote(download.path.rsplit('/', 1)[1]) == advertised.replace('install_only', pbs_flavor(target))
    assert download.path.split('/')[-2] == tag
