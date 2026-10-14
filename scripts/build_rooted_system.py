#!/usr/bin/env python3
"""Build a SuperSU-rooted system image for the Control4 T3 (RK3188, Android 4.4.2).

Usage:
  build_rooted_system.py --update-img update.img --supersu SR5-SuperSU-v2.82-SR5-*.zip \
        --out system_ROOTED_small.img [--e2fs-bin DIR] [--blocks 143000]

Needs e2fsprogs (debugfs, e2fsck, resize2fs) on PATH or via --e2fs-bin
(Linux: apt install e2fsprogs; Windows: Cygwin e2fsprogs, see README).
Never modifies update.img. Only boot/kernel/recovery are signature checked by
the loader; system is not, so only system is edited.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from unpack_update_img import unpack  # noqa: E402

CTX = b"u:object_r:system_file:s0\0"
# (zip member, directory, name, mode)
FILES = [
    ("armv7/su", "/bin/.ext", ".su", "0100755"),
    ("armv7/su", "/xbin", "su", "0100755"),
    ("armv7/su", "/xbin", "daemonsu", "0100755"),
    ("armv7/supolicy", "/xbin", "supolicy", "0100755"),
    ("armv7/libsupol.so", "/lib", "libsupol.so", "0100644"),
    ("common/Superuser.apk", "/app", "Superuser.apk", "0100644"),
    ("common/install-recovery.sh", "/etc", "install-recovery.sh", "0100755"),
]


def run(cmd, cwd, ok=(0,)):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode not in ok:
        sys.exit("FAILED: %s\n%s%s" % (" ".join(cmd), r.stdout, r.stderr))
    return r.stdout + r.stderr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--update-img", required=True)
    ap.add_argument("--supersu", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--e2fs-bin")
    ap.add_argument("--blocks", type=int, default=143000,
                    help="final fs size in 4K blocks; RKDevTool refused anything over "
                         "1159883 sectors (144985 blocks) on the T3")
    a = ap.parse_args()
    if a.e2fs_bin:
        os.environ["PATH"] = a.e2fs_bin + os.pathsep + os.environ["PATH"]
    for t in ("debugfs", "e2fsck", "resize2fs"):
        if not shutil.which(t):
            sys.exit("%s not found; install e2fsprogs or pass --e2fs-bin" % t)
    if a.blocks > 144985:
        sys.exit("--blocks too large for the T3 system partition as seen by RKDevTool")

    out_abs = os.path.abspath(a.out)
    w = tempfile.mkdtemp(prefix="c4t3_")
    try:
        print("1/6 unpacking update.img")
        unpack(a.update_img, os.path.join(w, "u"))
        shutil.copy(os.path.join(w, "u", "Image_system.img"), os.path.join(w, "system.img"))

        print("2/6 extracting SuperSU files")
        z = zipfile.ZipFile(a.supersu)
        for member in {m for m, *_ in FILES}:
            open(os.path.join(w, member.replace("/", "_")), "wb").write(z.read(member))
        open(os.path.join(w, "ctx"), "wb").write(CTX)
        open(os.path.join(w, "one"), "wb").write(b"1\n")

        print("3/6 writing files into the image with debugfs")
        cmds = ["mkdir /bin/.ext", "sif /bin/.ext mode 040777", "sif /bin/.ext uid 0",
                "sif /bin/.ext gid 0", "ea_set -f ctx /bin/.ext security.selinux"]

        def add(local, d, name, mode):
            p = d.rstrip("/") + "/" + name
            cmds.extend(["cd " + d, "write %s %s" % (local, name), "sif %s mode %s" % (p, mode),
                         "sif %s uid 0" % p, "sif %s gid 0" % p,
                         "ea_set -f ctx %s security.selinux" % p])
        for member, d, name, mode in FILES:
            add(member.replace("/", "_"), d, name, mode)
        cmds += ["cd /bin", "symlink install-recovery.sh /system/etc/install-recovery.sh",
                 "sif /bin/install-recovery.sh uid 0", "sif /bin/install-recovery.sh gid 0",
                 "ea_set -f ctx /bin/install-recovery.sh security.selinux"]
        add("one", "/etc", ".installed_su_daemon", "0100644")
        open(os.path.join(w, "cmds.txt"), "w").write("\n".join(cmds) + "\n")
        out = run(["debugfs", "-w", "-f", "cmds.txt", "system.img"], w)
        if "already exists" in out or "not found" in out.lower():
            sys.exit("debugfs reported errors:\n" + out)

        print("4/6 enabling adb by default (build.prop, patched in place, same length)")
        bm = run(["debugfs", "-R", "bmap /build.prop 0", "system.img"], w)
        nums = [l.strip() for l in bm.splitlines() if l.strip().isdigit()]
        if len(nums) != 1:
            sys.exit("could not locate /build.prop block:\n" + bm)
        blk = int(nums[0])
        old = b"persist.sys.usb.config=mass_storage\n"
        new = b"persist.sys.usb.config=mtp,adb\n####\n"
        assert len(old) == len(new)
        with open(os.path.join(w, "system.img"), "r+b") as f:
            f.seek(blk * 4096)
            data = f.read(4096)
            if data.count(old) != 1:
                sys.exit("build.prop does not contain the expected usb.config line")
            f.seek(blk * 4096)
            f.write(data.replace(old, new))

        print("5/6 shrinking the filesystem to %d blocks" % a.blocks)
        run(["e2fsck", "-fy", "system.img"], w, ok=(0, 1))
        run(["resize2fs", "system.img", str(a.blocks)], w)
        with open(os.path.join(w, "system.img"), "r+b") as f:
            f.truncate(a.blocks * 4096)
        run(["e2fsck", "-fy", "system.img"], w, ok=(0, 1))  # fixes resize-inode size

        print("6/6 final check")
        run(["e2fsck", "-fn", "system.img"], w)
        shutil.move(os.path.join(w, "system.img"), out_abs)
        print("OK ->", out_abs, os.path.getsize(out_abs), "bytes")
    finally:
        shutil.rmtree(w, ignore_errors=True)


if __name__ == "__main__":
    main()
