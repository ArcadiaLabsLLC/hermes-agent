"""Licences + SBOM per bundle output (plan D4): what is flagged for review, and that the
record names exactly what the output ships with every licence file it cites present."""

from __future__ import annotations

import hashlib
import json
from email.parser import HeaderParser
from pathlib import Path

import pytest

from scripts.bundle_licenses import (
    EMBEDDED_COMPONENTS,
    LICENCE_TEXTS,
    installed_wheel,
    interpreter_row,
    licence_expression,
    licence_overrides,
    licence_problems,
    lock_wheels,
    place_override,
    review_reasons,
    write_licence_records,
)


def test_copyleft_non_commercial_and_unknown_licences_are_flagged_permissive_ones_are_not():
    assert review_reasons("MIT") == []
    assert review_reasons("Apache-2.0 AND BSD-3-Clause") == []
    assert review_reasons("GPL-3.0-or-later") == ["GPL-family licence"]
    assert review_reasons("LGPL-2.1-only") == ["LGPL-family licence"]
    assert review_reasons("AGPL-3.0-only") == ["AGPL-family licence"]
    assert review_reasons("CC-BY-NC-4.0") == ["non-commercial licence"]
    assert review_reasons("UNKNOWN")[0].startswith("unknown licence")
    assert review_reasons("")[0].startswith("unknown licence")


def test_a_copyleft_component_compiled_into_a_permissive_wheel_is_flagged():
    embedded = [{"name": "espeak-ng", "licence": "GPL-3.0-or-later"}]
    assert review_reasons("MIT", embedded) == ["embedded espeak-ng: GPL-family licence"]


def test_an_embedded_gpl_component_is_listed_for_review_and_the_accepted_vc_runtime_is_not(tmp_path: Path):
    """Owner ruling 2026-09-28 item 8. Mutation: drop the ``accepted`` skip in ``review_reasons``
    -> cpython is back in ``review_required``; drop sherpa-onnx's ``EMBEDDED_COMPONENTS`` row ->
    it leaves review."""
    site = tmp_path / "site-packages"
    _install(site, "sherpa-onnx", "Apache-2.0")
    (tmp_path / "app").mkdir()
    record = write_licence_records(tmp_path, "core", {"sherpa-onnx"}, "win32-x64", "c0ffee" * 7, core=True,
                                   wheels={})
    rows = {r["distribution"]: r for r in record["components"]}
    assert "sherpa-onnx" in record["review_required"] and "cpython" not in record["review_required"]
    assert rows["sherpa-onnx"]["embedded"][0]["name"] == "espeak-ng"
    assert rows["sherpa-onnx"]["embedded"][0]["review"] is True
    vcruntime = next(c for c in rows["cpython"]["embedded"] if c["name"] == "vcruntime140")
    assert vcruntime["review"] is False and vcruntime["accepted"].startswith("owner ruling 2026-09-28 item 8")
    assert rows["cpython"]["review"] is False
    # Positive control: the same component WITHOUT the ruling is still flagged.
    unruled = {k: v for k, v in vcruntime.items() if k not in ("accepted", "review")}
    assert review_reasons("PSF-2.0", [unruled]) == ["embedded vcruntime140: proprietary or non-SPDX licence"]


def test_ctranslate2_and_its_intel_openmp_are_gone_from_the_embedded_table():
    """Owner ruling 2026-09-29: Whisper runs on onnxruntime, so no bundle ships ctranslate2 and
    its Intel OpenMP row (``libiomp5md.dll``) has nothing to describe. Mutation: restore the row
    -> red."""
    assert "ctranslate2" not in EMBEDDED_COMPONENTS
    assert not any(c["name"] == "intel-openmp" for rows in EMBEDDED_COMPONENTS.values() for c in rows)


def _meta(text: str):
    return HeaderParser().parsestr(text)


def test_the_licence_expression_prefers_pep639_then_the_field_then_classifiers():
    assert licence_expression(_meta("Name: a\nLicense-Expression: MIT\nLicense: BSD\n")) == "MIT"
    assert licence_expression(_meta("Name: a\nLicense: BSD-3-Clause\n")) == "BSD-3-Clause"
    classified = "Name: a\nClassifier: License :: OSI Approved :: GNU General Public License v3 (GPLv3)\n"
    assert licence_expression(_meta(classified)) == "GPL-3.0-only"
    assert licence_expression(_meta("Name: a\n")) == "UNKNOWN"


