"""The GitHub Pages site (tools/build_site.py): every page is filled in, and every link on the home page leads somewhere."""

import importlib.util
import re
from pathlib import Path

import pytest

from trs398 import __version__, lab

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("build_site", ROOT / "tools" / "build_site.py")
build_site = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_site)


@pytest.fixture(scope="module")
def site(tmp_path_factory) -> Path:
    tmp = tmp_path_factory.mktemp("site")
    wheel = tmp / f"trs398-{__version__}-py3-none-any.whl"
    wheel.write_bytes(b"not a real wheel")  # the build only copies it
    return build_site.build(tmp / "_site", wheel)


def test_site_has_every_page(site):
    for path in ("index.html", "app/index.html", f"app/trs398-{__version__}-py3-none-any.whl", "lab/index.html",
                 *(f"images/{name}" for name in build_site.IMAGES)):
        assert (site / path).is_file(), path
    for page in ("index.html", "app/index.html"):
        assert "{{" not in (site / page).read_text(encoding="utf-8"), page


def test_home_page_shows_the_version_and_the_library(site):
    page = (site / "index.html").read_text(encoding="utf-8")
    assert f"version {__version__}" in page
    assert f"{build_site.chamber_count()} chamber models" in page
    assert build_site.chamber_count() > 100


def test_calculator_installs_this_version_with_a_pinned_stlite(site):
    page = (site / "app" / "index.html").read_text(encoding="utf-8")
    assert f'"./trs398-{__version__}-py3-none-any.whl"' in page
    assert re.fullmatch(r"\d+\.\d+\.\d+", build_site.STLITE_VERSION)
    assert page.count(f"@stlite/browser@{build_site.STLITE_VERSION}/build/") == 2
    assert 'run_module("trs398.app", run_name="__main__")' in page


def test_lab_has_the_library_data(site):
    page = (site / "lab" / "index.html").read_text(encoding="utf-8")
    assert lab.PLACEHOLDER not in page and "window.TRS398 = " in page


def test_home_page_links_lead_to_files_in_the_site(site):
    page = (site / "index.html").read_text(encoding="utf-8")
    links = set(re.findall(r'(?:href|src)="(?!https?:|data:|#)([^"]+)"', page))
    assert {"app/", "lab/", "images/pdf-worksheet.png"} <= links
    for link in links:
        target = site / link.split("#")[0]
        assert (target / "index.html" if link.endswith("/") else target).is_file(), link


def test_refuses_a_wheel_of_another_version(tmp_path):
    wheel = tmp_path / "trs398-0.0.1-py3-none-any.whl"
    wheel.write_bytes(b"")
    with pytest.raises(ValueError, match="not a wheel of trs398"):
        build_site.build(tmp_path / "_site", wheel)


def test_home_page_offers_the_windows_program_of_the_latest_release(site):
    page = (site / "index.html").read_text(encoding="utf-8")
    assert build_site.RELEASE_URL == f"{build_site.REPO_URL}/releases/latest"
    assert build_site.DOWNLOAD_URL == f"{build_site.RELEASE_URL}/download/trs398.exe"
    assert f'href="{build_site.DOWNLOAD_URL}"' in page
    assert f'href="{build_site.RELEASE_URL}"' in page


def test_home_page_anchors_lead_to_sections(site):
    page = (site / "index.html").read_text(encoding="utf-8")
    anchors = set(re.findall(r'href="#([^"]+)"', page))
    assert "download" in anchors
    assert anchors <= set(re.findall(r'id="([^"]+)"', page))
