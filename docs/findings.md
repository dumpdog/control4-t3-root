# Findings and dead ends

Notes from the project, so you don't repeat the experiments.

## Hardware and firmware

* `update.img` is an RKFW container holding an RKAF image. Partitions: `bootloader` (RK3188Loader(L)_V2.15),
  `parameter`, `misc`, `kernel`, `boot`, `recovery`, `system`, `backup`. Android 4.4.2, build KOT49H,
  fingerprint `rockchip/rk3188/rk3188:4.4.2/KOT49H/589103-res:user/release-keys`.
* On the running tablet `/proc/mtd` shows system and cache at 1 GiB each, userdata 2.5 GiB, and a 2.7 GiB
  internal SD. Touch is `ft5x0x_ts` (1280x800).
* Control4 adds `init.control4.rc` and `/system/control4/` (init scripts, `sshd` service, log collectors). Several
  of its services run as root.
* SELinux is **Enforcing**. SuperSU's `daemonsu` runs as `u:r:init:s0`.

## Secure Boot: why `boot.img` can't be edited

Boot-ramdisk module `drmboot.ko` contains Rockchip Secure Boot symbols (`SecureBootEn`, `SecureBootCheckOK`,
`RKNAND_LOADER_LOCK`, `RKNAND_LOADER_UNLOCK`, `RKNAND_ENASBLE_SECURE_BOOT`). Observed behaviour:

| Flashed to `boot` | Result |
|---|---|
| original `boot.img` | boots |
| ramdisk edited (`ro.secure=0`, adb on) | recovery, "No command" |
| ramdisk byte-identical after decompress, only re-gzipped + new header ID | recovery, "No command" |

So the loader rejects any repacked boot image, even with identical contents. The 20-byte header ID is not the standard
SHA-1 over kernel, ramdisk and second (tried all combinations of kernel/ramdisk/padded/raw, with and without sizes).
It was not pursued further. `system` has no such check.

Untested idea: read `RKNAND_LOADER_STATUS` as root to see whether the loader is actually locked. That could tell you if a
custom kernel is possible at all.

## RKDevTool v2.79 internals (reversed with REA/Ghidra)

* No command-line interface. The only argv use is MFC's default `GetCommandLineW`.
* `config.ini` key `DEFAULT_IMAGE_CONFIG=config.cfg` makes it load that download list at startup.
* `.cfg` format: header of 29 bytes (`"CFG\0"`, u16 29, SYSTEMTIME, u8 row count, u32 29, u16 610), then 610-byte
  records: u16 610, `WCHAR name[40]`, `WCHAR path[260]`, u32 sector address, u32 ticked. Strings are UTF-16LE; the
  padding after the NUL is uninitialised memory, so stop decoding at the first NUL.
* Row 0 is the loader row. If it is ticked, Run loads its path as a loader and fails with "Creating image object
  failed". Rows 1+ are written as partitions. For a tablet already in loader mode, row 0 must be unticked.
* Run refuses an adb-mode tablet ("Match device type failed"); `adb reboot loader` first.
* Control IDs: Run 1006, status text 1004 ("Found One ADB/LOADER Device"), log list box 1003. Messages come back as
  modal `#32770` boxes.

## Dead ends worth knowing

* `adb exec-out` is unsupported by the 4.4 adbd ("error: closed", empty output). Use `dd` to a file and `adb pull`.
* Git Bash rewrites `/tmp/...` or `/cache/...` into Windows paths. Set `MSYS_NO_PATHCONV=1` for adb calls.
* Cygwin `debugfs` doesn't understand Git Bash `/c/...` paths. Run it with relative names from the working directory.
* `debugfs write <local> /dir/name` creates the entry in the *current* directory with a literal name. Use `cd /dir`
  then `write <local> name`.
* `debugfs rm /build.prop` printed "No free space in the directory" and left a dangling entry (freed inode,
  entry still present). `e2fsck -fy` clears it. Avoid by patching in place.
* RKDevTool's `ROCKUSB_TIMEOUT` was not the cause of a failed system flash; the image size was.

## Running Home Assistant

Stock WebView is Chromium 30; the HA frontend needs a much newer engine. Options on 4.4.2:

1. Firefox for Android 68.11.0 (step 5 in the README). HA still ships an ES5 bundle for older browsers; test it.
2. A lighter dashboard that old browsers can render: AppDaemon's HADashboard, or a small static page calling the HA
   REST/WebSocket API.
3. The HA Companion app needs Android 5+ and won't install.

For a kiosk: install a browser, set it as the home app, keep the screen on, and (reversibly) turn off the Control4
launcher with `pm disable-user`. Check first that Control4's services don't force a reboot when the launcher is gone.
This part wasn't done here.
