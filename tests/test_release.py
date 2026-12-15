"""Releases (.github/workflows/release.yml): the notes come from CHANGELOG.md, the tag must match the version, and
the workflow, the PyInstaller spec, the README and the site agree on the program's name and data."""

import importlib.util
import re
import tomllib
from pathlib import Path

import pytest

from trs398 import __version__

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("release_notes", ROOT / "tools" / "release_notes.py")
release_notes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_notes)

CHANGELOG = """\
# Changelog

## Unreleased

- Not yet.

## 2.1.0 — 2027-01-02

**New**

### Fixed

- Something.

## 2.0.0 — 2026-12-30

- Older.
"""


def test_notes_have_this_versions_changelog_section_and_the_files():
    notes = release_notes.release_notes()
    assert notes.startswith(release_notes.unwrap(release_notes.changelog_section(__version__)))
    assert "## " not in notes.replace("### ", "")  # no other version's section
    for name in ("trs398.exe", f"trs398-{__version__}-py3-none-any.whl", f"trs398-{__version__}.tar.gz",
                 "SHA256SUMS.txt"):
        assert f"`{name}`" in notes, name
    assert "{" not in notes


def test_section_ends_at_the_next_version():
    section = release_notes.changelog_section("2.1.0", CHANGELOG)
    assert section == "**New**\n\n### Fixed\n\n- Something."
    assert release_notes.changelog_section("2.0.0", CHANGELOG) == "- Older."


def test_notes_have_one_line_per_paragraph_and_list_item():
    text = ("**New: electron beams** in the app and\nthe library\n\n- First item,\n  wrapped.\n- Second.\n\n"
            "### Files\n\n| File | What |\n| --- | --- |\n| `a` | b |\n\nPlain\nparagraph.\n")
    assert release_notes.unwrap(text) == (
        "**New: electron beams** in the app and the library\n\n- First item, wrapped.\n- Second.\n\n"
        "### Files\n\n| File | What |\n| --- | --- |\n| `a` | b |\n\nPlain paragraph.\n")
    notes = release_notes.release_notes()
    assert "\n  " not in notes
    assert "Changes in every version" in notes.splitlines()[-1]


@pytest.mark.parametrize("version", ["2.2.0", "2.1", "1.0.0"])
def test_refuses_a_version_without_a_section(version):
    with pytest.raises(ValueError, match=f"no section for {re.escape(version)}"):
        release_notes.changelog_section(version, CHANGELOG)


def test_tag_must_name_this_version():
    release_notes.check_tag(f"v{__version__}")
    for tag in (__version__, f"v{__version__}.1", "v0.0.1", f"V{__version__}"):
        with pytest.raises(ValueError, match="does not match the package version"):
            release_notes.check_tag(tag)


def test_command_line_writes_the_notes_and_refuses_another_tag(tmp_path, capsys):
    out = tmp_path / "notes.md"
    assert release_notes.main(["--tag", f"v{__version__}", "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == release_notes.release_notes()
    assert release_notes.main(["--tag", "v0.0.1", "--out", str(tmp_path / "other.md")]) == 1
    assert "does not match" in capsys.readouterr().err
    assert not (tmp_path / "other.md").exists()


def test_program_name_agrees_everywhere():
    spec = (ROOT / "packaging" / "trs398.spec").read_text(encoding="utf-8")
    assert 'name="trs398"' in spec and release_notes.EXE == "trs398.exe"
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "dist/trs398.exe" in workflow and "packaging/trs398.spec" in workflow
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"{release_notes.REPO_URL}/releases/latest/download/trs398.exe" in readme


def test_program_carries_the_package_data_of_the_wheel():
    """The spec takes its data files from pyproject.toml, and the lab page and data tables are among them."""
    patterns = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["package-data"]
    assert {"data/*.json", "web/*.html"} <= set(patterns["trs398"])
    assert "package-data" in (ROOT / "packaging" / "trs398.spec").read_text(encoding="utf-8")
    package = ROOT / "src" / "trs398"
    assert (package / "web" / "output_lab.html").is_file()
    assert sorted(package.glob("data/*.json"))
