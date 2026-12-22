"""The shorter start of the chat owner leaves out nothing another start needs."""

import asyncio

from gateway.run_platform_reconcile import GatewayPlatformReconcileMixin
from hermes_cli.plugins_manifest import parse_manifest_file

from agent_runtime.serve import quicken_owner_start


def test_a_full_gateway_still_watches_its_messaging_platforms(monkeypatch):
    started = []

    async def watch(self):
        started.append(self)

    monkeypatch.setattr(GatewayPlatformReconcileMixin, "_start_primary_platform_watch", watch)
    quicken_owner_start()
    full, for_chats = GatewayPlatformReconcileMixin(), GatewayPlatformReconcileMixin()
    for_chats._sessions_only = True
    asyncio.run(full._start_primary_platform_watch())
    asyncio.run(for_chats._start_primary_platform_watch())
    assert started == [full]


def test_an_updated_plugin_shows_its_new_version(tmp_path):
    quicken_owner_start()
    manifest = tmp_path / "plugin.yaml"
    for version in ("1.10", "1.11"):
        manifest.write_text(f"name: weather\nversion: {version}\n")
        assert parse_manifest_file(manifest, tmp_path, "user", "").version == version
