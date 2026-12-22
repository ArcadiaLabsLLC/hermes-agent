"""scripts/build/node-deps.mjs: the fork's names in the reuse receipt's key.

Upstream owns the script and its tests (``tests-js/node-deps*.test.mjs``). The fork adds the names a package manager
writes into every script's environment to the ones the receipt ignores. A real pnpm installs a workspace with one
vendored dependency, offline; the root's postinstall counts the installs.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
NODE, PNPM = shutil.which("node"), shutil.which("pnpm")

pytestmark = pytest.mark.skipif(NODE is None or PNPM is None, reason="node and pnpm are required")

DRIVER = r"""
import { prepareNodeDependencies } from %s
const env = JSON.parse(process.argv[2])
try {
  prepareNodeDependencies({ source: process.argv[3], workspaces: ['ws'], env, reuse: true })
} catch (error) {
  console.log('THROWN ' + error.message)
  process.exit(3)
}
"""


@pytest.fixture
def checkout(tmp_path):
    source = tmp_path / "source"
    (source / "ws").mkdir(parents=True)
    count = "require('node:fs').appendFileSync('installs', 'x')"
    (source / "package.json").write_text(json.dumps(
        {"name": "root", "private": True, "scripts": {"postinstall": f'node -e "{count}"'},
         "dependencies": {"vendored": "file:vendor/vendored"}}))
    (source / "vendor" / "vendored").mkdir(parents=True)
    (source / "vendor" / "vendored" / "package.json").write_text(json.dumps({"name": "vendored", "version": "1.0.0"}))
    (source / "ws" / "package.json").write_text(json.dumps({"name": "ws", "version": "1.0.0"}))
    (source / "pnpm-workspace.yaml").write_text("packages:\n  - ws\n")
    driver = tmp_path / "driver.mjs"
    module = (REPO / "scripts" / "build" / "node-deps.mjs").as_uri()
    driver.write_text(DRIVER % json.dumps(module))
    base = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), "pnpm_config_offline": "true"}
    for name in ("cache", "state", "store"):
        base[f"pnpm_config_{name}_dir"] = str(tmp_path / name)
    temp = tmp_path / "tmp"
    temp.mkdir()
    base.update(TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))  # never the runner's
    for key in ("SYSTEMROOT", "SystemRoot"):
        if key in os.environ:
            base[key] = os.environ[key]

    def pnpm(*args):
        return subprocess.run([PNPM, *args], cwd=source, env=base, capture_output=True, text=True, timeout=120,
                              check=True).stdout.strip()

    pnpm("install", "--lockfile-only")
    (source / "pm").mkdir()
    (source / "pm" / "lock.json").write_text(json.dumps({"packages": {"pnpm": {"version": pnpm("--version")}}}))
    (source / "installs").unlink(missing_ok=True)

    def prepare(extra=None):
        env = {**base, **(extra or {})}
        result = subprocess.run([NODE, str(driver), json.dumps(env), str(source)],
                                env=env, capture_output=True, text=True, timeout=120, check=False)
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout

    def installs():
        path = source / "installs"
        return len(path.read_text()) if path.exists() else 0

    return prepare, installs


def test_npm_injected_lifecycle_keys_do_not_rekey_the_receipt(checkout):
    prepare, installs = checkout
    prepare()
    assert installs() == 1
    injected = {
        "npm_config_user_agent": "npm/12.0.2 node/v26.7.0 win32 x64 workspaces/false",
        "NPM_CONFIG_USERCONFIG": "C:\\home\\npmrc",
        "npm_config_global_prefix": "C:\\node", "npm_config_local_prefix": "C:\\src",
        "npm_config_node_gyp": "C:\\node\\node-gyp.js", "npm_config_npm_version": "12.0.2",
    }
    assert "reusing completed install" in prepare(injected)
    assert installs() == 1


def test_a_real_npm_config_still_rekeys_the_receipt(checkout):
    prepare, installs = checkout
    prepare()
    prepare({"npm_config_omit": "optional"})
    assert installs() == 2