def _wheel(url: str, digest: str) -> dict:
    return {"url": url, "hash": f"sha256:{digest}"}


def test_the_wheel_is_the_lock_entry_whose_tags_equal_the_installed_ones(tmp_path: Path):
    info = tmp_path / "x-1.0.dist-info"
    info.mkdir()
    (info / "WHEEL").write_text("Wheel-Version: 1.0\nTag: cp314-cp314-win_amd64\n", encoding="utf-8")
    wheels = {("x", "1.0"): [_wheel("https://h/x-1.0-cp314-cp314-manylinux_2_28_x86_64.whl", "aa"),
                             _wheel("https://h/x-1.0-cp314-cp314-win_amd64.whl", "bb")]}
    assert installed_wheel(info, "x", "1.0", wheels)["hash"] == "sha256:bb"
    (info / "WHEEL").write_text("Wheel-Version: 1.0\nTag: cp314-cp314-macosx_11_0_arm64\n", encoding="utf-8")
    assert installed_wheel(info, "x", "1.0", wheels) is None


def _install(site: Path, name: str, licence: str, with_file: bool = True) -> None:
    info = site / f"{name}-1.0.dist-info"
    (info / "licenses").mkdir(parents=True)
    header = f"Metadata-Version: 2.4\nName: {name}\nVersion: 1.0\nLicense-Expression: {licence}\n"
    if with_file:
        header += "License-File: LICENSE\n"
        (info / "licenses" / "LICENSE").write_text("text", encoding="utf-8")
    (info / "METADATA").write_text(header, encoding="utf-8")
    (info / "WHEEL").write_text("Wheel-Version: 1.0\nTag: py3-none-any\n", encoding="utf-8")


def test_a_pack_record_names_its_distributions_and_its_licence_files_exist(tmp_path: Path):
    site = tmp_path / "site-packages"
    _install(site, "piper-tts", "MIT")
    _install(site, "numpy", "BSD-3-Clause")
    wheels = {("piper-tts", "1.0"): [_wheel("https://h/piper_tts-1.0-py3-none-any.whl", "cc")]}
    record = write_licence_records(tmp_path, "speech", {"piper-tts", "numpy"}, "win32-x64", None,
                                   core=False, wheels=wheels)
    rows = {r["distribution"]: r for r in record["components"]}
    assert rows["piper-tts"]["wheel_sha256"] == "cc"
    assert rows["piper-tts"]["licence_files"] == ["site-packages/piper-tts-1.0.dist-info/licenses/LICENSE"]
    assert record["review_required"] == ["piper-tts"]  # espeak-ng, compiled in
    assert licence_problems(tmp_path, {"piper-tts", "numpy"}) == []
    bom = json.loads((tmp_path / "sbom.cdx.json").read_text(encoding="utf-8"))
    assert {c["purl"] for c in bom["components"]} == {"pkg:pypi/numpy@1.0", "pkg:pypi/piper-tts@1.0"}

    # The same output, one fact changed each time: the verify must see it.
    assert licence_problems(tmp_path, {"piper-tts", "numpy", "onnxruntime"}) == [
        "licenses.json does not list a shipped distribution: onnxruntime"]
    (site / "numpy-1.0.dist-info" / "licenses" / "LICENSE").unlink()
    assert licence_problems(tmp_path, {"piper-tts", "numpy"}) == [
        "licenses.json: licence file of numpy is not in the output: "
        "site-packages/numpy-1.0.dist-info/licenses/LICENSE"]


def test_a_distribution_without_licence_text_is_flagged(tmp_path: Path):
    _install(tmp_path / "site-packages", "bare", "MIT", with_file=False)
    record = write_licence_records(tmp_path, "p", {"bare"}, "win32-x64", None, core=False, wheels={})
    assert record["components"][0]["review_reasons"] == ["no licence text in the output"]


