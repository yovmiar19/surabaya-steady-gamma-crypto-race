"""Draw the agent avatar (256x256 PNG) with stdlib only.

Deep-teal field, three ascending gold bars, a white trend diagonal and
a teal ring — 'steady gamma' in one mark. Run: python3 make_avatar.py
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path


def chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def avatar_png(size: int = 256) -> bytes:
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            r, g, b = 8, 47, 58
            for i, top in enumerate((168, 128, 84)):
                if 44 + i * 62 <= x < 84 + i * 62 and top <= y < 212:
                    r, g, b = 240, 183, 49
            if abs((y - 196) + 0.62 * (x - 36)) < 7 and 36 <= x <= 220:
                r, g, b = 245, 248, 250
            dist2 = (x - 128) ** 2 + (y - 128) ** 2
            if 118 ** 2 < dist2 < 126 ** 2:
                r, g, b = 20, 184, 166
            row += bytes((r, g, b))
        rows.append(bytes(row))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
            + chunk(b"IEND", b""))


if __name__ == "__main__":
    out = Path(__file__).with_name("avatar.png")
    out.write_bytes(avatar_png())
    print(f"wrote {out} ({out.stat().st_size} bytes)")
