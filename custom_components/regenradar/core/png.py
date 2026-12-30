"""Minimaler PNG-Decoder (8 Bit, RGB/RGBA, ohne Interlacing) – genug für Terrarium-Kacheln."""
from __future__ import annotations

import struct
import zlib


class PngError(Exception):
    """PNG nicht lesbar."""


def decode(data: bytes) -> tuple[int, int, int, bytes]:
    """Liefert (Breite, Höhe, Bytes pro Pixel, Pixeldaten zeilenweise ohne Filterbytes)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise PngError("Keine PNG-Datei.")
    pos = 8
    idat = []
    width = height = bpp = 0
    while pos < len(data):
        length, ctype = struct.unpack_from(">I4s", data, pos)
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            if depth != 8 or interlace != 0 or color not in (2, 6):
                raise PngError(f"PNG-Format nicht unterstützt (Tiefe {depth}, Farbtyp {color}).")
            bpp = 3 if color == 2 else 4
        elif ctype == b"IDAT":
            idat.append(chunk)
        elif ctype == b"IEND":
            break
    raw = zlib.decompress(b"".join(idat))
    stride = width * bpp
    out = bytearray(height * stride)
    prev = bytearray(stride)
    p = 0
    for y in range(height):
        ftype = raw[p]
        line = bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        if ftype == 1:  # Sub
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ftype == 2:  # Up
            line = bytearray((a + b) & 255 for a, b in zip(line, prev))
        elif ftype == 3:  # Average
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
        elif ftype == 4:  # Paeth
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa = abs(b - c)
                pb = abs(a - c)
                pc = abs(a + b - 2 * c)
                if pa <= pb and pa <= pc:
                    pr = a
                elif pb <= pc:
                    pr = b
                else:
                    pr = c
                line[i] = (line[i] + pr) & 255
        elif ftype != 0:
            raise PngError(f"Unbekannter PNG-Filter {ftype}.")
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return width, height, bpp, bytes(out)
