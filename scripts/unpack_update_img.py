#!/usr/bin/env python3
"""Unpack a Rockchip RKFW/RKAF update.img into its partition images.

Usage: unpack_update_img.py update.img OUTDIR
Writes loader.bin, parameter, package-file and one file per partition
(Image_system.img, Image_boot.img, ...). Pure standard library.
"""
import os
import struct
import sys


def unpack(src, out):
    os.makedirs(out, exist_ok=True)
    f = open(src, "rb")
    h = f.read(0x66)
    if h[:4] != b"RKFW":
        sys.exit("not an RKFW update.img")
    loader_off, loader_len, img_off, _img_len = struct.unpack("<IIII", h[0x19:0x29])
    f.seek(loader_off)
    open(os.path.join(out, "loader.bin"), "wb").write(f.read(loader_len))
    f.seek(img_off)
    a = f.read(0x800)
    if a[:4] != b"RKAF":
        sys.exit("RKAF header not found")
    n = struct.unpack("<I", a[136:140])[0]
    for i in range(n):
        p = a[140 + i * 112:140 + (i + 1) * 112]
        name = p[:32].split(b"\0")[0].decode()
        fn = p[32:92].split(b"\0")[0].decode()
        _nand_size, pos, _nand_addr, _padded, size = struct.unpack("<IIIII", p[92:112])
        print("%-12s %-30s offset=%#x size=%d" % (name, fn, pos, size))
        if fn.upper() in ("RESERVED", "SELF") or (pos == 0 and size == 0):
            continue
        f.seek(img_off + pos)
        with open(os.path.join(out, fn.replace("/", "_")), "wb") as o:
            left = size
            while left > 0:
                c = f.read(min(left, 1 << 24))
                if not c:
                    sys.exit("truncated image")
                o.write(c)
                left -= len(c)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    unpack(sys.argv[1], sys.argv[2])
