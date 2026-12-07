#!/system/bin/sh
# onn11 boot logger (Magisk overlay.d, started from onn11diag.rc at 'on init').
# Every 15 s it writes a snapshot (getprop, mounts, ps, dmesg, logcat) to the unused
# 64 MiB logdump partition.
#
# logdump layout: four 16 MiB slots. Slot 0 is the current boot. On the first pass of
# each boot the older slots move down (2->3, 1->2, 0->1), so the last three boots
# survive up to three later reboots: a boot that hangs can be read after the rollback.
# Each snapshot starts with "ONN11DIAG pass N boot_id ID" and ends with
# "ONN11DIAG end pass N".
[ -e /dev/onn11diag.running ] && exit 0
touch /dev/onn11diag.running
T=/dev/onn11diag.txt
SLOT_MIB=16
BOOT_ID=$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)
n=0
rotated=
while true; do
  n=$((n + 1))
  P=
  for p in /dev/block/by-name/logdump /dev/block/bootdevice/by-name/logdump; do [ -e "$p" ] && P=$p && break; done
  if [ -n "$P" ] && [ -z "$rotated" ]; then
    for s in 2 1 0; do
      dd if=$P of=$P bs=1048576 skip=$((s * SLOT_MIB)) seek=$(((s + 1) * SLOT_MIB)) count=$SLOT_MIB conv=notrunc 2>/dev/null
    done
    sync
    rotated=1
  fi
  {
    echo "ONN11DIAG pass $n boot_id $BOOT_ID uptime $(cat /proc/uptime)"
    echo "=== getprop"; getprop
    echo "=== mounts"; cat /proc/mounts
    echo "=== ps"; ps -A -o PID,PPID,STAT,NAME,WCHAN 2>&1 | head -400
    echo "=== dmesg"; dmesg 2>&1 | tail -4000
    echo "=== logcat"; timeout 8 logcat -d -b all -v threadtime 2>&1 | tail -12000
    echo "ONN11DIAG end pass $n"
  } > $T 2>&1
  chmod 0644 $T
  # At most one slot (16 MiB = 4096 blocks of 4 KiB).
  [ -n "$rotated" ] && dd if=$T of=$P bs=4096 count=4096 conv=notrunc,sync,fsync 2>/dev/null
  [ -d /data/local/tmp ] && cp $T /data/local/tmp/onn11diag.txt 2>/dev/null && chmod 0644 /data/local/tmp/onn11diag.txt
  sync
  sleep 15
done
