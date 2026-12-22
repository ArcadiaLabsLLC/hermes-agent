"""The bundles' absence check that runs without a build (``scripts/bundles/absence_check.py``); its two real profiles are
walked by the desktop bundle's and the phone gate's own tests."""

from __future__ import annotations

from types import SimpleNamespace

import scripts.bundle_profile_closure as closure
import scripts.bundles.absence_check as check


def test_a_kept_answer_is_used_until_the_file_changes(tmp_path):
    module, parsed = tmp_path / "a.py", []

    def parse(path, *rest):
        parsed.append(path)
        return closure._parse_imports(path, *rest)

    def imports(*switches):
        kept = check.KeptImports(tmp_path / "cache" / "kept.json", parse)
        rows = kept(module, "a", False, switches)
        kept.save()
        return [row[0] for row in rows]

    module.write_text("import one\n", encoding="utf-8")
    assert imports() == imports("off") == ["one"] and len(parsed) == 1
    module.write_text("import two\n", encoding="utf-8")
    assert imports() == ["two"] and len(parsed) == 2
    module.write_text("import three  # runs_here\n", encoding="utf-8")
    assert imports() == imports("off") == ["three"] and len(parsed) == 4
    (tmp_path / "cache" / "kept.json").write_text("{torn", encoding="utf-8")
    assert imports() == ["three"] and len(parsed) == 5


def test_the_phones_new_import_is_named_with_what_to_do(monkeypatch):
    rows = [{"subject": f"{name}:3 -> gone.{name}", "module": name} for name in ("old", "new")]
    monkeypatch.setattr("scripts.bundle_profile_gate.lazy_into_unshipped", lambda *_a: rows)
    monkeypatch.setattr(closure, "profile_walk", lambda *_a, **_k: (
        SimpleNamespace(), {name: closure.ROOT / f"{name}.py" for name in ("old", "new")}))
    monkeypatch.setattr(check, "_git", lambda *_a: "new.py")
    assert check.phone_problems("abc", 2) == []
    [line] = check.phone_problems("abc", 1)
    assert "\n" not in line and "new:3 -> gone.new" in line and "old:3" not in line
    assert "packaging.forced_modules" in line and "bundled-phone.yaml" in line