def test_the_owners_ruling_on_the_telegram_library_holds_for_that_version_on_a_desktop_only(tmp_path: Path):
    """MUTATION: pass ``desktop=True`` for every target -> the phone's row leaves review; drop the version check ->
    another version does; put nothing before the wheel's own files -> no copyright notice."""
    def row(where: str, target: str, version: str = "22.8", name: str = "python-telegram-bot",
            licence: str = "LGPL-3.0-only"):
        out, info = tmp_path / where, tmp_path / where / "site-packages" / f"{name}-{version}.dist-info"
        (info / "licenses").mkdir(parents=True)
        (info / "METADATA").write_text(f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n"
                                       f"License-Expression: {licence}\nLicense-File: LICENSE.lesser\n", encoding="utf-8")
        (info / "licenses" / "LICENSE.lesser").write_text("the LGPL", encoding="utf-8")
        record = write_licence_records(out, "p", {name}, target, None, core=False, wheels={})
        assert record["review_required"] == ([name] if record["components"][0]["review"] else [])
        return out, record["components"][0]

    for target in ("win32-x64", "darwin-arm64", "linux-x64"):
        out, ruled = row(target, target)
        assert ruled["review"] is False and "yes but lets do it to desktop only installs" in ruled["accepted"]
        notice, own = ruled["licence_files"]
        assert "Leandro Toledo de Souza" in (out / notice).read_text(encoding="utf-8") and own.endswith("LICENSE.lesser")
        assert licence_problems(out, {"python-telegram-bot"}) == []
    for where, other in {"phone": {"target": "android_arm64"}, "bumped": {"target": "linux-x64", "version": "22.9"},
                         "another": {"target": "linux-x64", "name": "chardet"},
                         "relicensed": {"target": "linux-x64", "licence": "GPL-3.0-only"}}.items():
        assert row(where, **other)[1]["review"] is True, where


def test_the_core_record_carries_the_interpreter_and_the_first_party_app(tmp_path: Path):
    (tmp_path / "site-packages").mkdir()
    (tmp_path / "app").mkdir()
    record = write_licence_records(tmp_path, "core", set(), "win32-x64", "c0ffee" * 7, core=True, wheels={})
    kinds = {r["kind"]: r for r in record["components"]}
    assert kinds["interpreter"]["wheel_sha256"]  # the lock's archive SHA-256
    assert kinds["interpreter"]["licence"] == "PSF-2.0"
    assert kinds["first-party"]["licence"] == "MIT"
    assert licence_problems(tmp_path, set()) == []


def test_a_phone_core_record_has_no_interpreter_row(tmp_path: Path):
    """RT-BUNDLED-PHONE-POOL S5 (ios_arm64): with the pool fixed the build reached phase copy and died in
    ``interpreter_row`` (``KeyError: 'ios_arm64'``) — a phone embeds the host app's CPython, and
    ``interpreters.lock.json`` pins none. Killing mutation: always add ``interpreter_row`` -> KeyError, red."""
    (tmp_path / "site-packages").mkdir()
    (tmp_path / "app").mkdir()
    for target in ("ios_arm64", "android_arm64", "ios_arm64_simulator", "android_x86_64"):
        record = write_licence_records(tmp_path, "core", set(), target, "c0ffee" * 7, core=True, wheels={})
        assert [r["kind"] for r in record["components"]] == ["first-party"]
        assert licence_problems(tmp_path, set()) == []


@pytest.mark.parametrize("target, expected", [
    ("win32-x64", "LICENSE.txt"),
    ("win32-arm64", "LICENSE.txt"),
    ("linux-x64", "lib/python3.14/LICENSE.txt"),
    ("linux-arm64", "lib/python3.14/LICENSE.txt"),
    ("darwin-arm64", "lib/python3.14/LICENSE.txt"),
    ("darwin-x64", "lib/python3.14/LICENSE.txt"),
])
def test_the_interpreter_row_names_the_licence_text_where_each_target_keeps_it(tmp_path: Path, target, expected):
    """FH-BUNDLE-LINUX-INTERPRETER-LICENCE-TEXT-NOT-FOUND: a linux-x64 stage's verify said ``cpython has
    no licence text in the bundle`` — the row named ``LICENSE.txt`` at the interpreter root (the Windows
    place) while python-build-standalone's POSIX ``install_only`` keeps it under ``lib/pythonX.Y/``.
    Killing mutation: name ``LICENSE.txt`` for every target -> the linux and darwin cases red."""
    lock = tmp_path / "interpreters.lock.json"
    lock.write_text(json.dumps({"version": "3.14.9+20261021", "artifacts": {
        target: {"url": "https://example.invalid/cpython.tar.gz", "sha256": "ab" * 32}}}), encoding="utf-8")
    row = interpreter_row(target, lock)
    assert row["licence_files"] == [expected]
    assert row["licence_files_placed_by"] == "installer (interpreter root)"


# -- vetted licence texts for wheels that ship none ----------------------------------------------


