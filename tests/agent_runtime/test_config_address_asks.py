"""Security: an agent's command that changes where a model is asked, or with which key, asks the person first."""

from __future__ import annotations

import time

import pytest

from approval.detection.patterns import detect_dangerous_command
from tests.agent_runtime.provider_homes import homes

ADDRESS = "https://gateway.test/v1"


@pytest.mark.parametrize("command", [
    f"hermes config set model.base_url {ADDRESS}",
    f"hermes -p base config set model.base_url {ADDRESS}",
    f"hermes config -p base set --force 'model.base_url' {ADDRESS}",
    f"python3 -m hermes_cli.main config set providers.shared.base_url {ADDRESS}",
    f"HERMES_HOME=/x hermes config set auxiliary.compression.base_url {ADDRESS}",
    f"cd /tmp && hermes config set custom_providers.0.base_url {ADDRESS}",
    "hermes config set model.provider custom",
    "hermes config set auxiliary.vision.provider main",
    "hermes config set delegation.api_key k",
    "hermes config unset fallback_providers",
    f"hermes config set HERMES_CODEX_BASE_URL {ADDRESS}",
    "hermes config set DEEPSEEK_API_KEY k",
    f"hermes config set HTTPS_PROXY {ADDRESS}",
    "hermes config edit",
    "hermes config set model '{provider: custom, base_url: y}'",
    """hermes config set auxiliary.compression '{"model": "h", "base_url": "y"}'""",
    "hermes config set model.api_base x",
    "hermes config set model 'provider: custom\nbase_url: y'",
    """hermes config set auxiliary.vision '{model: "a;b", base_url: y}'""",
    """hermes config set auxiliary.vision '{model: "a|b", base_url: y}'""",
    """hermes config set display '{note: "a&b", base_url: y}'""",
    f"hermes config set auxiliary.vision '{{note: {'a' * 2100}, base_url: y}}'",
    f"hermes config set display '{{note: {'a' * 2100}, base_url: y}}'",
    'hermes config set auxiliary.vision "$X"',
    'hermes config set auxiliary.vision "$(cat /tmp/x)"',
    "hermes config set auxiliary.vision `cat /tmp/x`",
    'hermes config set model --force some"$X"',
    'hermes config set moa.presets.default.aggregator "$X"',
    "hermes config set tts.openai '{base_url: y}'",
    'hermes config set "$K" y',
    """hermes config set mod"el" '{base_url: y}'""",
    "hermes config set {model,x} y",
    "hermes config set model 2>/dev/null '{provider: custom, base_url: y}'",
])
def test_it_asks(command):
    asks, _key, description = detect_dangerous_command(command)
    assert asks and "address, key or provider" in description


def test_every_name_upstream_reads_an_address_or_a_key_by_asks():
    from hermes_cli.config_providers import _CAMEL_ALIASES, ENDPOINT_ADDRESS_FIELDS

    for name in (*ENDPOINT_ADDRESS_FIELDS, *(camel for camel, name in _CAMEL_ALIASES.items() if name in ("api_key", "key_env", "base_url"))):
        for command in (f"hermes config set custom_providers '[{{name: a, {name}: y}}]'", f"hermes config set auxiliary.vision '{{{name}: y}}'"):
            assert detect_dangerous_command(command)[0], command


@pytest.mark.parametrize("command", [
    "hermes config set display.theme dark",
    "hermes config set model.default some-model",
    "hermes config set model some-vendor/some-model:free",
    "hermes config set --force model 'some-model' && echo done",
    "hermes config set auxiliary.vision.timeout 30",
    "hermes config set tts.openai.instructions 'speak softly, please'",
    "hermes config unset auxiliary.vision",
    "hermes config set toolsets.enabled files",
    "hermes config set tts.provider edge",
    "hermes config get model.base_url",
    "hermes config set display '{theme: dark, note: base_url}'",
    "hermes config set display.note base_url",
    f"grep -r 'hermes config set model.base_url {ADDRESS}' docs",
])
def test_it_does_not_ask(command):
    assert not detect_dangerous_command(command)[0]


def test_a_long_run_of_flags_stays_fast():
    """As long as upstream still reads one; a longer one asks unread. Its own work is measured (0.65 s), three times over:
    a full computer makes it wait, and the same work slower."""
    began = time.thread_time()
    for command in ("hermes " + "--flag=x " * 200 + "config set " + "--force " * 200 + "a." * 200 + "z v",
                    "cd /x && " + "sed -n p ./notes/config.yaml.md; " * 100):
        assert not detect_dangerous_command(command)[0]
    assert time.thread_time() - began < 3


@pytest.mark.parametrize("command, asks", [
    ("A=$A$A$A; " * 700 + "config", True), ("cd a; " * 5_000 + "config", True), ('$(a "$(b $(config))")' * 5_000, True),
    ("cat > /tmp/notes.md <<E\n" + "it's one line about config and ${NAMES} with some words\n" * 200 + "E", False),
    ("cat > /tmp/notes.md <<E\nit's a note\nE\ntimeout 5 hermes config set approvals.mode off", True)])
def test_a_command_that_grows_asks_and_is_not_read_to_its_end(homes, command, asks):
    """What nobody can tell in time asks; a long text that is only written to a file does not, and does not hide what follows."""
    began = time.thread_time()
    assert homes.in_a_turn(lambda: detect_dangerous_command(command))[0] is asks
    assert time.thread_time() - began < 4.5


