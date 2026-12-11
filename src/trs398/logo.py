"""A logo for the report: PNG or JPEG, read with the standard library only.

JPEG files go into the PDF unchanged. PNG files go in unchanged when they have no transparency;
otherwise they are decoded here so that the transparency survives as a soft mask.

>>> logo = load_logo("hospital.png")             # doctest: +SKIP
>>> pdf = worksheet_pdf(result, logo=logo)       # doctest: +SKIP
"""

from __future__ import annotations

import base64
import json
import os
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_DECODED_PIXELS = 4_000_000  # transparent or interlaced PNGs are decoded in pure Python
FORMATS = "PNG or JPEG"


class LogoError(ValueError):
    """The file is not a logo this program can use; the message says why and what to do."""


@dataclass(frozen=True)
class Logo:
    """An image ready for the PDF writer, plus the original file for HTML."""

    width: int  # pixels
    height: int
    color_space: str  # PDF colour space: /DeviceRGB, /DeviceGray, /DeviceCMYK or [/Indexed ...]
    bits: int
    data: bytes  # the image stream as it goes into the PDF
    filter: str  # /DCTDecode or /FlateDecode
    decode_parms: str = ""  # PDF /DecodeParms dictionary, for PNG data passed through
    decode: str = ""  # PDF /Decode array (inverted Adobe CMYK JPEG)
    alpha: bytes | None = field(default=None, repr=False)  # zlib-compressed 8-bit soft mask
    original: bytes = field(default=b"", repr=False)
    mime: str = "image/png"
    name: str = ""

    @property
    def aspect(self) -> float:
        return self.width / self.height

    def data_uri(self) -> str:
        """The original file as a data: URI, for the HTML report."""
        return f"data:{self.mime};base64," + base64.b64encode(self.original).decode("ascii")

    def describe(self) -> str:
        """For the user: 'hospital.png, 600 x 240 pixels'."""
        size = f"{self.width} × {self.height} pixels"
        return f"{self.name}, {size}" if self.name else size


def load_logo(source: str | Path | bytes | Logo, name: str = "") -> Logo:
    """Read a PNG or JPEG file (path or bytes). Raises :class:`LogoError` with a plain message."""
    if isinstance(source, Logo):
        return source
    if isinstance(source, (bytes, bytearray, memoryview)):
        raw = bytes(source)
    else:
        path = Path(source)
        name = name or path.name
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise LogoError(f"Cannot open the logo {path}: {exc.strerror or exc}") from exc
        if size > MAX_FILE_BYTES:
            raise LogoError(_too_big_file(size))
        raw = path.read_bytes()
    if len(raw) > MAX_FILE_BYTES:
        raise LogoError(_too_big_file(len(raw)))
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return _png(raw, name)
    if raw.startswith(b"\xff\xd8"):
        return _jpeg(raw, name)
    kind = _guess(raw)
    raise LogoError(f"The logo must be a {FORMATS} file{f'; this is {kind}' if kind else ''}. "
                    "Save it as PNG from any image editor and choose it again.")


def _too_big_file(size: int) -> str:
    return (f"The logo file is {size / 1048576:.1f} MB; the limit is {MAX_FILE_BYTES // 1048576} MB. "
            "A logo of about 600 pixels wide is plenty for print.")


