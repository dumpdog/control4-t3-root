# Rooting a Control4 T3 touchscreen (RK3188, Android 4.4.2)

How a discontinued Control4 T3 (`glassedge`, firmware 3.2.1.589103) was rooted, backed up, and turned into a
general-purpose Android 4.4.2 tablet with a web browser. Everything here was done on a real T3. Use at your own
risk: you can soft-brick the tablet, though it is recoverable from loader mode (see [Recovery](#recovery)).

**The repo itself has scripts and notes only.** The firmware, SuperSU and tools are attached to the
[release](../../releases/latest) instead, and no device dumps are published anywhere.

## TL;DR

| What | Result |
|---|---|
| SoC / OS | Rockchip RK3188, Android 4.4.2 (KOT49H), kernel 3.0.x, ~1 GB RAM, 1280x800 FocalTech touch |
| Bootloader unlock | **Not needed.** The loader accepts images over rockusb (RKDevTool) |
| `boot`/`kernel`/`recovery` | **Signature-checked (Rockchip Secure Boot).** Any repacked `boot.img` boots to recovery "No command" |
| `system` | **Not checked.** Editing it works. This is how root is installed |
| Root | SuperSU 2.82 SR5 installed into `/system`, started at boot by the stock `flash_recovery` service |
| New Android version | Not possible by flashing: needs a new kernel, which Secure Boot blocks |

## Downloads

The [v1.0.0 release](../../releases/latest) bundles everything below that isn't source: `update.img`, the SuperSU zip,
RKDevTool, the Rockchip driver, and a prebuilt rooted `system_ROOTED_small.img.zip` (so you can skip Cygwin and
building: pass it to `oneclick_root.py --system-img`). `SHA256SUMS.txt` is attached. The repo itself holds only the
scripts and notes.

## What you need

* The T3, a USB data cable, and a Windows PC (steps for Linux are the same except the Rockchip tools).
* `update.img` for the T3 (Control4 firmware 3.2.1.589103; MD5 `b05f6be4560be240601553dc53bbe027`).
* Rockchip tools: **RKDevTool v2.79** and **Rockchip DriverAssistant v5.1.1** (the driver, including the ADB driver).
* [SuperSU 2.82-SR5](https://download.chainfire.eu/supersu) zip (official site; needs a browser click-through).
  SHA-256 of the file I used: `b53beee2e2ca7b74f5a91f957525a660afd180c6e2ceca9017697d0686a5d49f`
* Android [platform-tools](https://developer.android.com/tools/releases/platform-tools) (adb).
* `e2fsprogs` (`debugfs`, `e2fsck`, `resize2fs`) and Python 3.
  * Linux: `apt install e2fsprogs`.
  * Windows without admin: install [Cygwin](https://www.cygwin.com/) with only the `e2fsprogs` package into a user folder
    (`setup-x86_64.exe -q -R <dir> -s <mirror> -P e2fsprogs --no-admin`). MSYS2 does not ship e2fsprogs.

## One-click (Windows)

Steps 1 to 3 below, automated. `scripts/oneclick_root.py` builds the image, starts a **copy** of RKDevTool, reboots the
tablet to loader mode, clicks Run for you, waits for the flash and the first boot, then presses **Grant** on the SuperSU
prompt:

```
python scripts/oneclick_root.py --update-img update.img --supersu SR5-SuperSU-v2.82-SR5-*.zip ^
    --rkdevtool path\to\RKDevTool_Release_v2.79 --e2fs-bin path\to\cygwin\usr\sbin
```

Needs the Rockchip driver installed and the tablet connected with adb on, or already in loader mode (a stock tablet
has adb off, so use the button combo in [Getting into loader mode](#getting-into-loader-mode)). It asks you to
type `YES` before flashing (`--yes` skips that; `--dry-run` stops before clicking Run). Back up first with
`scripts/backup_device.sh`.

How it works: RKDevTool has no command line, so `scripts/rkcfg.py` writes the tool's own download-list file
(`config.cfg`, which it loads at startup; format in [docs/findings.md](docs/findings.md)) and the script then sends the
Run button its click (control ID 1006) and reads the tool's log box. Your RKDevTool folder is never modified.

## Step 1: build the rooted system image

```bash
python scripts/build_rooted_system.py \
    --update-img path/to/update.img \
    --supersu   path/to/SR5-SuperSU-v2.82-SR5-20171001224502.zip \
    --out       system_ROOTED_small.img \
    --e2fs-bin  "<dir with debugfs/e2fsck/resize2fs>"   # omit if on PATH
```

What it does:

1. Unpacks `update.img` (RKFW/RKAF) and takes `system.img` (ext4, 1 GiB, padded).
2. With `debugfs`, adds SuperSU the way its own installer does for API 19 / armeabi-v7a:
   `/system/xbin/{su,daemonsu,supolicy}`, `/system/bin/.ext/.su`, `/system/lib/libsupol.so`,
   `/system/app/Superuser.apk`, `/system/etc/install-recovery.sh` (+ symlink in `/system/bin`),
   `/system/etc/.installed_su_daemon`. Every file gets owner root and label `u:object_r:system_file:s0`.
   The stock `init.rc` already has a `flash_recovery` service that runs `install-recovery.sh` at boot,
   which starts `daemonsu`.
3. Changes `persist.sys.usb.config` in `/system/build.prop` from `mass_storage` to `mtp,adb` so adb is on at boot.
   The edit is done **in place with the same length** (a padding comment line). Do not `rm` and rewrite
   `build.prop` with debugfs: the root directory block is full and `rm` frees the inode but fails to remove the
   directory entry, leaving a corrupt entry.
4. Shrinks the filesystem to 143,000 blocks (~558 MiB) and trims the file. See "Size limit" below.
5. Runs `e2fsck` (it also fixes the stale size on the resize inode that `resize2fs` leaves behind).

The original `update.img` is never modified. Takes about a minute.

## Getting into loader mode

A stock T3 has adb off, so you can't use `adb reboot loader`. Put it in Flash Mode by hand instead: connect the
tablet's USB cable to the PC **while holding the button combo**, then release once RKDevTool shows
**Found One LOADER Device**.

| Model | Hold while plugging in USB |
|---|---|
| T3 tabletop (TT) | **Power + Volume Up** |
| T3 wall | **Reset** (reported, not verified here) |

Reported by a user; the TT combo is untested on this unit, which was already booted with adb available. If it still
shows "No Devices Found", recheck the cable (it must carry data) and the Rockchip driver. For `oneclick_root.py`, do this
first and start the script with the tablet already in loader mode; it then skips the adb reboot.

## Step 2: flash it

1. Install the Rockchip driver (`DriverInstall.exe`, "Install Driver").
2. Put the tablet in **loader mode** (see [Getting into loader mode](#getting-into-loader-mode)).
   RKDevTool should say **Found One LOADER Device**.
3. In RKDevTool, open the **Download Image** tab (**not** Upgrade Firmware, which only accepts a full `update.img`
   and fails with "Created image object failed").
4. Set the table to two rows:

   | Tick | Address | Name | Path |
   |---|---|---|---|
   | **no** | `0x00000000` | `Loader` | *(empty)* |
   | yes | `0x00744000` | `system` | `system_ROOTED_small.img` |

   Row 0 is RKDevTool's loader row. If it is ticked, the tool tries to load that file as a loader and fails with
   "Creating image object failed" (this is why putting `boot.img` or the system image in row 0 fails). The tablet
   is already in loader mode, so leave row 0 unticked. Addresses are sector numbers from the firmware's `parameter` file.
5. Click **Run**. First boot shows "Control4 is upgrading..." and ends at Control4's "add this device" screen.
   That's normal.

### Size limit

RKDevTool refuses anything larger than the partition size it reads from the tablet:
`image size is larger than partition, image=2097152, partition=1159883` (512-byte sectors). The stock image is
1 GiB but holds only ~505 MiB of data, so the script shrinks it. `--blocks` must stay under 144,985 (4 KiB blocks).
Nothing is written when this check fails.

## Step 3: grant root to adb

```bash
adb devices                # should list the tablet as "device"
adb shell su -c id         # triggers a SuperSU prompt on the tablet
```

The SuperSU prompt **ignores touch** on this tablet and times out after ~10 s, so tapping it never works. Press the
button with key events. `scripts/supersu_grant.sh` does it in one on-device command (right, right, down, Enter =
**Grant**); you can also run those `input keyevent` calls yourself. The "Ask again" box is unchecked, so the grant is
permanent. Verify:

```
$ adb shell su -c id
uid=0(root) gid=0(root) context=u:r:init:s0
```

## Step 4: back up (recommended before changing more)

```bash
scripts/backup_device.sh ./backup
```

`adb exec-out` doesn't exist on this adbd, so it dd's each partition to `/mnt/internal_sd`, SHA-256 checks it against
the copy on the PC, and deletes the staged copy. It also copies `/data/control4`, `/data/data`, `/data/system`,
`/data/misc`, `/data/app`. **Keep the backup private**; it contains device-specific Control4 data.

## Step 5: install a browser

Stock WebView is Chromium 30 (2014), too old for current Home Assistant. Firefox for Android 68 is the last release for
4.4:

```bash
curl -O https://archive.mozilla.org/pub/mobile/releases/68.11.0/android-api-16/en-US/fennec-68.11.0.en-US.android-arm.apk
# SHA-256 b30c7aa24919eb36a82a742cfc488eab745b607ede0be49ab20060cc9bab96cc  (matches Mozilla's SHA256SUMS)
adb install -r fennec-68.11.0.en-US.android-arm.apk
adb shell am start -n org.mozilla.firefox/.App
```

Open your Home Assistant URL in it. Whether the current HA frontend runs acceptably on Firefox 68 / this CPU is
untested here; see [docs/findings.md](docs/findings.md) for fallbacks.

## Recovery

* **Tablet shows an Android robot with "No command"** = it booted recovery. Almost always a modified
  `boot`/`kernel`/`recovery`, or a recovery flag in `misc`. Flash the **original** `boot.img` from your
  `update.img` at `0x0000A000` with RKDevTool's Download Image tab. This fixed it every time here.
* **`misc` contains a recovery command:** the stock `misc.img` has `boot-recovery` and `--wipe_all` at offset
  `0x4000`, so don't flash it to a working device. A zero-filled 49,152-byte file at `0x00002000` clears it.
* **Full restore:** RKDevTool, **Upgrade Firmware** tab, load the original `update.img`. This wipes the tablet.
* **Backups are only as good as their source.** The `system` partition you back up after rooting contains the root
  files. The factory system is inside `update.img`.

## Partition map (from the stock `parameter`)

| Partition | Sector address | Notes |
|---|---|---|
| misc | `0x00002000` | recovery flags |
| kernel | `0x00004000` | `KRNL` image, signature checked |
| boot | `0x0000A000` | Android bootimg + ramdisk, signature checked |
| recovery | `0x00010000` | signature checked |
| system | `0x00744000` | ext4, 1 GiB partition, **safe to edit** |

## Credits and licences

Scripts in this repo: MIT. SuperSU is Chainfire's and is not redistributed here (see its own licence). Rockchip
tools, Control4 firmware, and Firefox belong to their owners; this repo only links to official sources.
