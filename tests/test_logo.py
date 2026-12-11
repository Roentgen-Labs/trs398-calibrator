"""Hospital logo on the reports: reading PNG and JPEG, and every way of attaching it."""

import io
import re
import struct
import zlib
from pathlib import Path

import pytest

from trs398 import cli, logo as logo_mod, report
from trs398.cli import EXAMPLE_SSD, load_input
from trs398.logo import LogoError, load_logo
from trs398.pdf import Canvas, logo_size, worksheet_pdf

from test_pdf import _check_structure, _content

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


# -- a small PNG writer that uses every filter type and can interlace ---------------------------
def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def _pack(samples: list[int], bits: int) -> bytes:
    if bits == 16:
        return b"".join(struct.pack(">H", v) for v in samples)
    if bits == 8:
        return bytes(samples)
    per, out = 8 // bits, bytearray()
    for k in range(0, len(samples), per):
        group = samples[k:k + per] + [0] * (per - len(samples[k:k + per]))
        byte = 0
        for v in group:
            byte = (byte << bits) | v
        out.append(byte)
    return bytes(out)


def _filter(ftype: int, line: bytes, prev: bytes, bpp: int) -> bytes:
    out = bytearray(len(line))
    for i, x in enumerate(line):
        a = line[i - bpp] if i >= bpp else 0
        b = prev[i]
        c = prev[i - bpp] if i >= bpp else 0
        if ftype == 1:
            pred = a
        elif ftype == 2:
            pred = b
        elif ftype == 3:
            pred = (a + b) >> 1
        elif ftype == 4:
            p = a + b - c
            pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            pred = a if pa <= pb and pa <= pc else b if pb <= pc else c
        else:
            pred = 0
        out[i] = (x - pred) & 0xFF
    return bytes(out)


def make_png(pixels: list[list[tuple[int, ...]]], ctype: int, bits: int = 8, interlace: bool = False,
             plte: bytes | None = None, trns: bytes | None = None) -> bytes:
    """``pixels[y][x]`` is a tuple of raw samples for the colour type."""
    h, w, ch = len(pixels), len(pixels[0]), CHANNELS[ctype]
    bpp = max(1, ch * bits // 8)
    raw, ftype = bytearray(), 0
    for x0, y0, dx, dy in (ADAM7 if interlace else ((0, 0, 1, 1),)):
        sub = [row[x0::dx] for row in pixels[y0::dy]]
        if not sub or not sub[0]:
            continue
        prev = bytes(len(_pack([s for px in sub[0] for s in px], bits)))
        for row in sub:
            line = _pack([s for px in row for s in px], bits)
            raw += bytes([ftype]) + _filter(ftype, line, prev, bpp)
            prev, ftype = line, (ftype + 1) % 5
    out = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, bits, ctype, 0, 0, int(interlace)))
    if plte:
        out += _chunk(b"PLTE", plte)
    if trns:
        out += _chunk(b"tRNS", trns)
    data = zlib.compress(bytes(raw))
    return out + _chunk(b"IDAT", data[:7]) + _chunk(b"IDAT", data[7:]) + _chunk(b"IEND", b"")


def _grid(w: int, h: int, fn) -> list[list[tuple[int, ...]]]:
    return [[fn(x, y) for x in range(w)] for y in range(h)]


def _decoded(logo) -> tuple[bytes, bytes | None]:
    return zlib.decompress(logo.data), None if logo.alpha is None else zlib.decompress(logo.alpha)


SIZES = [(1, 1), (5, 3), (9, 9), (17, 6)]


@pytest.mark.parametrize("interlace", [False, True])
@pytest.mark.parametrize("w,h", SIZES)
def test_rgba_and_grey_alpha_are_decoded_exactly(w, h, interlace):
    def rgba(x, y):
        return ((x * 37 + y) % 256, (y * 53) % 256, (x * y * 7) % 256, (x * 29 + y * 11) % 256)

    logo = load_logo(make_png(_grid(w, h, rgba), 6, interlace=interlace))
    color, alpha = _decoded(logo)
    px = [rgba(x, y) for y in range(h) for x in range(w)]
    assert color == bytes(v for p in px for v in p[:3]) and logo.color_space == "/DeviceRGB"
    assert alpha == bytes(p[3] for p in px) or (alpha is None and all(p[3] == 255 for p in px))

    logo = load_logo(make_png(_grid(w, h, lambda x, y: rgba(x, y)[::3]), 4, interlace=interlace))
    color, alpha = _decoded(logo)
    assert color == bytes(p[0] for p in px) and logo.color_space == "/DeviceGray"


