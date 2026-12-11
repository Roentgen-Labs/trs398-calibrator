"""Printable PDF worksheet, written with the standard library only.

The PDF uses the 14 standard fonts (Helvetica family, WinAnsi encoding), so nothing is embedded
and no third-party package is needed. Characters outside Windows-1252 are replaced. Labels may use
a small markup for subscripts and superscripts: ``"D_{w,Q}(z_{ref})"``, ``"cm^{2}"``.

>>> from trs398.cli import load_input            # doctest: +SKIP
>>> pdf = worksheet_pdf(load_input("examples/6MV_SSD.toml").calculate())  # doctest: +SKIP
>>> open("worksheet.pdf", "wb").write(pdf)       # doctest: +SKIP
"""

from __future__ import annotations

import hashlib
import re
import statistics
import zlib
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Sequence

from . import __version__
from .logo import Logo, load_logo

A4 = (595.28, 841.89)
Color = tuple[float, float, float]

# Glyph widths (1/1000 em) of Helvetica and Helvetica-Bold for WinAnsi codes 32-255 (Adobe AFM).
_W_HELV = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556,
    556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778,
    722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278,
    278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584, 278,
    556, 0, 222, 556, 333, 1000, 556, 556, 333, 1000, 667, 333, 1000, 0, 611, 0,  # 0x80-0x8F
    0, 222, 222, 333, 333, 350, 556, 1000, 333, 1000, 500, 333, 944, 0, 500, 667,  # 0x90-0x9F
    278, 333, 556, 556, 556, 556, 260, 556, 333, 737, 370, 556, 584, 333, 737, 333, 400, 584, 333, 333,
    333, 556, 537, 278, 333, 333, 365, 556, 834, 834, 834, 611, 667, 667, 667, 667, 667, 667, 1000, 722,
    667, 667, 667, 667, 278, 278, 278, 278, 722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722,
    722, 667, 667, 611, 556, 556, 556, 556, 556, 556, 889, 500, 556, 556, 556, 556, 278, 278, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 584, 611, 556, 556, 556, 556, 500, 556, 500,
]
_W_HEBO = [
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556,
    556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778,
    722, 278, 556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333,
    278, 333, 584, 556, 333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
    611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584, 278,
    556, 0, 278, 556, 500, 1000, 556, 556, 333, 1000, 667, 333, 1000, 0, 611, 0,  # 0x80-0x8F
    0, 278, 278, 500, 500, 350, 556, 1000, 333, 1000, 556, 333, 944, 0, 500, 667,  # 0x90-0x9F
    278, 333, 556, 556, 556, 556, 280, 556, 333, 737, 370, 556, 584, 333, 737, 333, 400, 584, 333, 333,
    333, 611, 556, 278, 333, 333, 365, 556, 834, 834, 834, 611, 722, 722, 722, 722, 722, 722, 1000, 722,
    667, 667, 667, 667, 278, 278, 278, 278, 722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722,
    722, 667, 667, 611, 556, 556, 556, 556, 556, 556, 889, 556, 556, 556, 556, 556, 278, 278, 278, 278,
    611, 611, 611, 611, 611, 611, 611, 584, 611, 611, 611, 611, 611, 556, 611, 556,
]
_FONTS = {  # style -> (resource name, base font, widths)
    "regular": ("F1", "Helvetica", _W_HELV),
    "bold": ("F2", "Helvetica-Bold", _W_HEBO),
    "italic": ("F3", "Helvetica-Oblique", _W_HELV),
}
# Characters outside Windows-1252 that have a readable stand-in.
_SUBSTITUTE = str.maketrans({
    "\u2212": "-", "\u2264": "<=", "\u2265": ">=", "\u2248": "~", "\u2192": "->", "\u2190": "<-",
    "\u00a0": " ", "\u2009": " ", "\u202f": " ", "\u2010": "-", "\u2011": "-", "\u2032": "'",
    "\u03ba": "k", "\u0394": "Delta ", "\u03c3": "sigma", "\u2080": "0", "\u2081": "1", "\u2082": "2",
    "\u00b7": "\u00b7",
})
_MARKUP = re.compile(r"([_^])\{([^}]*)\}")

INK: Color = (0.106, 0.141, 0.188)
MUTED: Color = (0.36, 0.40, 0.46)
RULE: Color = (0.80, 0.83, 0.87)
ACCENT: Color = (0.043, 0.36, 0.678)
BAND: Color = (0.86, 0.915, 0.97)
HEAD: Color = (0.94, 0.953, 0.97)
OK: tuple[Color, Color] = ((0.89, 0.96, 0.90), (0.09, 0.42, 0.18))
BAD: tuple[Color, Color] = ((0.99, 0.91, 0.89), (0.68, 0.12, 0.09))
WARN: tuple[Color, Color] = ((1.0, 0.96, 0.88), (0.58, 0.34, 0.0))
INFO: tuple[Color, Color] = ((0.92, 0.95, 0.99), (0.10, 0.33, 0.60))


def _clean(text: str) -> str:
    return str(text).translate(_SUBSTITUTE)


def _encode(text: str) -> bytes:
    return _clean(text).encode("cp1252", errors="replace")


