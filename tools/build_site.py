"""Build the GitHub Pages site: ``python tools/build_site.py [--out _site] [--wheel path/to/trs398-*.whl]``.

The site has no server. Everything runs in the visitor's browser:

- ``index.html``: the home page. Its download link points to the Windows program of the latest GitHub Release.
- ``app/``: the Streamlit web app (``src/trs398/app.py``), run in the browser by stlite on Pyodide. It installs
  this package from the wheel next to it, so the calculator on the site is the one in this repository.
- ``lab/``: the photon output lab, with its data block filled in from the library (``trs398.lab.write_lab``).
- ``images/``: the screenshots from ``docs/images``.

Without ``--wheel`` the wheel is built with ``pip wheel``. Open ``_site/index.html`` through a local web server
(``python -m http.server -d _site``): the calculator cannot load from a ``file://`` page.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from trs398 import __version__, all_chambers, electron_chambers  # noqa: E402
from trs398.lab import write_lab  # noqa: E402

TEMPLATES = ROOT / "site"
IMAGES = ("desktop-app.png", "pdf-worksheet.png")
SITE_URL = "https://roentgen-labs.github.io/trs398-calibrator/"
REPO_URL = "https://github.com/Roentgen-Labs/trs398-calibrator"
#: the latest GitHub Release, and its Windows program (built by .github/workflows/release.yml)
RELEASE_URL = f"{REPO_URL}/releases/latest"
DOWNLOAD_URL = f"{RELEASE_URL}/download/trs398.exe"

#: stlite (Streamlit in the browser, https://github.com/whitphx/stlite). 1.14.0 runs Streamlit 1.65 on Python 3.14.
STLITE_VERSION = "1.14.0"


def chamber_count() -> int:
    """Chamber models in the library, counted as in docs/CHAMBERS.md."""
    chambers = {c.id: c for c in [*electron_chambers(), *all_chambers()]}
    return sum(not cid.startswith("other_") for cid in chambers)


def build_wheel(target: Path) -> Path:
    """Build this package's wheel into ``target`` and return it."""
    subprocess.run([sys.executable, "-m", "pip", "wheel", str(ROOT), "--no-deps", "-q", "-w", str(target)], check=True)
    wheels = sorted(target.glob(f"trs398-{__version__}-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"expected one trs398 {__version__} wheel in {target}, found {[w.name for w in wheels]}")
    return wheels[0]


def render(template: str, **values: str) -> str:
    """Fill in ``{{name}}`` placeholders; every placeholder must be given."""
    page = (TEMPLATES / template).read_text(encoding="utf-8")
    for name, value in values.items():
        page = page.replace("{{" + name + "}}", value)
    if "{{" in page:
        start = page.index("{{")
        raise ValueError(f"{template}: unfilled placeholder {page[start:page.index('}}', start) + 2]}")
    return page


def build(out: Path, wheel: Path) -> Path:
    """Write the site into ``out`` (emptied first) using the given wheel of this package."""
    if not wheel.name.startswith(f"trs398-{__version__}-") or wheel.suffix != ".whl":
        raise ValueError(f"{wheel.name} is not a wheel of trs398 {__version__}")
    if out.exists():
        shutil.rmtree(out)
    (out / "app").mkdir(parents=True)
    (out / "images").mkdir()

    common = {"version": __version__, "site_url": SITE_URL, "repo_url": REPO_URL}
    (out / "index.html").write_text(render("index.html", chambers=str(chamber_count()), release_url=RELEASE_URL,
                                           download_url=DOWNLOAD_URL, **common), encoding="utf-8")
    shutil.copyfile(wheel, out / "app" / wheel.name)
    (out / "app" / "index.html").write_text(
        render("app.html", stlite=STLITE_VERSION, wheel=wheel.name, **common), encoding="utf-8")
    (out / "lab").mkdir()
    write_lab(out / "lab" / "index.html")
    for name in IMAGES:
        shutil.copyfile(ROOT / "docs" / "images" / name, out / "images" / name)
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "_site", help="output folder, emptied first (default: _site)")
    parser.add_argument("--wheel", type=Path, help="wheel of this package to serve (default: build one with pip)")
    args = parser.parse_args(argv)
    if args.wheel:
        out = build(args.out, args.wheel)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            out = build(args.out, build_wheel(Path(tmp)))
    print(f"Site written to {out}")


if __name__ == "__main__":
    main()
