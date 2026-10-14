#!/usr/bin/env python3
"""One-click root for the Control4 T3 (Windows).

  1. builds the rooted system image (unless --system-img is given),
  2. stages a private copy of RKDevTool with a generated download list (rkcfg.py),
  3. clicks Run in RKDevTool for you and watches it until the flash finishes,
  4. waits for the tablet to boot, then presses "Grant" on the SuperSU prompt.

RKDevTool has no command line, so step 3 drives its real window (Win32 messages to the
Run button, control ID 1006). Nothing in your RKDevTool folder is modified: a copy is used.

  python oneclick_root.py --update-img update.img --supersu SR5-SuperSU-*.zip \
      --rkdevtool RKDevTool_Release_v2.79 --e2fs-bin <dir with debugfs/e2fsck/resize2fs>

The tablet can be running with adb on, or already in loader mode. RKDevTool reboots an
adb-connected tablet to loader mode itself.
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from rkcfg import write_cfg  # noqa: E402

SYSTEM_SECTOR = 0x744000      # "system" in the stock parameter file
ID_STATUS, ID_RUN, ID_LOG = 1004, 1006, 1003
BM_CLICK, LB_GETCOUNT, LB_GETTEXT, LB_GETTEXTLEN = 0x00F5, 0x018B, 0x0189, 0x018A

if os.name != "nt":
    sys.exit("oneclick_root.py drives the Windows RKDevTool; on Linux use rkdeveloptool instead.")

u = ctypes.windll.user32
EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
u.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, ctypes.c_void_p]
u.SendMessageW.restype = ctypes.c_ssize_t
u.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
u.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]


def text(h):
    b = ctypes.create_unicode_buffer(1024)
    u.GetWindowTextW(h, b, 1024)
    return b.value


def klass(h):
    b = ctypes.create_unicode_buffer(128)
    u.GetClassNameW(h, b, 128)
    return b.value


def children(h):
    out = []
    u.EnumChildWindows(h, EnumProc(lambda c, _: out.append(c) or True), 0)
    return out


def process_windows(pid):
    out = []

    def cb(h, _):
        p = wt.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u.IsWindowVisible(h):
            out.append(h)
        return True
    u.EnumWindows(EnumProc(cb), 0)
    return out


class RKDevTool:
    def __init__(self, exe):
        self.proc = subprocess.Popen([exe], cwd=os.path.dirname(exe))
        self.main = self._wait_main()

    def _wait_main(self):
        for _ in range(100):
            for h in process_windows(self.proc.pid):
                if text(h).startswith("RKDevTool"):
                    return h
            time.sleep(0.2)
        sys.exit("RKDevTool window did not appear")

    def ctl(self, ident):
        for c in children(self.main):
            if u.GetDlgCtrlID(c) == ident:
                return c
        sys.exit("RKDevTool control %d not found (different RKDevTool version?)" % ident)

    def status(self):
        return text(self.ctl(ID_STATUS)).strip()

    def click_run(self):
        u.PostMessageW(self.ctl(ID_RUN), BM_CLICK, 0, 0)

    def log_lines(self):
        lb = self.ctl(ID_LOG)
        n = u.SendMessageW(lb, LB_GETCOUNT, 0, None)
        lines = []
        for i in range(max(n, 0)):
            ln = u.SendMessageW(lb, LB_GETTEXTLEN, i, None)
            buf = ctypes.create_unicode_buffer(max(ln, 0) + 2)
            u.SendMessageW(lb, LB_GETTEXT, i, ctypes.cast(buf, ctypes.c_void_p))
            lines.append(buf.value)
        return lines

    def popup(self):
        """Text of any modal message box RKDevTool opened (an error), else None."""
        for h in process_windows(self.proc.pid):
            if h != self.main and klass(h) == "#32770":
                return " ".join(t for t in (text(c) for c in children(h)) if t) or text(h)
        return None

    def close(self):
        try:
            self.proc.terminate()
        except OSError:
            pass


def adb(adb_exe, *args, timeout=60):
    r = subprocess.run([adb_exe, *args], capture_output=True, text=True, timeout=timeout)
    return (r.stdout + r.stderr).strip()


def build_image(a, out):
    cmd = [sys.executable, os.path.join(HERE, "build_rooted_system.py"), "--update-img", a.update_img,
           "--supersu", a.supersu, "--out", out]
    if a.e2fs_bin:
        cmd += ["--e2fs-bin", a.e2fs_bin]
    print("== building rooted system image (about a minute)")
    if subprocess.run(cmd).returncode:
        sys.exit("image build failed")


def flash(a, image, work, adb_exe):
    tool_src = os.path.abspath(a.rkdevtool)
    if not os.path.isfile(os.path.join(tool_src, "RKDevTool.exe")):
        sys.exit("RKDevTool.exe not found in " + tool_src)
    tool = os.path.join(work, "RKDevTool")
    shutil.copytree(tool_src, tool, ignore=shutil.ignore_patterns("Log", "*.dmp"))
    # Row 0 is RKDevTool's loader row: if it is ticked, the tool tries to load that file as a loader
    # ("Creating image object failed"). Rows 1+ are the partitions to write. Row 0 stays unticked
    # because the tablet is already in loader mode.
    write_cfg(os.path.join(tool, "config.cfg"),
              [("Loader", "", 0, False), ("system", os.path.abspath(image), SYSTEM_SECTOR, True)])

    print("== starting RKDevTool")
    rk = RKDevTool(os.path.join(tool, "RKDevTool.exe"))
    try:
        t0 = time.time()
        while not rk.status().startswith("Found One"):
            if time.time() - t0 > a.device_wait:
                sys.exit("no tablet found in %ds (status: %r). Enable adb or enter loader mode; "
                         "is the Rockchip driver installed?" % (a.device_wait, rk.status()))
            if int(time.time() - t0) % 10 == 0:
                print("   waiting for tablet... (%s)" % rk.status())
            time.sleep(1)
        print("== tablet:", rk.status())
        if "ADB" in rk.status() and not a.dry_run:
            # RKDevTool refuses to flash an adb-mode tablet ("Match device type failed")
            print("== rebooting the tablet to loader mode")
            adb(adb_exe, "reboot", "loader")
            t1 = time.time()
            while "LOADER" not in rk.status().upper():
                if time.time() - t1 > 90:
                    sys.exit("tablet did not enter loader mode (status: %r)" % rk.status())
                time.sleep(1)
            time.sleep(2)
            print("== tablet:", rk.status())
        if a.dry_run:
            print("dry run: stopping before clicking Run")
            return False
        print("== clicking Run: flashing system at 0x%08X" % SYSTEM_SECTOR)
        rk.click_run()
        seen, t0 = 0, time.time()
        while True:
            if time.time() - t0 > a.flash_timeout:
                sys.exit("flash timed out")
            pop = rk.popup()
            if pop:
                sys.exit("RKDevTool reported an error: " + pop)
            lines = rk.log_lines()
            for ln in lines[seen:]:
                print("   rk>", ln)
            seen = len(lines)
            joined = "\n".join(lines).lower()
            if "download image ok" in joined or "download image success" in joined:
                print("== flash finished")
                time.sleep(3)
                return True
            if "failed" in joined or "error" in joined:
                sys.exit("RKDevTool log shows a failure; see lines above. Nothing else was changed.")
            time.sleep(1)
    finally:
        rk.close()


GRANT = ("rm -f /data/local/tmp/su_ok.txt /data/local/tmp/su_rc.txt; input keyevent 224; "
         "(su -c 'id > /data/local/tmp/su_ok.txt'; echo rc=$? > /data/local/tmp/su_rc.txt) & "
         "sleep 1.5; if [ ! -e /data/local/tmp/su_ok.txt ]; then "
         "input keyevent 22; input keyevent 22; input keyevent 20; sleep 0.5; input keyevent 66; fi; "
         "sleep 3; cat /data/local/tmp/su_rc.txt; su -c id")


def wait_boot(adb_exe, timeout):
    print("== waiting for the tablet to boot (first boot says 'Control4 is upgrading')")
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if adb(adb_exe, "shell", "getprop", "sys.boot_completed", timeout=15).strip() == "1":
                time.sleep(20)  # let install-recovery.sh start daemonsu
                return
        except subprocess.TimeoutExpired:
            pass
        time.sleep(5)
    sys.exit("tablet did not finish booting in %ds" % timeout)


def grant(adb_exe):
    print("== pressing Grant on the SuperSU prompt")
    for attempt in range(1, 5):
        out = adb(adb_exe, "shell", GRANT, timeout=40)
        if "rc=0" in out and "uid=0" in out:  # rc from the grant, uid from a fresh su call
            print("== root granted:", out.splitlines()[-1])
            return
        print("   attempt %d: %s" % (attempt, out.replace("\n", " | ")))
        time.sleep(10)
    sys.exit("could not confirm root; run scripts/supersu_grant.sh by hand")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--update-img")
    ap.add_argument("--supersu")
    ap.add_argument("--system-img", help="use an already built rooted image instead of building one")
    ap.add_argument("--rkdevtool", required=True, help="folder containing RKDevTool.exe")
    ap.add_argument("--e2fs-bin")
    ap.add_argument("--adb", help="adb.exe (default: adb on PATH, else RKDevTool\\bin\\adb.exe)")
    ap.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    ap.add_argument("--dry-run", action="store_true", help="stage everything but don't click Run")
    ap.add_argument("--device-wait", type=int, default=120)
    ap.add_argument("--flash-timeout", type=int, default=900)
    ap.add_argument("--boot-timeout", type=int, default=600)
    a = ap.parse_args()
    if not a.system_img and not (a.update_img and a.supersu):
        ap.error("give --system-img, or both --update-img and --supersu")
    adb_exe = a.adb or shutil.which("adb") or os.path.join(a.rkdevtool, "bin", "adb.exe")

    work = tempfile.mkdtemp(prefix="c4t3_oneclick_")
    try:
        image = a.system_img
        if not image:
            image = os.path.join(work, "system_ROOTED_small.img")
            build_image(a, image)
        if not a.yes and not a.dry_run:
            print("\nThis overwrites the tablet's system partition (not data, boot or recovery).")
            print("Back up first if you haven't: scripts/backup_device.sh")
            if input("Type YES to flash: ").strip() != "YES":
                sys.exit("aborted")
        if not flash(a, image, work, adb_exe):
            return
    finally:
        shutil.rmtree(work, ignore_errors=True)
    wait_boot(adb_exe, a.boot_timeout)
    grant(adb_exe)
    print("\nDone. adb shell su -c id  ->  uid=0(root)")


if __name__ == "__main__":
    main()