@pytest.mark.parametrize("bits", [1, 2, 4, 8])
@pytest.mark.parametrize("interlace", [False, True])
def test_palette_with_transparency(bits, interlace):
    n = 1 << bits
    plte = bytes(v for k in range(n) for v in ((k * 40) % 256, (k * 90) % 256, 255 - k))
    trns = bytes([0, 128])  # index 0 transparent, 1 half, the rest opaque
    w, h = 11, 7
    idx = _grid(w, h, lambda x, y: ((x + 2 * y) % n,))
    color, alpha = _decoded(load_logo(make_png(idx, 3, bits, interlace, plte, trns)))
    flat = [i for row in idx for (i,) in row]
    assert color == bytes(v for i in flat for v in plte[3 * i:3 * i + 3])
    assert alpha == bytes(trns[i] if i < 2 else 255 for i in flat)


@pytest.mark.parametrize("bits", [1, 2, 4, 8, 16])
def test_grey_and_rgb_with_a_transparent_colour(bits):
    top = (1 << bits) - 1
    w, h = 13, 4
    grey = _grid(w, h, lambda x, y: ((x * y) % (top + 1),))
    color, alpha = _decoded(load_logo(make_png(grey, 0, bits, trns=struct.pack(">H", 0))))
    scale = 255 // top if bits < 8 else 1
    flat = [v for row in grey for (v,) in row]
    expected = [v * scale if bits <= 8 else v >> 8 for v in flat]
    assert color == bytes(expected)
    assert alpha == bytes(0 if v == 0 else 255 for v in flat)
    if bits >= 8:
        rgb = _grid(w, h, lambda x, y: (x * 9 % (top + 1), y * 70 % (top + 1), 5))
        key = rgb[1][2]
        color, alpha = _decoded(load_logo(make_png(rgb, 2, bits, interlace=True, trns=struct.pack(">HHH", *key))))
        shift = 8 if bits == 16 else 0
        assert color == bytes(v >> shift for row in rgb for p in row for v in p)
        assert alpha == bytes(0 if p == key else 255 for row in rgb for p in row)


def test_opaque_png_goes_into_the_pdf_unchanged():
    raw = make_png(_grid(20, 10, lambda x, y: (x * 12, y * 25, 99)), 2)
    logo = load_logo(raw, "a.png")
    idat, pos = b"", 8
    while pos < len(raw):
        (length,), kind = struct.unpack(">I", raw[pos:pos + 4]), raw[pos + 4:pos + 8]
        idat += raw[pos + 8:pos + 8 + length] if kind == b"IDAT" else b""
        pos += 12 + length
    assert logo.data == idat and logo.filter == "/FlateDecode"
    assert logo.alpha is None and "/Predictor 15 /Colors 3 /BitsPerComponent 8 /Columns 20" in logo.decode_parms
    # and the same pixels come out as when it is decoded here
    decoded = logo_mod._png(raw, "a.png", force_decode=True)
    assert zlib.decompress(decoded.data) == bytes(v for y in range(10) for x in range(20) for v in (x * 12, y * 25, 99))
    pal = load_logo(make_png(_grid(4, 4, lambda x, y: (x % 2,)), 3, 1, plte=b"\xff\x00\x00\x00\x00\xff"))
    assert pal.color_space == "[/Indexed /DeviceRGB 1 <ff00000000ff>]" and pal.bits == 1


def _jpeg(width=120, height=40, comps=3, sof=0xC0, bits=8, adobe=False) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    app14 = (b"\xff\xee" + struct.pack(">H", 14) + b"Adobe\x00\x64\x00\x00\x00\x00\x02") if adobe else b""
    frame = struct.pack(">BHHB", bits, height, width, comps) + b"".join(bytes([k + 1, 0x11, 0]) for k in range(comps))
    sof_seg = bytes([0xFF, sof]) + struct.pack(">H", len(frame) + 2) + frame
    return b"\xff\xd8" + app0 + app14 + sof_seg + b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00" + b"\x00" * 10 + b"\xff\xd9"


def test_jpeg_is_read_from_its_header():
    logo = load_logo(_jpeg(), "logo.jpg")
    assert (logo.width, logo.height, logo.color_space, logo.filter) == (120, 40, "/DeviceRGB", "/DCTDecode")
    assert logo.data == logo.original and logo.mime == "image/jpeg"
    assert load_logo(_jpeg(comps=1, sof=0xC2)).color_space == "/DeviceGray"
    assert load_logo(_jpeg(comps=4, adobe=True)).decode == "[1 0 1 0 1 0 1 0]"
    assert load_logo(_jpeg(comps=4)).decode == ""


