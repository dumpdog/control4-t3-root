#!/usr/bin/env python3
"""Write an RKDevTool v2.79 "Download Image" list (.cfg) without opening the GUI.

Format (recovered by reversing RKDevTool.exe's ExportGridItem / LoadGridItem):
  header, 29 bytes:  "CFG\\0", u16 29, SYSTEMTIME(16), u8 row count, u32 29, u16 610
  record, 610 bytes: u16 610, WCHAR name[40], WCHAR path[260], u32 address (sectors), u32 flag
Strings are UTF-16LE, NUL terminated, zero padded.
"""
import struct
import sys
import time

HDR, REC = 29, 610


def write_cfg(path, rows):
    """rows: list of (name, image_path, sector_address, checked)."""
    t = time.localtime()
    systime = struct.pack("<8H", t.tm_year, t.tm_mon, (t.tm_wday + 1) % 7, t.tm_mday,
                          t.tm_hour, t.tm_min, t.tm_sec, 0)
    out = b"CFG\0" + struct.pack("<H", HDR) + systime + struct.pack("<BIH", len(rows), HDR, REC)
    assert len(out) == HDR
    for name, img, addr, checked in rows:
        if len(name) >= 40 or len(img) >= 260:
            sys.exit("name/path too long for RKDevTool cfg: %r" % img)
        out += (struct.pack("<H", REC) + name.encode("utf-16le").ljust(80, b"\0")
                + img.encode("utf-16le").ljust(520, b"\0") + struct.pack("<II", addr, int(checked)))
    open(path, "wb").write(out)


def read_cfg(path):
    d = open(path, "rb").read()
    assert d[:4] == b"CFG\0", "not an RKDevTool cfg"
    n, hdr, rec = d[22], struct.unpack("<I", d[23:27])[0], struct.unpack("<H", d[27:29])[0]
    rows = []
    for i in range(n):
        r = d[hdr + i * rec: hdr + (i + 1) * rec]

        def ws(b):
            s = b""
            for j in range(0, len(b) - 1, 2):
                if b[j:j + 2] == b"\0\0":
                    break
                s += b[j:j + 2]
            return s.decode("utf-16le", "replace")
        a, f = struct.unpack("<II", r[602:610])
        rows.append((ws(r[2:82]), ws(r[82:602]), a, f))
    return rows


if __name__ == "__main__":
    for row in read_cfg(sys.argv[1]):
        print(row)
