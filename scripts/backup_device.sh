#!/usr/bin/env bash
# Back up the T3's partitions and Control4/app data over adb (needs root).
# Usage: backup_device.sh OUTDIR
# Note: this old adbd has no `adb exec-out`; we dd to internal storage and pull instead.
set -u
export MSYS_NO_PATHCONV=1
OUT="${1:?usage: backup_device.sh OUTDIR}"; mkdir -p "$OUT"; cd "$OUT"
S=/mnt/internal_sd/bk
adb shell "su -c 'mkdir -p $S; chmod 777 $S'"
for p in misc:mtdblock0 kernel:mtdblock1 boot:mtdblock2 recovery:mtdblock3 \
         metadata:mtdblock7 kpanic:mtdblock8 backup:mtdblock4 system:mtdblock9; do
  n=${p%%:*}; d=${p##*:}
  echo "== $n"
  adb shell "su -c 'dd if=/dev/block/$d of=$S/$n.img bs=1048576 2>/dev/null; chmod 666 $S/$n.img'"
  dev=$(adb shell "su -c 'sha256sum $S/$n.img'" | tr -d '\r' | cut -d' ' -f1)
  adb pull "$S/$n.img" "$n.img" >/dev/null
  host=$(sha256sum "$n.img" | cut -d' ' -f1)
  [ "$host" = "$dev" ] && echo "OK $n $host" || echo "MISMATCH $n"
  adb shell "su -c 'rm $S/$n.img'"
done
adb shell "su -c 'mkdir -p $S/files; cp -r /data/control4 /data/data /data/system /data/misc /data/app $S/files/; chmod -R 777 $S'"
adb pull "$S/files" data_files | tail -1
adb shell "su -c 'rm -r $S/files; rmdir $S'"
echo "done. NOTE: data_files contains device-specific Control4 data; keep it private."