@pytest.mark.parametrize("raw,message", [
    (b"GIF89a" + b"\x00" * 20, "GIF image"),
    (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "SVG drawing"),
    (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "WebP image"),
    (b"%PDF-1.4", "PDF document"),
    (b"hello", "must be a PNG or JPEG"),
    (_jpeg(bits=12), "12-bit"),
    (_jpeg(sof=0xC9), "arithmetic"),
    (_jpeg()[:30], "damaged or incomplete"),
    (make_png([[(1, 2, 3)]], 2)[:-20], "incomplete"),
    (make_png([[(1, 2, 3)]], 2).replace(b"IHDR", b"IHDr", 1), "damaged"),
])
def test_unusable_files_are_explained(raw, message):
    with pytest.raises(LogoError, match=message):
        load_logo(raw)


def test_size_limits(tmp_path, monkeypatch):
    big = tmp_path / "big.png"
    big.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(logo_mod.MAX_FILE_BYTES))
    with pytest.raises(LogoError, match="limit is 10 MB"):
        load_logo(big)
    with pytest.raises(LogoError, match="Cannot open the logo"):
        load_logo(tmp_path / "missing.png")
    monkeypatch.setattr(logo_mod, "MAX_DECODED_PIXELS", 50)
    with pytest.raises(LogoError, match="10 × 10 pixels with transparency"):
        load_logo(make_png(_grid(10, 10, lambda x, y: (1, 2, 3, 4)), 6))
    assert load_logo(make_png(_grid(10, 10, lambda x, y: (1, 2, 3)), 2)).width == 10  # passed through, not decoded


def test_logo_keeps_its_proportions_on_the_page():
    wide = load_logo(make_png(_grid(400, 50, lambda x, y: (0, 0, 0)), 2))
    tall = load_logo(make_png(_grid(50, 100, lambda x, y: (0, 0, 0)), 2))
    assert logo_size(wide) == pytest.approx((170, 21.25))
    assert logo_size(tall) == pytest.approx((20, 40))


# -- on the reports ------------------------------------------------------------------------------
@pytest.fixture
def alpha_png(tmp_path) -> Path:
    path = tmp_path / "hospital.png"
    path.write_bytes(make_png(_grid(60, 24, lambda x, y: (11, 92, 173, 0 if (x + y) % 5 == 0 else 255)), 6))
    return path


@pytest.mark.parametrize("name", ["6MV_SSD.toml", "halcyon_6FFF_SSD.toml", "electron_12MeV_Roos.toml",
                                  "electron_6MeV_Roos_crosscal.toml", "electron_18MeV_NE2571.toml"])
def test_pdf_with_logo(name, alpha_png):
    cal = load_input(EXAMPLES / name)
    cal.institution = "St. Example Hospital"
    r = cal.calculate()
    plain, branded = worksheet_pdf(r), worksheet_pdf(r, logo=alpha_png)
    assert _check_structure(branded) == _check_structure(plain)  # the logo does not add a page
    assert b"/Subtype /Image /Width 60 /Height 24" in branded and b"/SMask" in branded
    pages = [zlib.decompress(m) for m in re.findall(rb"/Length \d+ /Filter /FlateDecode >>\nstream\n(.*?)\nendstream",
                                                     branded, re.S)]
    drawn = [k for k, page in enumerate(pages) if b"/Im1 Do" in page]
    assert drawn == [0], "the logo is on the first page only"
    assert _content(branded).count(b"St. Example Hospital") == 1  # beside the logo, not again in the title band
    assert _content(plain).count(b"St. Example Hospital") == 1


def test_html_with_logo(alpha_png):
    r = load_input(EXAMPLES / "6MV_SSD.toml").calculate()
    html = report.to_html(r, logo=alpha_png)
    assert "<header class='brand'><img src='data:image/png;base64," in html
    assert report.to_html(r, logo=_jpeg()).count("data:image/jpeg;base64,") == 1
    assert "class='brand'" not in report.to_html(r)


def test_canvas_reuses_one_image_object():
    logo = load_logo(make_png([[(1, 2, 3)]], 2))
    c = Canvas()
    c.image(logo, 0, 0, 10, 10)
    c.new_page()
    c.image(logo, 0, 0, 10, 10)
    pdf = c.to_bytes()
    assert pdf.count(b"/Subtype /Image") == 1 and _check_structure(pdf) == 2


