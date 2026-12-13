"""RT-PKG-EACH-STORES-FILE-LOCATIONS-LIVE-WITH-THE-FEATURE-THAT-OWNS-THE-STORE: each store's files, written through its
store, land where the layout says, spelled from the store root (the autouse conftest isolates the root)."""

from __future__ import annotations

from agent_runtime.install_roots import store_root
from agent_runtime.office import OfficeStore
from agent_runtime.store import WorkspaceStore


def test_a_created_workspace_and_its_office_surface_land_in_their_stores_folders():
    """Mutations (red recorded 2026-12-13, w1127m-hmstore1): ``store/locations.workspaces_dir`` -> ``"workspace"``;
    ``office/locations.office_surface_path`` -> ``"surface.json"``."""

    WorkspaceStore().create(name="Layout", workspace_id="ws-layout")
    OfficeStore().ensure_surface("ws-layout")
    assert (store_root() / "workspaces" / "ws-layout.json").is_file()
    assert (store_root() / "office" / "ws-layout" / "office.json").is_file()
