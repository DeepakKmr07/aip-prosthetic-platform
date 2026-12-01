"""Generate crisp multi-color 64x64 Windows .ico for AiP Clinical Studio using Python stdlib only."""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def build_rgba_png(size: int = 64) -> bytes:
    rows = bytearray()
    cx = (size - 1) / 2.0
    cy = (size - 1) / 2.0
    radius = size * 0.45

    for y in range(size):
        rows.append(0)  # PNG filter type 0
        for x in range(size):
            # Rounded squircle clinical badge (#0f766e -> #115e59 gradient)
            dx = abs(x - cx)
            dy = abs(y - cy)
            corner = ((max(dx - size * 0.25, 0.0) ** 2 + max(dy - size * 0.25, 0.0) ** 2) ** 0.5)
            inside = dx <= radius and dy <= radius and corner <= size * 0.20

            if not inside:
                rows.extend((0, 0, 0, 0))
                continue

            # Subtle diagonal teal shading + crisp amber highlight dot + white geometric socket arch
            t = (x + y) / (2.0 * size)
            r = int(15 + 4 * (1 - t))
            g = int(118 - 18 * t)
            b = int(110 - 12 * t)
            a = 255

            # Normalized glyph coordinates [-1, 1]
            nx = (x - cx) / (size * 0.34)
            ny = (y - cy) / (size * 0.34)

            # Stylized prosthetic socket & CAD ring emblem
            in_left_leg = abs(nx + 0.36 + 0.14 * ny) < 0.13 and -0.68 <= ny <= 0.68
            in_right_leg = abs(nx - 0.36 - 0.14 * ny) < 0.13 and -0.68 <= ny <= 0.68
            in_cross = abs(ny - 0.14) < 0.11 and -0.35 <= nx <= 0.35
            dist_apex = math.hypot(nx, ny + 0.58)
            in_apex = dist_apex < 0.17

            if in_left_leg or in_right_leg or in_cross or in_apex:
                r, g, b = 250, 248, 245  # warm ivory #faf8f5

            # Amber AI precision node accent (#d97706 / #f59e0b)
            if math.hypot(nx, ny - 0.64) < 0.16:
                r, g, b = 245, 158, 11

            rows.extend((r, g, b, a))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=9)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def write_ico(out_path: Path, size: int = 64) -> None:
    png_bytes = build_rgba_png(size)
    # ICO header: reserved=0, type=1 (icon), count=1
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack(
        "<BBBBHHII",
        size if size < 256 else 0,
        size if size < 256 else 0,
        0,
        0,
        1,
        32,
        len(png_bytes),
        6 + 16,
    )
    out_path.write_bytes(header + entry + png_bytes)


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "aip_studio.ico"
    write_ico(target, 64)
    print(f"Generated {target} ({target.stat().st_size} bytes)")