def test_cli_logo(tmp_path, alpha_png, capsys):
    pdf, html = tmp_path / "w.pdf", tmp_path / "w.html"
    assert cli.main(["calibrate", "-i", str(EXAMPLES / "6MV_SSD.toml"), "-q", "--pdf", str(pdf), "--html", str(html),
                     "--logo", str(alpha_png)]) == 0
    assert b"/Subtype /Image" in pdf.read_bytes() and "data:image/png" in html.read_text(encoding="utf-8")
    assert cli.main(["calibrate", "-i", str(EXAMPLES / "6MV_SSD.toml"), "-q", "--logo", str(alpha_png)]) == 0
    assert "--logo is used only with --pdf or --html" in capsys.readouterr().err
    bad = tmp_path / "logo.gif"
    bad.write_bytes(b"GIF89a" + bytes(20))
    assert cli.main(["calibrate", "-i", str(EXAMPLES / "6MV_SSD.toml"), "-q", "--pdf", str(pdf), "--logo", str(bad)]) == 1
    assert "this is a GIF image" in capsys.readouterr().err


def test_remembered_logo(tmp_path, alpha_png, monkeypatch):
    monkeypatch.setenv("TRS398_HOME", str(tmp_path / "home"))
    assert logo_mod.saved_logo() is None
    logo_mod.save_logo(load_logo(alpha_png))
    alpha_png.unlink()  # the original may move: a copy is kept
    again = logo_mod.saved_logo()
    assert again is not None and again.name == "hospital.png" and again.width == 60
    logo_mod.save_logo(load_logo(_jpeg(), "new.jpg"))
    assert sorted(p.name for p in (tmp_path / "home").iterdir()) == ["logo.jpg", "logo.json"]
    logo_mod.forget_logo()
    assert logo_mod.saved_logo() is None and not any((tmp_path / "home").iterdir())


@pytest.fixture
def tk_root():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    root.withdraw()
    yield root
    root.destroy()


def test_desktop_app_logo(tk_root, tmp_path, alpha_png, monkeypatch):
    from trs398.gui import App

    monkeypatch.setenv("TRS398_HOME", str(tmp_path / "home"))
    app = App(tk_root)
    assert app.logo is None and app.logo_text.get().startswith("none") and app.logo_remove.instate(["disabled"])
    app.load_toml_text(EXAMPLE_SSD)
    app.set_logo(alpha_png)
    assert app.logo_text.get() == "hospital.png, 60 × 24 pixels" and "until you remove it" in app.status.get()
    assert b"/Subtype /Image" in app.export_pdf(tmp_path / "w.pdf").read_bytes()
    with pytest.raises(LogoError):
        app.set_logo(b"GIF89a" + bytes(20))
    assert app.logo is not None  # a bad file leaves the current logo in place

    second = App(tk_root)  # remembered after a restart
    assert second.logo is not None and second.logo.name == "hospital.png"
    second.remove_logo()
    assert second.logo is None and logo_mod.saved_logo() is None and second.logo_remove.instate(["disabled"])
    second.load_toml_text(EXAMPLE_SSD)
    assert b"/Subtype /Image" not in second.export_pdf(tmp_path / "x.pdf").read_bytes()


def test_real_files_match_pillow(tmp_path):
    PIL = pytest.importorskip("PIL.Image")
    im = PIL.new("RGBA", (64, 33))
    im.putdata([((x * 7 + y) % 256, y * 3 % 256, x * y % 256, 0 if (x + y) % 11 == 0 else x * 13 % 256)
                for y in range(33) for x in range(64)])
    for mode in ("RGBA", "LA", "RGB", "L", "P", "1"):
        src = im.convert(mode) if mode != "P" else im.convert("RGB").quantize(37)
        buf = io.BytesIO()
        src.save(buf, "PNG")
        logo = logo_mod._png(buf.getvalue(), "x", force_decode=True)
        color, alpha = _decoded(logo)
        grey = mode in ("LA", "L", "1")
        ref = src.convert("LA" if grey else "RGBA").tobytes()
        n = 2 if grey else 4
        mine = bytearray(len(ref))
        for k in range(n - 1):
            mine[k::n] = color[k::n - 1]
        mine[n - 1::n] = alpha if alpha is not None else b"\xff" * (64 * 33)
        assert bytes(mine) == ref, mode
    for kw in ({}, {"progressive": True}):
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", **kw)
        assert (load_logo(buf.getvalue()).width, load_logo(buf.getvalue()).height) == (64, 33)