def _escape(raw: bytes) -> bytes:
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)").replace(b"\r", b"\\r")


def text_width(text: str, size: float, style: str = "regular") -> float:
    """Width in points of plain ``text`` set in ``style`` at ``size``."""
    widths = _FONTS[style][2]
    return sum(widths[b - 32] if b >= 32 else 0 for b in _encode(text)) * size / 1000.0


def _runs(text: str) -> list[tuple[str, str]]:
    """Split markup into (mode, text) runs; mode is '', '_' (subscript) or '^' (superscript)."""
    out, pos = [], 0
    for m in _MARKUP.finditer(text):
        if m.start() > pos:
            out.append(("", text[pos:m.start()]))
        out.append((m.group(1), m.group(2)))
        pos = m.end()
    if pos < len(text):
        out.append(("", text[pos:]))
    return out


def rich_width(text: str, size: float, style: str = "regular") -> float:
    return sum(text_width(t, size * (0.72 if mode else 1.0), style) for mode, t in _runs(text))


def _num(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _rgb(c: Color) -> str:
    return " ".join(_num(x) for x in c)


class Canvas:
    """Pages of drawing operations; coordinates are in points from the top-left corner."""

    def __init__(self, size: tuple[float, float] = A4):
        self.width, self.height = size
        self.pages: list[list[str]] = []
        self.images: list[Logo] = []  # image n is resource /Im{n+1}
        self.current = -1
        self.new_page()

    def new_page(self) -> None:
        self.pages.append([])
        self.current = len(self.pages) - 1

    def goto(self, index: int) -> None:
        """Draw on an existing page (0-based), e.g. to add footers once the page count is known."""
        self.current = index

    @property
    def _ops(self) -> list[str]:
        return self.pages[self.current]

    # -- drawing ----------------------------------------------------------------------------
    def text(self, x: float, y: float, text: str, size: float = 9, style: str = "regular",
             color: Color = INK, align: str = "left") -> float:
        """Draw ``text`` (with sub/superscript markup) with its baseline at ``y``; returns its width."""
        width = rich_width(text, size, style)
        if align == "right":
            x -= width
        elif align == "center":
            x -= width / 2
        font = _FONTS[style][0]
        parts = [f"BT {_rgb(color)} rg 1 0 0 1 {_num(x)} {_num(self.height - y)} Tm"]
        for mode, chunk in _runs(text):
            if not chunk:
                continue
            fs = size * 0.72 if mode else size
            rise = -0.18 * size if mode == "_" else (0.36 * size if mode == "^" else 0.0)
            escaped = _escape(_encode(chunk)).decode("latin-1")
            parts.append(f"/{font} {_num(fs)} Tf {_num(rise)} Ts ({escaped}) Tj")
        parts.append("0 Ts ET")
        self._ops.append(" ".join(parts))
        return width

    def line(self, x1: float, y1: float, x2: float, y2: float, width: float = 0.5, color: Color = RULE) -> None:
        self._ops.append(f"{_rgb(color)} RG {_num(width)} w {_num(x1)} {_num(self.height - y1)} m "
                         f"{_num(x2)} {_num(self.height - y2)} l S")

    def rect(self, x: float, y: float, w: float, h: float, fill: Color | None = None,
             stroke: Color | None = None, width: float = 0.5) -> None:
        if fill is None and stroke is None:
            return
        ops = []
        if fill is not None:
            ops.append(f"{_rgb(fill)} rg")
        if stroke is not None:
            ops.append(f"{_rgb(stroke)} RG {_num(width)} w")
        paint = "B" if fill is not None and stroke is not None else ("f" if fill is not None else "S")
        ops.append(f"{_num(x)} {_num(self.height - y - h)} {_num(w)} {_num(h)} re {paint}")
        self._ops.append(" ".join(ops))

    def image(self, img: Logo, x: float, y: float, w: float, h: float) -> None:
        """Draw ``img`` scaled to ``w`` x ``h`` points with its top-left corner at (x, y)."""
        if img not in self.images:
            self.images.append(img)
        name = f"Im{self.images.index(img) + 1}"
        self._ops.append(f"q {_num(w)} 0 0 {_num(h)} {_num(x)} {_num(self.height - y - h)} cm /{name} Do Q")

    # -- output -----------------------------------------------------------------------------
    def to_bytes(self, title: str = "", author: str = "", subject: str = "",
                 created: datetime | None = None, compress: bool = True) -> bytes:
        created = created or datetime.now()
        objects: list[bytes] = []  # object n is objects[n - 1]

        def add(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        def stream(content: bytes) -> bytes:
            if compress:
                content = zlib.compress(content, 9)
                return b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(content) + content + b"\nendstream"
            return b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"

        def info_string(text: str) -> bytes:
            return b"(" + _escape(_encode(text)) + b")"

        catalog = add(b"")  # placeholder, filled in below
        pages_obj = add(b"")
        font_refs = []
        for name, base, _ in _FONTS.values():
            ref = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % base.encode())
            font_refs.append(f"/{name} {ref} 0 R")
        stamp = created.strftime("D:%Y%m%d%H%M%S")
        info = add(b"<< /Title " + info_string(title) + b" /Author " + info_string(author)
                   + b" /Subject " + info_string(subject) + b" /Producer " + info_string(f"trs398 {__version__}")
                   + b" /Creator " + info_string("trs398 worksheet") + f" /CreationDate ({stamp}) >>".encode())
        image_refs = []
        for n, img in enumerate(self.images, 1):
            mask = ""
            if img.alpha is not None:
                smask = add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
                            b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n"
                            % (img.width, img.height, len(img.alpha)) + img.alpha + b"\nendstream")
                mask = f" /SMask {smask} 0 R"
            extra = (f" /DecodeParms {img.decode_parms}" if img.decode_parms else "") + (
                f" /Decode {img.decode}" if img.decode else "")
            head = (f"<< /Type /XObject /Subtype /Image /Width {img.width} /Height {img.height} "
                    f"/ColorSpace {img.color_space} /BitsPerComponent {img.bits} /Filter {img.filter}{extra}{mask} "
                    f"/Length {len(img.data)} >>\nstream\n").encode("latin-1")
            ref = add(head + img.data + b"\nendstream")
            image_refs.append(f"/Im{n} {ref} 0 R")
        xobjects = f" /XObject << {' '.join(image_refs)} >>" if image_refs else ""
        resources = ("<< /Font << " + " ".join(font_refs) + " >>" + xobjects + " >>").encode()
        kids = []
        for ops in self.pages:
            content = add(stream("\n".join(ops).encode("latin-1")))
            page = add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %s %s] /Resources %s /Contents %d 0 R >>"
                       % (pages_obj, _num(self.width).encode(), _num(self.height).encode(), resources, content))
            kids.append(f"{page} 0 R")
        objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages_obj
        objects[pages_obj - 1] = (f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>").encode()

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for n, body in enumerate(objects, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
        doc_id = hashlib.md5(bytes(out)).hexdigest().encode()
        out += (b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R /ID [<%s> <%s>] >>\nstartxref\n%d\n%%%%EOF\n"
                % (len(objects) + 1, catalog, info, doc_id, doc_id, xref))
        return bytes(out)


def _fit(text: str, width: float, size: float, style: str = "regular") -> str:
    """Shorten ``text`` with '...' until it fits in ``width``."""
    if text_width(text, size, style) <= width:
        return text
    while len(text) > 1 and text_width(text + "...", size, style) > width:
        text = text[:-1]
    return text.rstrip(" .,") + "..."


def wrap(text: str, width: float, size: float, style: str = "regular") -> list[str]:
    """Break plain ``text`` into lines no wider than ``width`` points."""
    lines: list[str] = []
    for paragraph in str(text).split("\n"):
        words, line = paragraph.split(" "), ""
        for word in words:
            trial = f"{line} {word}" if line else word
            if rich_width(trial, size, style) <= width or not line:
                line = trial
                while rich_width(line, size, style) > width and len(line) > 1:  # one very long word
                    cut = len(line)
                    while cut > 1 and rich_width(line[:cut], size, style) > width:
                        cut -= 1
                    lines.append(line[:cut])
                    line = line[cut:]
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


# ---------------------------------------------------------------------------------------------
# worksheet layout


@dataclass
class _Col:
    title: str
    width: float
    align: str = "left"


class _Layout:
    """Top-to-bottom flow on A4 pages with a running footer."""

    left, right, top, bottom = 36.0, A4[0] - 36.0, 36.0, A4[1] - 50.0

    def __init__(self, footer_left: str, running_head: str = ""):
        self.c = Canvas()
        self.y = self.top
        self.footer_left = footer_left
        self.running_head = running_head

    @property
    def width(self) -> float:
        return self.right - self.left

    def ensure(self, height: float) -> None:
        if self.y + height > self.bottom:
            self.c.new_page()
            self.y = self.top
            if self.running_head:
                self.c.text(self.left, self.y + 8, self.running_head, 8, "regular", MUTED)
                self.c.text(self.right, self.y + 8, "(continued)", 8, "italic", MUTED, "right")
                self.y += 16

    def section(self, title: str, keep: float = 40) -> None:
        """Heading with a rule; ``keep`` is the space needed below it to avoid an orphaned heading."""
        self.ensure(keep + 28)
        self.y += 10
        self.c.text(self.left, self.y + 9, title, 10, "bold", ACCENT)
        self.y += 13
        self.c.line(self.left, self.y, self.right, self.y, 1.0, ACCENT)
        self.y += 5

    def kv(self, rows: Sequence[tuple[str, str]], x: float, width: float, label_width: float,
           size: float = 8.5) -> float:
        """Label/value rows in a column starting at the current y; returns the height used."""
        y0 = y = self.y
        for label, value in rows:
            lines = wrap(value, width - label_width - 4, size)
            height = 4 + 11 * len(lines)
            self.c.text(x, y + 10, label, size, "regular", MUTED)
            for k, line in enumerate(lines):
                self.c.text(x + label_width, y + 10 + 11 * k, line, size, "regular", INK)
            y += height
            self.c.line(x, y, x + width, y, 0.4)
        return y - y0

    def table(self, cols: Sequence[_Col], rows: Iterable[Sequence[str]], x: float | None = None,
              size: float = 8.5, header_lines: int = 1, bold_rows: Sequence[int] = (),
              bold_cols: int | None = None) -> float:
        """Grid with a shaded header row; cell text is wrapped. Returns the height used."""
        x = self.left if x is None else x
        total = sum(c.width for c in cols)
        y0 = self.y
        head_h = 6 + 10 * header_lines
        self.c.rect(x, self.y, total, head_h, fill=HEAD)
        cx = x
        for col in cols:
            for k, part in enumerate(col.title.split("\n")):
                tx = cx + 4 if col.align == "left" else (cx + col.width - 4 if col.align == "right" else cx + col.width / 2)
                self.c.text(tx, self.y + 11 + 10 * k, part, size - 0.5, "bold", INK, col.align)
            cx += col.width
        self.y += head_h
        for n, row in enumerate(rows):
            cells = [wrap(text, col.width - 8, size) for text, col in zip(row, cols)]
            height = 5 + 11 * max(len(c) for c in cells)
            if self.y + height > self.bottom:
                self.c.line(x, self.y, x + total, self.y, 0.6, MUTED)
                self.ensure(height + head_h)
            cx = x
            for j, (lines, col) in enumerate(zip(cells, cols)):
                bold = n in bold_rows and (bold_cols is None or j < bold_cols)
                style = "bold" if bold else "regular"
                for k, line in enumerate(lines):
                    tx = cx + 4 if col.align == "left" else (cx + col.width - 4 if col.align == "right" else cx + col.width / 2)
                    self.c.text(tx, self.y + 10.5 + 11 * k, line, size, style, INK, col.align)
                cx += col.width
            self.y += height
            self.c.line(x, self.y, x + total, self.y, 0.4)
        return self.y - y0

    def paragraph(self, text: str, size: float = 8.5, color: Color = INK, style: str = "regular",
                  indent: float = 0.0) -> None:
        for line in wrap(text, self.width - indent, size, style):
            self.ensure(12)
            self.c.text(self.left + indent, self.y + 9, line, size, style, color)
            self.y += 11.5

    def section_pair(self, left_title: str, right_title: str, split: float) -> None:
        """Two section headings side by side; ``split`` is the x where the right column starts."""
        self.ensure(40)
        self.y += 10
        for x0, x1, title in ((self.left, split - 16, left_title), (split, self.right, right_title)):
            self.c.text(x0, self.y + 9, title, 10, "bold", ACCENT)
            self.c.line(x0, self.y + 13, x1, self.y + 13, 1.0, ACCENT)
        self.y += 18

    def finish(self) -> Canvas:
        n = len(self.c.pages)
        for k in range(n):
            self.c.goto(k)
            y = A4[1] - 34
            self.c.line(self.left, y - 10, self.right, y - 10, 0.5)
            self.c.text(self.left, y, self.footer_left, 7, "regular", MUTED)
            self.c.text(self.right, y, f"Page {k + 1} of {n}", 7, "regular", MUTED, "right")
            self.c.text(self.left, y + 9, "Not a medical device. Verify against the official IAEA publication and an "
                        "independent calculation before clinical use.", 6.5, "italic", MUTED)
        return self.c


def _status(r) -> tuple[str, tuple[Color, Color]]:
    if r.deviation_pct is None:
        return "No output check", INFO
    if abs(r.deviation_pct) <= r.inputs.tolerance_pct:
        return "Within tolerance", OK
    return "Outside tolerance", BAD


def _photon_sections(r) -> tuple[list, list]:
    """Worksheet sections 1 and 2 for a photon beam."""
    i = r.inputs
    cal_tpr = i._calibration_tpr()
    s1 = [
        ("Beam", f"{i.nominal_energy or '-'}" + (" FFF" if i.fff and "FFF" not in i.nominal_energy.upper() else "")
         + ("" if i.fff else ", flattened")),
        ("Beam quality", f"TPR_{{20,10}} = {i.tpr2010:.3f}"),
        ("Set-up", f"{i.setup} = {i.distance_cm:g} cm"),
        ("Field size", f"{i.field_size_cm:g} cm x {i.field_size_cm:g} cm"),
        ("Reference depth", f"z_{{ref}} = {i.z_ref:g} g/cm\u00b2"),
    ]
    if i.nominal_dose_rate:
        s1.append(("Nominal dose rate", f"{i.nominal_dose_rate:g} MU/min"))
    s1.append(("Phantom", i.phantom or "Water"))
    s2 = [
        ("Chamber", r.chamber.name + (f", s/n {i.chamber_serial}" if i.chamber_serial else "")),
        *_match_row(r),
        ("Electrometer", (i.electrometer or "-") + (f", s/n {i.electrometer_serial}" if i.electrometer_serial else "")),
        ("N_{D,w,Q0}", f"{i.ndw:.6g} {i.ndw_unit_label()}"),
        ("Calibration quality", "^{60}Co" if cal_tpr is None else f"photon beam, TPR_{{20,10}} = {cal_tpr:.3f}"),
        ("Laboratory / date", f"{i.calibration_laboratory or '-'} / {i.calibration_date or '-'}"),
        ("Reference T_{0} / P_{0}", f"{i.t0_c:g} \u00b0C / {i.p0_kpa:.3f} kPa ({i.p0_kpa * 10:.1f} hPa)"),
        ("Voltage / polarity", f"{(i.polarizing_voltage or i.v1 or 0):g} V / "
         + ("positive" if i.user_polarity == "+" else "negative") + " (user)"),
    ]
    return s1, s2


def _match_row(r) -> list[tuple[str, str]]:
    return [] if r.match is None else [("  k_{Q} values of", f"{r.match.chamber_name} (Rev.1)")]


def _electron_sections(r) -> tuple[list, list]:
    """Worksheet sections 1 and 2 for an electron beam."""
    i, ch = r.inputs, r.chamber
    s1 = [
        ("Beam", i.nominal_energy or "-"),
        ("Beam quality", f"R_{{50}} = {r.r50:.3f} g/cm\u00b2"),
        ("  basis", "depth-dose curve" if i.i50 is None else f"R_{{50,ion}} = {i.i50:g} g/cm\u00b2, Eq. (37)"),
        ("Reference depth", f"z_{{ref}} = {r.z_ref:.2f} g/cm\u00b2 (0.6 R_{{50}} - 0.1)" if i.z_ref is None
         else f"z_{{ref}} = {r.z_ref:.2f} g/cm\u00b2 (entered)"),
        ("SSD / field size", f"{i.ssd_cm:g} cm / {i.field_size_cm:g} cm x {i.field_size_cm:g} cm"),
    ]
    if i.applicator:
        s1.append(("Applicator", i.applicator))
    if i.nominal_dose_rate:
        s1.append(("Nominal dose rate", f"{i.nominal_dose_rate:g} MU/min"))
    s1.append(("Phantom", i.phantom or "Water"))
    s2 = [
        ("Chamber", f"{ch.name}" + (f", s/n {i.chamber_serial}" if i.chamber_serial else "")),
        *_match_row(r),
        ("Chamber position", (f"axis at {r.z_chamber:.2f} g/cm\u00b2 (z_{{ref}} + 0.5 r_{{cyl}})" if ch.cylindrical
                              else f"window inner surface at {r.z_chamber:.2f} g/cm\u00b2")),
        ("Electrometer", (i.electrometer or "-") + (f", s/n {i.electrometer_serial}" if i.electrometer_serial else "")),
        ("N_{D,w,Q0}", f"{i.ndw:.6g} {i.ndw_unit_label()}"),
        ("Calibration quality", "^{60}Co" if r.calibration_r50 is None
         else f"electron beam, R_{{50}} = {r.calibration_r50:.2f} g/cm\u00b2"),
        ("Laboratory / date", f"{i.calibration_laboratory or '-'} / {i.calibration_date or '-'}"),
        ("Reference T_{0} / P_{0}", f"{i.t0_c:g} \u00b0C / {i.p0_kpa:.3f} kPa ({i.p0_kpa * 10:.1f} hPa)"),
        ("Voltage / polarity", f"{(i.polarizing_voltage or i.v1 or 0):g} V / "
         + ("positive" if i.user_polarity == "+" else "negative") + " (user)"),
    ]
    if i.calibration_method:
        s2.insert(5 + len(_match_row(r)), ("  method", i.calibration_method))
    return s1, s2


LOGO_BOX = (170.0, 40.0)  # largest logo on the worksheet, points (60 x 14 mm)


def logo_size(logo: Logo, box: tuple[float, float] = LOGO_BOX) -> tuple[float, float]:
    """Width and height in points of ``logo`` scaled to fit ``box``, keeping its proportions."""
    w, h = box
    return (w, w / logo.aspect) if logo.aspect > w / h else (h * logo.aspect, h)


def worksheet_pdf(r, created: datetime | None = None, logo: Logo | str | bytes | None = None) -> bytes:
    """Render a photon or electron calibration result as an A4 PDF worksheet.

    ``logo``: a PNG or JPEG file (path, bytes or :class:`~trs398.logo.Logo`) printed at the top of the first page,
    with the institution name beside it.
    """
    from .report import decimals, modality, reading_sets, uncertainty_budget

    i = r.inputs
    electron = modality(r) == "electron"
    kind = modality(r)
    unit = i.reading_unit or "nC"
    created = created or datetime.now()
    when = i.date or created.strftime("%Y-%m-%d")
    beam = " ".join(x for x in (i.accelerator, i.nominal_energy) if x) or f"{kind.capitalize()} beam"
    lay = _Layout(f"trs398 {__version__}  |  IAEA TRS-398 Rev.1 (2024)  |  generated {created:%Y-%m-%d %H:%M}",
                  f"TRS-398 Rev.1 worksheet  |  {beam}  |  {when}")
    c = lay.c
    L, R, W = lay.left, lay.right, lay.width

    # -- letterhead: logo and institution ------------------------------------------------------
    logo = None if logo is None else load_logo(logo)
    if logo is not None:
        lw, lh = logo_size(logo)
        c.image(logo, L, lay.y, lw, lh)
        if i.institution:
            c.text(L + lw + 14, lay.y + lh / 2 + 4, _fit(i.institution, W - lw - 14, 12, "bold"), 12, "bold", INK)
        lay.y += lh + 8

    # -- title band --------------------------------------------------------------------------
    c.rect(L, lay.y, W, 58, fill=BAND)
    c.text(L + 12, lay.y + 21, f"Absorbed dose to water in a high-energy {kind} beam", 14, "bold", INK)
    c.text(L + 12, lay.y + 36, f"Reference dosimetry worksheet  |  IAEA TRS-398 Rev.1 (2024), Chapter {7 if electron else 6}", 8.5, "regular", MUTED)
    c.text(L + 12, lay.y + 50, beam, 9, "bold", ACCENT)
    if i.institution and logo is None:
        c.text(R - 12, lay.y + 36, _fit(i.institution, W * 0.38, 9.5, "bold"), 9.5, "bold", INK, "right")
    c.text(R - 12, lay.y + 50, f"Date of measurement: {when}", 8.5, "regular", INK, "right")
    lay.y += 66

    # -- key results -------------------------------------------------------------------------
    label, (fill, ink) = _status(r)
    boxes = [("D_{w,Q}(z_{ref})", f"{r.dose_zref_cgy_per_mu:.4f}", "cGy/MU", None)]
    if r.dose_zmax_cgy_per_mu is not None:
        boxes.append(("D_{w,Q}(z_{max})", f"{r.dose_zmax_cgy_per_mu:.4f}", "cGy/MU", None))
    if r.deviation_pct is not None:
        boxes.append((f"Deviation from {i.expected_cgy_per_mu:g} cGy/MU", f"{r.deviation_pct:+.2f} %",
                      f"tolerance \u00b1{i.tolerance_pct:g} %", None))
    boxes.append(("Output check", label, f"k_{{Q,Q0}} = {r.kq:.4f}", (fill, ink)))
    gap = 8
    bw = (W - gap * (len(boxes) - 1)) / len(boxes)
    for n, (title, value, sub, colors) in enumerate(boxes):
        x = L + n * (bw + gap)
        if colors:
            c.rect(x, lay.y, bw, 46, fill=colors[0], stroke=colors[1], width=0.8)
        else:
            c.rect(x, lay.y, bw, 46, stroke=RULE, width=0.8)
        c.text(x + 8, lay.y + 12, title, 7.5, "regular", MUTED)
        c.text(x + 8, lay.y + 29, value, 13 if not colors else 11, "bold", colors[1] if colors else INK)
        c.text(x + 8, lay.y + 40, sub, 7, "regular", MUTED)
    lay.y += 52

    # -- 1 & 2 side by side ----------------------------------------------------------------------
    s1, s2 = (_electron_sections(r) if electron else _photon_sections(r))
    half = (W - 16) / 2
    lay.section_pair("1. Treatment unit and reference conditions", "2. Chamber, electrometer, calibration",
                     L + half + 16)
    h1 = lay.kv(s1, L, half, 84)
    h2 = lay.kv(s2, L + half + 16, half, 92)
    lay.y += max(h1, h2)

    # -- 3. readings ---------------------------------------------------------------------------
    sets = reading_sets(r)
    digits = decimals([v for _, _, vals in sets for v in vals], minimum=2)
    temps, pressures = i.temperatures(), i.pressures_kpa()
    lay.section("3. Dosimeter readings and environmental conditions")
    c.text(L, lay.y + 9, f"Monitor units per reading: {i.monitor_units:g} MU.   Reading unit: {unit}."
           + ("   Readings are corrected only after averaging." if any(len(v) > 1 for _, _, v in sets) else ""),
           8, "regular", MUTED)
    lay.y += 15
    n_rows = max(max(len(v) for _, _, v in sets), len(temps), len(pressures))
    read_w = W * 0.60 if len(sets) <= 3 else W * 0.66
    env_w = W - read_w - 12
    first = 34.0
    roles = [role.replace("k_s", "k_{s}").replace("k_pol", "k_{pol}") for _, role, _ in sets]
    if len(sets) > 3:  # narrow columns
        roles = [role.replace("V1, opposite", "V1, opp.") for role in roles]
    rcols = [_Col("#", first, "center")] + [_Col(head + "\n" + role, (read_w - first) / len(sets), "right")
                                              for (head, _, _), role in zip(sets, roles)]
    rows = []
    for k in range(n_rows):
        rows.append([str(k + 1)] + [f"{vals[k]:.{digits}f}" if k < len(vals) else "" for _, _, vals in sets])
    rows.append(["Mean"] + [f"{statistics.fmean(v):.{digits + 1}f}" for _, _, v in sets])
    rows.append(["SD %"] + [f"{statistics.stdev(v) / abs(statistics.fmean(v)) * 100:.3f}" if len(v) > 1 else "-"
                          for _, _, v in sets])
    y_start = lay.y
    lay.table(rcols, rows, L, header_lines=2, bold_rows=(n_rows,))
    y_after_readings = lay.y
    lay.y = y_start
    tdig, pdig = decimals(temps, 1), decimals([p * 10 for p in pressures], 1)
    ecols = [_Col("#", first, "center"), _Col("Temperature\n\u00b0C", (env_w - first) / 2, "right"),
             _Col("Pressure\nhPa (mbar)", (env_w - first) / 2, "right")]
    erows = []
    for k in range(max(len(temps), len(pressures))):
        erows.append([str(k + 1), f"{temps[k]:.{tdig}f}" if k < len(temps) else "",
                      f"{pressures[k] * 10:.{pdig}f}" if k < len(pressures) else ""])
    erows.append(["Mean", f"{r.temperature_c:.{tdig + 1}f}", f"{r.pressure_kpa * 10:.{pdig + 1}f}"])
    lay.table(ecols, erows, L + read_w + 12, header_lines=2, bold_rows=(len(erows) - 1,))
    if i.humidity_pct is not None:
        c.text(L + read_w + 12, lay.y + 10, f"Relative humidity: {i.humidity_pct:g} %", 8, "regular", MUTED)
        lay.y += 13
    lay.y = max(lay.y, y_after_readings)

    # -- 4. corrections ----------------------------------------------------------------------------
    lay.section("4. Corrections for influence quantities")
    rec = r.recombination
    if i.k_pol_override is not None:
        pol_basis = "entered directly"
    else:
        pol_basis = "(|M_{+}| + |M_{-}|) / (2 |M|), from the mean readings at both polarities"
        if abs(r.k_pol - r.k_pol_user) > 1e-12:
            pol_basis += f"; divided by k_pol at Q0 = {i.kpol_at_calibration:.4f}"
    if i.k_s_override is not None:
        ks_basis = "entered directly"
    elif rec is not None:
        ks_basis = (f"{rec.method}; V_{{1}}/V_{{2}} = {rec.voltage_ratio:.3f}, M_{{1}}/M_{{2}} = {rec.reading_ratio:.5f}"
                    + (f"; cross-check {rec.cross_check:.5f} ({rec.cross_check_method})" if rec.cross_check else ""))
    else:
        ks_basis = "not measured (assumed 1)"
    if electron:
        kvol_basis = ""
    elif i.fff:
        kvol_basis = (f"FFF: 1 + (0.0062 TPR_{{20,10}} - 0.0036)(100/SDD)^{{2}} L^{{2}}, "
                      f"L = {r.cavity_length_cm:g} cm, SDD = {r.sdd_cm:g} cm")
    else:
        kvol_basis = "beam with flattening filter: no correction"
    ccols = [_Col("Factor", 62), _Col("Value", 70, "right"), _Col("Basis", W - 132)]
    crows = [
        ["k_{TP}", f"{r.k_tp:.5f}", f"(273.15 + T) / (273.15 + T_{{0}}) \u00d7 P_{{0}} / P, with T = {r.temperature_c:.2f} \u00b0C "
                                     f"and P = {r.pressure_kpa:.3f} kPa (means of the readings)"],
        ["k_{elec}", f"{r.k_elec:.5f}", "electrometer calibrated with the chamber" if r.k_elec == 1.0
         else "separate electrometer calibration"],
        ["k_{pol}", f"{r.k_pol:.5f}", pol_basis],
        ["k_{s}", f"{r.k_s:.5f}", ks_basis],
        ["k_{vol}", f"{r.k_vol:.5f}", kvol_basis],
        ["M_{Q}", f"{r.m_q:.6g}", f"{unit}/MU = (M_{{raw}} / MU) \u00d7 k_{{TP}} k_{{elec}} k_{{pol}} k_{{s}}"
                                  + ("" if electron else " k_{vol}") + f", with M_{{raw}} / MU = {r.m_per_mu:.6g} {unit}/MU"],
    ]
    if electron:
        del crows[-2]  # no volume-averaging correction in electron beams
    lay.table(ccols, crows, bold_rows=(len(crows) - 1,), bold_cols=2)

    # -- 5. kQ and dose ---------------------------------------------------------------------------
    lay.section("5. Beam quality correction and absorbed dose to water")
    s5 = [("k_{Q,Q0}", f"{r.kq:.4f}   [{r.kq_method}]")]
    if electron:
        if r.kq_rev1 is not None and abs(r.kq_rev1 - r.kq) > 1e-9:
            s5.append(("  Rev.1 value", f"{r.kq_rev1:.4f}"))
        if r.kq_qint_user is not None:
            s5.append(("  k_{Q,Qint} at Q / Q_{0}", f"{r.kq_qint_user:.4f} / {r.kq_qint_calibration:.4f}  "
                                                     f"({r.chamber.qint_source})"))
        if r.kq_fit_published is not None:
            s5.append(("  Eq. (98)/(99) (check)", f"{r.kq_fit_published:.4f}  (Table 47 parameters)"))
    else:
        if r.kq_fit is not None and abs(r.kq_fit - r.kq) > 1e-9:
            s5.append(("  fit for this chamber", f"{r.kq_fit:.4f}  ({r.chamber.source})"))
        if r.kq_table is not None:
            s5.append(("  Table 16 (check)", f"{r.kq_table:.4f}  (linear interpolation)"))
        if r.kq_similar is not None:
            s5.append(("  similar chamber (check)", f"{r.kq_similar[1]:.4f}  ({r.kq_similar[0]}, Rev.1)"))
        if r.kq_legacy_2000 is not None:
            s5.append(("  TRS-398 (2000), superseded", f"{r.kq_legacy_2000:.4f}  (Rev.1 changes D_w by "
                                                       f"{r.legacy_dose_change_pct:+.2f} %)"))
    s5.append(("N_{D,w,Q0}", f"{r.ndw_gy:.6g} Gy/{unit}"))
    s5.append(("D_{w,Q}(z_{ref})", f"M_{{Q}} N_{{D,w,Q0}} k_{{Q,Q0}} = {r.dose_zref_gy_per_mu:.6f} Gy/MU = "
                                   f"{r.dose_zref_cgy_per_mu:.4f} cGy/MU  ({r.dose_zref_cgy_per_mu * i.monitor_units:.2f} cGy "
                                   f"for {i.monitor_units:g} MU)"))
    if r.dose_zmax_cgy_per_mu is not None:
        if electron or i.setup == "SSD":
            ssd, fs = (i.ssd_cm, i.field_size_cm) if electron else (i.distance_cm, 10)
            s5.append(("PDD(z_{ref})", f"{i.pdd_zref:.2f} % ({fs:g} cm x {fs:g} cm, SSD {ssd:g} cm)"))
            s5.append(("D_{w,Q}(z_{max})", f"100 \u00d7 D_{{w,Q}}(z_{{ref}}) / PDD = {r.dose_zmax_cgy_per_mu:.4f} cGy/MU"
                                           + (f" at z_{{max}} = {i.z_max:g} g/cm\u00b2" if i.z_max else "")))
        else:
            s5.append(("TMR(z_{ref})", f"{i.tmr_zref:.4f} (10 cm x 10 cm)"))
            s5.append(("D_{w,Q}(z_{max})", f"D_{{w,Q}}(z_{{ref}}) / TMR = {r.dose_zmax_cgy_per_mu:.4f} cGy/MU"
                                           + (f" at z_{{max}} = {i.z_max:g} g/cm\u00b2" if i.z_max else "")))
    if r.deviation_pct is not None:
        s5.append(("Output check", f"expected {i.expected_cgy_per_mu:g} cGy/MU; deviation {r.deviation_pct:+.2f} % "
                                   f"(tolerance \u00b1{i.tolerance_pct:g} %): {label.lower()}"))
    lay.ensure(14 * len(s5))
    lay.y += lay.kv(s5, L, W, 118)

    # -- 6. findings ------------------------------------------------------------------------------
    if r.findings:
        lay.section("6. Findings", keep=12 + 11 * len(wrap(r.findings[0].message, W - 62, 8)))
        for f in r.findings:
            colors = WARN if f.level == "warning" else INFO
            lines = wrap(f.message, W - 62, 8)
            lay.ensure(6 + 11 * len(lines))
            c.rect(L, lay.y + 1, 50, 12, fill=colors[0])
            c.text(L + 25, lay.y + 10, f.level.upper(), 6.5, "bold", colors[1], "center")
            for k, line in enumerate(lines):
                c.text(L + 58, lay.y + 10 + 11 * k, line, 8, "regular", INK)
            lay.y += 4 + 11 * len(lines)

    # -- 7. uncertainty ------------------------------------------------------------------------------
    unc = uncertainty_budget(r)
    lay.section(f"7. Relative standard uncertainty of D_{{w,Q}} ({unc['title']}, typical values)", keep=60)
    ucols = [_Col("Component", W - 70), _Col("u (%)", 70, "right")]
    urows = []
    for step in unc["steps"]:
        urows.append([step["step"], f"{step['combined']:.1f}"])
    urows.append([f"Combined standard uncertainty of D_{{w,Q}} (k = 1); {unc['combined_total_2000']:.1f} % in the 2000 edition",
                  f"{unc['combined_total']:.1f}"])
    lay.table(ucols, urows, bold_rows=(len(urows) - 1,))

    # -- notes and signatures ---------------------------------------------------------------------
    if i.notes:
        lay.section("Notes")
        lay.paragraph(i.notes)
    lay.ensure(70)
    lay.y += 22
    col_w = (W - 30) / 2
    for n, (role, name) in enumerate((("Measured by", i.user), ("Independently checked by", i.checked_by))):
        x = L + n * (col_w + 30)
        c.text(x, lay.y + 10, role, 8, "bold", INK)
        c.text(x, lay.y + 26, f"Name: {name}" if name else "Name:", 8.5, "regular", INK)
        c.line(x + (30 + text_width(name, 8.5) if name else 28), lay.y + 28, x + col_w, lay.y + 28, 0.5, MUTED)
        c.text(x, lay.y + 44, "Signature:", 8.5, "regular", INK)
        c.line(x + 44, lay.y + 46, x + col_w * 0.62, lay.y + 46, 0.5, MUTED)
        c.text(x + col_w * 0.65, lay.y + 44, "Date:", 8.5, "regular", INK)
        c.line(x + col_w * 0.65 + 24, lay.y + 46, x + col_w, lay.y + 46, 0.5, MUTED)
    lay.y += 52

    canvas = lay.finish()
    title = f"TRS-398 Rev.1 worksheet - {beam} - {when}"
    return canvas.to_bytes(title=title, author=i.user, subject=f"Absorbed dose to water, high-energy {kind} beam",
                           created=created)