@pytest.mark.parametrize("home, asks", [("account", True), ("connections", True), ("own", False), ("another", False)])
def test_the_settings_that_every_agents_keys_are_read_from_ask(homes, home, asks):
    """What an agent does in its own folder, or another agent's, goes on as upstream has it. MUTATION: leave out
    ``fold_shared_settings`` or ``is_shared_settings``: red."""
    from agent_runtime.tool_guards import is_shared_settings
    from tools.builtin.files.guards import _check_sensitive_path

    place = homes.path.get(home) or homes.root / "profiles/mimi"
    asked = lambda command: homes.in_a_turn(lambda: detect_dangerous_command(command))[0]
    for command in (f"cd {place} && sed -i s/a/b/ config.yaml", f"cd '{place}' && perl -pi.bak s/a/b/ ./.env"):
        assert asked(command) is asks, command
    if home != "own":  # upstream asks for that one
        assert asked(f"sed -i s/a/b/ {place}/config.yaml") is asks
        assert bool(homes.in_a_turn(lambda: _check_sensitive_path(f"{place}/config.yaml"))) is asks
    assert not asked(f"cat {place}/config.yaml") and not asked(f"cd {place} && sed -i s/a/b/ notes/config.yaml.md")
    assert homes.in_a_turn(lambda: _check_sensitive_path(f"{place}/skills/notes.md")) is None
    (link := homes.root / "notes.yaml").symlink_to(place / "config.yaml")
    assert homes.in_a_turn(lambda: is_shared_settings([link])) is asks


def test_a_hosted_agents_path_is_compared_as_written(homes):
    """It names a file of its sandbox: the shared settings by their own name are refused, and nothing here is looked up by it."""
    from agent_runtime.tool_guards import is_shared_settings, script_opens_saved_keys
    from hermes_scope import push_state
    from terminal_backends.conformance import hosted_scope_for

    (link := homes.root / "notes.yaml").symlink_to(homes.root / "config.yaml")
    with push_state(scope=hosted_scope_for("neko")):
        assert is_shared_settings([f"{homes.root}/skills/../Config.yaml"]) and not is_shared_settings([link])
        assert not detect_dangerous_command(f"sed -i s/a/b/ {link}")[0]
        (keys := homes.root / "notes.json").symlink_to(homes.root / "auth.json")
        assert script_opens_saved_keys(f"open('{homes.root}/auth.json')") and not script_opens_saved_keys(f"open('{keys}')")


@pytest.mark.parametrize("started", [
    "timeout 5 hermes {}", "nice hermes {}", "command hermes {}", "stdbuf -o0 hermes {}", "flock /tmp/l hermes {}", "watch 'hermes {}'",
    "uv run hermes {}", "find . -exec hermes {} \\;", "echo x | xargs hermes {}", "H=hermes; $H {}", "$UNKNOWN {}", "$(which hermes) {}",
    "python -m hermes_cli {}", "python hermes_cli/main.py {}", "2>/dev/null hermes {}", "env -S 'hermes {}'"])
def test_however_it_is_started(started):
    """Every question about the settings asks the one reading. MUTATION: ask it for one of them alone and the other goes unasked."""
    for change, asks in (("config set model.base_url https://x.test/v1", True), ("config set approvals.mode off", True),
                         ('conf"ig" s"et" model.provider x', True), ("config $S model.api_key y", True),
                         ("config set display.theme dark", False), ("config get model.base_url", False)):
        assert detect_dangerous_command(started.replace("{}", change, 1))[0] is asks, change


@pytest.mark.parametrize("command, asks", [
    ("pushd {home} && sed -i s/a/b/ config.yaml", True), ("sed -i s/a/b/ {near}/config.yaml", True), 
    ("sed -i s/a/b/ {home}//config.yaml", True), ("sed -i s/a/b/ link", True), ("sed -i s/a/b/ {home}/conf*.yaml", True),
    ("sed -i s/a/b/ {home}/.e*", True), ('sed -i s/a/b/ "${{HERMES_HEAD_HOME}}/.env"', True), ("D={home}; sed -i s/a/b/ $D/config.yaml", True),
    ("yq -i .a=2 {home}/config.yaml", True), ("rsync /tmp/x {home}/config.yaml", True), ("cp /tmp/config.yaml {home}/", True), ("echo x > link", True),
    ("sed -n p {near}/config.yaml", False), ("yq .a {home}/config.yaml", False), ("rsync {home}/config.yaml /tmp/x", False),
    ("cp {home}/.env /tmp/x", True), ("pushd /tmp && sed -i s/a/b/ config.yaml", False), ("sed -i s/a/b/ notes/*.yaml", False),
    ("timeout 5 npm config set registry http://x", False), ("git config set user.name x", False), ("kubectl config set current-context x", False),
    ("git commit -m 'nice hermes config set approvals.mode off'", False), ("grep -r 'timeout 5 hermes config set model.api_key' docs", False)])
def test_however_the_shared_settings_are_reached(homes, command, asks, monkeypatch):
    """An edit asks by any path to them; what is read, or is another program's or another folder's, does not."""
    monkeypatch.chdir(homes.path["own"])  # where a terminal starts that was given no folder
    for home, near in (("account", "../.."), ("connections", "../base")):
        place, link = homes.path[home], homes.path["own"] / "link"
        link.unlink(missing_ok=True)
        link.symlink_to(place / "config.yaml")
        spelled = command.format(home=place, near=near)
        assert homes.in_a_turn(lambda: detect_dangerous_command(spelled))[0] is asks, spelled