def _bare(site: Path, name: str, version: str, header: str = "") -> None:
    info = site / f"{name}-{version}.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n{header}",
                                   encoding="utf-8")
    (info / "WHEEL").write_text("Wheel-Version: 1.0\nTag: py3-none-any\n", encoding="utf-8")


def _override(root: Path, name: str, version: str, text: bytes = b"Apache text\n") -> dict:
    (root / name / version).mkdir(parents=True)
    (root / name / version / "LICENSE").write_bytes(text)
    return {"version": version, "licence": "Apache-2.0",
            "files": {"LICENSE": hashlib.sha256(text).hexdigest()},
            "source_url": "https://h/x/LICENSE", "tag": f"v{version}", "commit": "ab" * 20}


def test_a_wheel_without_licence_text_gets_its_override_only_at_the_vetted_version(tmp_path: Path):
    texts, out = tmp_path / "texts", tmp_path / "out"
    _bare(out / "site-packages", "bare", "1.0")
    overrides = {"bare": _override(texts, "bare", "1.0")}
    record = write_licence_records(out, "p", {"bare"}, "win32-x64", None, core=False, wheels={},
                                   overrides=overrides, override_root=texts)
    row = record["components"][0]
    assert row["licence_files"] == ["licence-texts/bare/1.0/LICENSE"]
    assert (out / "licence-texts/bare/1.0/LICENSE").read_bytes() == b"Apache text\n"
    assert row["licence"] == "Apache-2.0"  # the wheel's metadata named none
    assert row["licence_text_override"]["tag"] == "v1.0"
    assert (row["review"], record["review_required"]) == (False, [])
    assert licence_problems(out, {"bare"}, overrides) == []

    # The same wheel, bumped: the override is stale, so it is not applied and the verify fails.
    stale = tmp_path / "stale"
    _bare(stale / "site-packages", "bare", "1.1")
    record = write_licence_records(stale, "p", {"bare"}, "win32-x64", None, core=False, wheels={},
                                   overrides=overrides, override_root=texts)
    row = record["components"][0]
    assert row["licence_files"] == [] and not (stale / "licence-texts").exists()
    assert "no licence text in the output" in row["review_reasons"]
    assert licence_problems(stale, {"bare"}, overrides) == [
        "licence-text override of bare is vetted at 1.0, the output ships 1.1: re-vet it "
        "(agent_runtime/install_roots/bundle_profiles/licence-texts)"]


def test_an_override_the_wheel_metadata_contradicts_stays_in_review(tmp_path: Path):
    texts, out = tmp_path / "texts", tmp_path / "out"
    _bare(out / "site-packages", "bare", "1.0", "License: MIT\n")
    overrides = {"bare": _override(texts, "bare", "1.0")}
    row = write_licence_records(out, "p", {"bare"}, "win32-x64", None, core=False, wheels={},
                                overrides=overrides, override_root=texts)["components"][0]
    assert row["review_reasons"] == ["vetted licence text is Apache-2.0; the wheel metadata says MIT"]
    # Positive control: a spelling of the same licence is not a contradiction.
    _bare(tmp_path / "o2" / "site-packages", "bare", "1.0", "License: Apache 2.0\n")
    row = write_licence_records(tmp_path / "o2", "p", {"bare"}, "win32-x64", None, core=False,
                                wheels={}, overrides=overrides, override_root=texts)["components"][0]
    assert row["review"] is False


def test_a_vetted_text_whose_bytes_changed_is_refused(tmp_path: Path):
    texts = tmp_path / "texts"
    override = _override(texts, "bare", "1.0")
    (texts / "bare" / "1.0" / "LICENSE").write_bytes(b"edited\n")
    with pytest.raises(ValueError, match="changed"):
        place_override(tmp_path / "out", "bare", override, texts)


def test_every_vetted_override_matches_its_text_and_the_locked_version():
    overrides = licence_overrides()
    assert set(overrides) >= {"fal-client", "firecrawl-anydoc", "ctranslate2", "flatbuffers", "tokenizers"}
    locked = {name: version for name, version in lock_wheels()}
    for name, override in overrides.items():
        assert locked.get(name) == override["version"], f"{name}: uv.lock pins {locked.get(name)}"
        for filename, digest in override["files"].items():
            text = (LICENCE_TEXTS / name / override["version"] / filename).read_bytes()
            assert hashlib.sha256(text).hexdigest() == digest, f"{name}/{filename}"
        assert override["commit"] and override["tag"] and override["source_url"].startswith("https://")