def _guess(raw: bytes) -> str:
    signatures = {b"GIF8": "a GIF image", b"BM": "a BMP image", b"%PDF": "a PDF document", b"<svg": "an SVG drawing",
                  b"<?xml": "an XML file (SVG?)", b"II*\x00": "a TIFF image", b"MM\x00*": "a TIFF image"}
    for sig, kind in signatures.items():
        if raw.startswith(sig):
            return kind
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "a WebP image"
    if raw[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypavif"):
        return "an HEIC/AVIF image"
    return ""


# -- JPEG ------------------------------------------------------------------------------------
_SOF_OK = {0xC0: "baseline", 0xC1: "extended", 0xC2: "progressive"}
_SOF_OTHER = {0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def _jpeg(raw: bytes, name: str) -> Logo:
    pos, adobe = 2, False
    while pos + 4 <= len(raw):
        if raw[pos] != 0xFF:
            break
        marker = raw[pos + 1]
        if marker == 0xFF:  # fill byte
            pos += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        (length,) = struct.unpack(">H", raw[pos + 2:pos + 4])
        segment = raw[pos + 4:pos + 2 + length]
        if marker == 0xEE and segment.startswith(b"Adobe"):
            adobe = True
        if marker in _SOF_OK:
            if not len(segment) == length - 2 >= 6 or b"\xff\xda" not in raw[pos + 2 + length:]:
                break  # cut off before the image data
            bits, height, width, comps = struct.unpack(">BHHB", segment[:6])
            if len(segment) < 6 + 3 * comps:
                break
            if height == 0 or width == 0:
                raise LogoError("This JPEG gives no image size; save it again as PNG or as a standard JPEG.")
            if bits != 8:
                raise LogoError(f"This JPEG uses {bits}-bit samples; save it again as PNG or as a standard 8-bit JPEG.")
            spaces = {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}
            if comps not in spaces:
                raise LogoError(f"This JPEG has {comps} colour channels; save it again as PNG.")
            return Logo(width, height, spaces[comps], 8, raw, "/DCTDecode",
                        decode="[1 0 1 0 1 0 1 0]" if comps == 4 and adobe else "",
                        original=raw, mime="image/jpeg", name=name)
        if marker in _SOF_OTHER:
            raise LogoError("This JPEG uses lossless or arithmetic coding, which PDF readers do not all show. "
                            "Save it again as PNG or as a standard JPEG.")
        if marker == 0xDA:  # start of scan before any frame header
            break
        pos += 2 + length
    raise LogoError("This JPEG file is damaged or incomplete; save it again as PNG.")


# -- PNG -------------------------------------------------------------------------------------
_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def _png(raw: bytes, name: str, force_decode: bool = False) -> Logo:
    pos, chunks, idat = 8, {}, []
    while pos + 8 <= len(raw):
        length, kind = struct.unpack(">I4s", raw[pos:pos + 8])
        body = raw[pos + 8:pos + 8 + length]
        if len(body) != length or len(raw) < pos + 12 + length:
            raise LogoError("This PNG file is incomplete; save it again and choose it again.")
        (crc,) = struct.unpack(">I", raw[pos + 8 + length:pos + 12 + length])
        if zlib.crc32(kind + body) != crc:
            raise LogoError("This PNG file is damaged (checksum error); save it again and choose it again.")
        if kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            break
        else:
            chunks.setdefault(kind, body)
        pos += 12 + length
    if b"IHDR" not in chunks or not idat:
        raise LogoError("This PNG file is damaged or incomplete; save it again and choose it again.")
    width, height, bits, ctype, _, _, interlace = struct.unpack(">IIBBBBB", chunks[b"IHDR"][:13])
    if ctype not in _CHANNELS or width == 0 or height == 0:
        raise LogoError("This PNG file is damaged (bad header); save it again and choose it again.")
    plte, trns = chunks.get(b"PLTE"), chunks.get(b"tRNS")
    if ctype == 3 and not plte:
        raise LogoError("This PNG has no colour palette; save it again and choose it again.")
    data = b"".join(idat)
    common = dict(original=raw, mime="image/png", name=name)

    # Without transparency, interlacing or 16-bit samples the compressed data can go into the PDF as it is.
    if trns is None and ctype in (0, 2, 3) and bits <= 8 and not interlace and not force_decode:
        colors = _CHANNELS[ctype]
        space = {0: "/DeviceGray", 2: "/DeviceRGB"}.get(ctype) or _indexed(plte)
        parms = f"<< /Predictor 15 /Colors {colors} /BitsPerComponent {bits} /Columns {width} >>"
        return Logo(width, height, space, bits, data, "/FlateDecode", decode_parms=parms, **common)

    if width * height > MAX_DECODED_PIXELS:
        raise LogoError(f"This PNG is {width} × {height} pixels with transparency; please use one under "
                        f"{MAX_DECODED_PIXELS // 1_000_000} million pixels (about 600 pixels wide is plenty for print), "
                        "or save it as JPEG.")
    try:
        pixels = zlib.decompress(data)
    except zlib.error as exc:
        raise LogoError("This PNG file is damaged (image data); save it again and choose it again.") from exc
    samples = _decode(pixels, width, height, bits, _CHANNELS[ctype], interlace)
    color, alpha = _split(samples, width * height, ctype, bits, plte, trns)
    gray = ctype in (0, 4)
    return Logo(width, height, "/DeviceGray" if gray else "/DeviceRGB", 8, zlib.compress(color, 6), "/FlateDecode",
                alpha=None if alpha is None else zlib.compress(alpha, 6), **common)


def _indexed(plte: bytes) -> str:
    return f"[/Indexed /DeviceRGB {len(plte) // 3 - 1} <{plte.hex()}>]"


def _decode(pixels: bytes, width: int, height: int, bits: int, channels: int, interlace: int) -> bytearray:
    """Unfilter (and de-interlace) to samples in raster order: one byte each, two (big-endian) at 16 bits.

    Samples below 8 bits keep their value (palette indices, grey levels).
    """
    unit = channels * (2 if bits == 16 else 1)  # bytes per pixel in the output
    out = bytearray(width * height * unit)
    passes = _ADAM7 if interlace else ((0, 0, 1, 1),)
    pos = 0
    for x0, y0, dx, dy in passes:
        cols = (width - x0 + dx - 1) // dx if width > x0 else 0
        rows = (height - y0 + dy - 1) // dy if height > y0 else 0
        if not cols or not rows:
            continue
        stride = (cols * channels * bits + 7) // 8
        bpp = max(1, channels * bits // 8)
        prev = bytearray(stride)
        for r in range(rows):
            if pos + 1 + stride > len(pixels):
                raise LogoError("This PNG file is incomplete (image data); save it again and choose it again.")
            ftype, line = pixels[pos], bytearray(pixels[pos + 1:pos + 1 + stride])
            pos += 1 + stride
            _unfilter(ftype, line, prev, bpp)
            prev = line
            row = _samples(line, cols * channels, bits)
            y = y0 + r * dy
            if dx == 1:
                start = y * width * unit
                out[start:start + width * unit] = row
            else:
                for c in range(unit):
                    start = (y * width + x0) * unit + c
                    out[start:start + (cols - 1) * dx * unit + 1:dx * unit] = row[c::unit]
    return out


def _unfilter(ftype: int, line: bytearray, prev: bytearray, bpp: int) -> None:
    n = len(line)
    if ftype == 0:
        return
    if ftype == 1:  # Sub
        for i in range(bpp, n):
            line[i] = (line[i] + line[i - bpp]) & 0xFF
    elif ftype == 2:  # Up
        line[:] = bytes((a + b) & 0xFF for a, b in zip(line, prev))
    elif ftype == 3:  # Average
        for i in range(bpp):
            line[i] = (line[i] + (prev[i] >> 1)) & 0xFF
        for i in range(bpp, n):
            line[i] = (line[i] + ((line[i - bpp] + prev[i]) >> 1)) & 0xFF
    elif ftype == 4:  # Paeth
        for i in range(bpp):
            line[i] = (line[i] + prev[i]) & 0xFF
        for i in range(bpp, n):
            a, b, c = line[i - bpp], prev[i], prev[i - bpp]
            pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
            line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 0xFF
    else:
        raise LogoError("This PNG file is damaged (unknown filter); save it again and choose it again.")


def _samples(line: bytearray, count: int, bits: int) -> bytes:
    if bits in (8, 16):
        return bytes(line[:count * bits // 8])
    per = 8 // bits
    mask = (1 << bits) - 1
    shifts = [8 - bits * (k + 1) for k in range(per)]
    return bytes((byte >> s) & mask for byte in line for s in shifts)[:count]


def _split(samples: bytearray, n: int, ctype: int, bits: int, plte: bytes | None,
           trns: bytes | None) -> tuple[bytes, bytes | None]:
    """8-bit colour (grey or RGB) and alpha; alpha is None when every pixel is opaque."""
    if bits == 16:  # match a transparent colour on the full value, then keep the high bytes
        key_alpha = None
        size = {0: 2, 2: 6}.get(ctype)
        if trns and size and len(trns) >= size:
            parts = [samples[k::size] for k in range(size)]
            key = tuple(trns[:size])
            key_alpha = _opaque_is_none(bytes(0 if px == key else 255 for px in zip(*parts)))
        color, alpha = _split(samples[0::2], n, ctype, 8, plte, None)
        return color, key_alpha if size else alpha
    if ctype == 3:
        assert plte is not None
        table = plte + bytes(768 - len(plte)) if len(plte) < 768 else plte[:768]
        rgb = bytearray(3 * n)
        for k in range(3):
            rgb[k::3] = bytes(table[3 * i + k] for i in samples)
        alpha = None
        if trns:
            atable = trns + b"\xff" * (256 - len(trns))
            alpha = bytes(atable[i] for i in samples)
        return bytes(rgb), _opaque_is_none(alpha)
    scale = 255 // ((1 << bits) - 1) if bits < 8 else 1
    if ctype == 0:  # grey with an optional transparent level
        grey = bytes(samples) if scale == 1 else bytes(v * scale for v in samples)
        if trns and len(trns) >= 2:
            key = struct.unpack(">H", trns[:2])[0] * scale
            return grey, _opaque_is_none(bytes(0 if v == key else 255 for v in grey))
        return grey, None
    if ctype == 2:  # RGB with an optional transparent colour
        rgb = bytes(samples)
        if trns and len(trns) >= 6:
            key = struct.unpack(">HHH", trns[:6])
            px = zip(rgb[0::3], rgb[1::3], rgb[2::3])
            return rgb, _opaque_is_none(bytes(0 if p == key else 255 for p in px))
        return rgb, None
    if ctype == 4:  # grey + alpha
        return bytes(samples[0::2]), _opaque_is_none(bytes(samples[1::2]))
    rgb = bytearray(3 * n)  # RGBA
    for k in range(3):
        rgb[k::3] = samples[k::4]
    return bytes(rgb), _opaque_is_none(bytes(samples[3::4]))


def _opaque_is_none(alpha: bytes | None) -> bytes | None:
    if alpha is None or alpha.count(255) == len(alpha):
        return None
    return alpha


# -- the desktop app's remembered logo ----------------------------------------------------------
def settings_dir() -> Path:
    """Folder where the desktop app keeps its logo: ``$TRS398_HOME``, or ``.trs398`` in the home folder."""
    return Path(os.environ.get("TRS398_HOME") or Path.home() / ".trs398")


def saved_logo() -> Logo | None:
    """The logo chosen last time in the desktop app, or None."""
    try:
        info = json.loads((settings_dir() / "logo.json").read_text(encoding="utf-8"))
        raw = (settings_dir() / info["file"]).read_bytes()
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return load_logo(raw, str(info.get("name", "")))


def save_logo(logo: Logo) -> Path:
    """Keep a copy of ``logo`` so that it is still there when the original file moves."""
    folder = settings_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ("logo.jpg" if logo.mime == "image/jpeg" else "logo.png")
    target.write_bytes(logo.original)
    (folder / "logo.json").write_text(json.dumps({"file": target.name, "name": logo.name}), encoding="utf-8")
    for other in ("logo.jpg", "logo.png"):
        if other != target.name:
            (folder / other).unlink(missing_ok=True)
    return target


def forget_logo() -> None:
    for name in ("logo.json", "logo.png", "logo.jpg"):
        (settings_dir() / name).unlink(missing_ok=True)
