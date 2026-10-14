#!/usr/bin/env bash
# The T3's SuperSU prompt ignores touch (another window overlaps it) and times out in ~10 s.
# Trigger a root request and press "Grant" with key events, all inside one on-device command
# so adb round trips don't eat the timeout. Run once after the first boot.
export MSYS_NO_PATHCONV=1
adb shell "(su -c 'id > /data/local/tmp/su_ok.txt' ; echo rc=\$? > /data/local/tmp/su_rc.txt) & \
  sleep 1.5; input keyevent 22; input keyevent 22; input keyevent 20; sleep 0.5; input keyevent 66; sleep 3; \
  cat /data/local/tmp/su_rc.txt"
echo "expect rc=0. Verify with:  adb shell su -c id"
