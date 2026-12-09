"""The dependency-free PDF writer and the worksheet layout."""

import dataclasses
import re
import zlib
from datetime import datetime
from pathlib import Path

import pytest

from trs398 import pdf, report
from trs398.cli import load_input

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _content(data: bytes) -> bytes:
    return b"".join(zlib.decompress(m) for m in re.findall(rb"stream\n(.*?)\nendstream", data, re.S))


def _check_structure(data: bytes) -> int:
    """Validate header, cross-reference offsets and trailer; return the page count."""
    assert data.startswith(b"%PDF-1.4\n") and data.rstrip().endswith(b"%%EOF")
    startxref = int(re.search(rb"startxref\n(\d+)\n%%EOF", data).group(1))
    assert data[startxref:startxref + 4] == b"xref"
    count = int(re.search(rb"xref\n0 (\d+)\n", data).group(1))
    offsets = re.findall(rb"(\d{10}) 00000 n \n", data)
    assert len(offsets) == count - 1
    for n, off in enumerate(offsets, 1):
        assert data[int(off):].startswith(b"%d 0 obj" % n), n
    pages = int(re.search(rb"/Type /Pages /Kids \[[^\]]*\] /Count (\d+)", data).group(1))
    assert len(re.findall(rb"/Type /Page /Parent", data)) == pages
    return pages


@pytest.mark.parametrize("name", ["6MV_SSD.toml", "10MV_FFF_SAD.toml", "halcyon_6FFF_SSD.toml"])
def test_worksheet_is_a_valid_pdf(name):
    r = load_input(EXAMPLES / name).calculate()
    data = report.to_pdf(r, created=datetime(2026, 1, 2, 3, 4, 5))
    pages = _check_structure(data)
    assert 1 <= pages <= 3
    text = _content(data)
    assert f"{r.dose_zref_cgy_per_mu:.4f}".encode() in text
    assert f"{r.k_tp:.5f}".encode() in text and f"{r.kq:.4f}".encode() in text
    assert b"Page 1 of" in text and b"(D:20260102030405)" in data


def test_output_is_deterministic_for_a_given_time():
    r = load_input(EXAMPLES / "6MV_SSD.toml").calculate()
    when = datetime(2026, 1, 2)
    assert report.to_pdf(r, created=when) == report.to_pdf(r, created=when)


def test_long_notes_flow_onto_more_pages_and_text_is_escaped():
    cal = load_input(EXAMPLES / "6MV_SSD.toml")
    long = dataclasses.replace(cal, notes="Parenthesis (test) and back\\slash. " * 400,
                               institution="Clinic (A) – été ≤ 中")
    data = report.to_pdf(long.calculate())
    assert _check_structure(data) >= 3
    text = _content(data)
    assert b"Parenthesis \\(test\\) and back\\\\slash." in text
    # WinAnsi: en dash and accents kept, <= substituted, other scripts replaced by '?'
    assert b"Clinic \\(A\\) \x96 \xe9t\xe9 <= ?" in text


def test_text_width_uses_helvetica_metrics():
    assert pdf.text_width("W", 1000) == 944
    assert pdf.text_width("i", 1000) == 222 and pdf.text_width("i", 1000, "bold") == 278
    assert pdf.text_width("–", 1000) == 556  # en dash
    assert pdf.rich_width("k_{TP}", 10) == pytest.approx(pdf.text_width("k", 10) + pdf.text_width("TP", 7.2))


def test_wrap_respects_width():
    lines = pdf.wrap("alpha beta gamma delta epsilon " * 10, 120, 9)
    assert len(lines) > 3
    assert all(pdf.text_width(line, 9) <= 120 for line in lines)
    assert pdf.wrap("x" * 200, 50, 9)[0] and all(pdf.text_width(t, 9) <= 50 for t in pdf.wrap("x" * 200, 50, 9))


def test_canvas_draws_markup_as_subscripts():
    c = pdf.Canvas()
    c.text(10, 20, "D_{w,Q}(z_{ref})", 10)
    ops = c.pages[0][0]
    assert "(D) Tj" in ops and "(w,Q) Tj" in ops and "-1.8 Ts" in ops


def test_cli_writes_pdf(tmp_path, capsys):
    from trs398.cli import main

    out = tmp_path / "w.pdf"
    assert main(["calibrate", "-i", str(EXAMPLES / "halcyon_6FFF_SSD.toml"), "-q", "--pdf", str(out)]) == 0
    assert _check_structure(out.read_bytes()) >= 1
