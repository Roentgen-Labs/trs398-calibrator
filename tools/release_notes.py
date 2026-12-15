"""Release notes for a version: its section of CHANGELOG.md, then what each file of the release is.

    python tools/release_notes.py                      # the notes for trs398.__version__
    python tools/release_notes.py --tag v1.4.0 --out notes.md

With ``--tag`` it first checks that the tag names this version (``v`` + ``trs398.__version__``), so a release
cannot carry files of another version. The release workflow (``.github/workflows/release.yml``) uses it.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from trs398 import __version__  # noqa: E402

CHANGELOG = ROOT / "CHANGELOG.md"
REPO_URL = "https://github.com/Roentgen-Labs/trs398-calibrator"
EXE = "trs398.exe"  #: the Windows program, as packaging/trs398.spec names it

FILES = """\
### Files

| File | What it is |
| --- | --- |
| `{exe}` | **The desktop app for Windows 10 and 11**, in one file: download it and double-click it. No Python and no installation, and it works offline. **Output lab…** in the app opens the photon output lab. |
| `trs398-{version}-py3-none-any.whl` | The Python package: the library, the command line (`trs398`), the desktop app and the web app. `pip install trs398-{version}-py3-none-any.whl`; the web app also needs `pip install streamlit`. |
| `trs398-{version}.tar.gz` | The source code of this version. |
| `SHA256SUMS.txt` | SHA-256 checksums of the files above. |

The program is not code-signed, so Windows may say that it protected your PC from an unrecognized app: click
**More info**, then **Run anyway**. To check the download, compare `Get-FileHash {exe}` (PowerShell) with
`SHA256SUMS.txt`.

Not a medical device: verify every result against the official IAEA publication and an independent calculation
before clinical use. Changes in every version: [CHANGELOG.md]({repo}/blob/main/CHANGELOG.md).
"""


def changelog_section(version: str, changelog: str | None = None) -> str:
    """The body of the ``## <version> — <date>`` section of the changelog, without its heading."""
    text = CHANGELOG.read_text(encoding="utf-8") if changelog is None else changelog
    match = re.search(rf"^## {re.escape(version)}(?: [^\n]*)?\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not match or not match.group(1).strip():
        raise ValueError(f"CHANGELOG.md has no section for {version}: add '## {version} — <date>' before releasing")
    return match.group(1).strip()


def unwrap(markdown: str) -> str:
    """Join hard-wrapped lines into one line per paragraph or list item: a release page shows every line break."""
    lines: list[str] = []
    for line in markdown.split("\n"):
        text = line.strip()
        previous = lines[-1].strip() if lines else ""
        starts_block = re.match(r"([-*>|#]|\d+\.)(\s|$)|#|\|", text)
        if text and previous and not starts_block and not previous.startswith(("#", "|")):
            lines[-1] = f"{lines[-1].rstrip()} {text}"
        else:
            lines.append(line.rstrip())
    return "\n".join(lines)


def check_tag(tag: str, version: str = __version__) -> None:
    """Refuse a tag that does not name this version of the package."""
    if tag != f"v{version}":
        raise ValueError(f"tag {tag!r} does not match the package version {version} (trs398.__version__): "
                         f"tag v{version}, or change the version first")


def release_notes(version: str = __version__, changelog: str | None = None) -> str:
    """The notes of the GitHub Release of ``version``."""
    files = FILES.format(exe=EXE, version=version, repo=REPO_URL)
    return unwrap(f"{changelog_section(version, changelog)}\n\n{files}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tag", help="the release's tag, checked against the package version")
    parser.add_argument("--out", type=Path, help="write the notes to this file instead of printing them")
    args = parser.parse_args(argv)
    try:
        if args.tag:
            check_tag(args.tag)
        notes = release_notes()
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.out:
        args.out.write_text(notes, encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")  # the notes have characters outside the Windows console's code page
        sys.stdout.write(notes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
