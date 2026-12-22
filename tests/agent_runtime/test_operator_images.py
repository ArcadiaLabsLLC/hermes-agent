"""Pasted images on the operator chat send (RT-OPERATOR-CHAT-SEND-PERSONA).

Fork module ``agent_runtime/chat_turn/engine/operator_images.py``: pictures stored content-addressed and named by
reference, sent as image parts to a model that reads them. What a new picture may be is the session owner's to refuse
(``tests/gateway/test_session_images.py``).
"""

from __future__ import annotations


import pytest

from agent_runtime.chat_turn import operator_images as oi

@pytest.fixture
def store(tmp_path, monkeypatch):
    root = tmp_path / "store"
    monkeypatch.setattr(oi, "images_dir", lambda store_root=None: root / oi.IMAGES_DIRNAME)
    return root / oi.IMAGES_DIRNAME


def test_a_reference_must_name_a_stored_file(store):
    with pytest.raises(oi.OperatorImagesInvalid):
        oi.resolve_refs(["../../etc/passwd"])
    with pytest.raises(oi.OperatorImagesInvalid):
        oi.resolve_refs(["sha256:" + "0" * 64 + ".png"])
