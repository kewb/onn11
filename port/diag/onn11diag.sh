#!/system/bin/sh
# onn11 boot logger (Magisk overlay.d, started from onn11diag.rc at 'on init').
# Writes boot snapshots to the unused 64 MiB logdump partition.
#
# logdump layout: four 16 MiB slots. Slot 0 is the current boot. As soon as logdump
# appears, the older slots move down (2->3, 1->2, 0->1) and slot 0 is zeroed, so the
# last three boots survive up to three later reboots: a boot that hangs or resets can be
# read after the rollback.
#
# Inside a slot:
#   0 .. 12 MiB   full snapshot (getprop, mounts, ps, dmesg, logcat), every 15 s.
#                 Starts "ONN11DIAG pass N boot_id ID", ends "ONN11DIAG end pass N".
#   12 .. 16 MiB  fast snapshot (uptime, dmesg only), every second for the first
#                 FAST_SECS of uptime, then every 15 s. Starts "ONN11DIAG fast N boot_id ID",
#                 ends "ONN11DIAG end fast N".
# The fast snapshot closes the blind window of V2 attempts 3-4: logdump was missing on the
# first pass (the old loop then slept 15 s) and the first write waited for logcat (8 s), so
# a reset in the first ~40 s left nothing.
[ -e /dev/onn11diag.running ] && exit 0
touch /dev/onn11diag.running
T=/dev/onn11diag.txt
F=/dev/onn11diag.fast.txt
SLOT_MIB=16
FULL_BLOCKS=3072   # 12 MiB in 4 KiB blocks
FAST_SEEK=3072
FAST_BLOCKS=1024   # 4 MiB
FAST_SECS=150
BOOT_ID=$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)
P=
rotated=
n=0
f=0
last_full=-100
full_pid=

find_logdump() {
  for p in /dev/block/by-name/logdump /dev/block/bootdevice/by-name/logdump; do
    [ -e "$p" ] && P=$p && return 0
  done
  return 1
}

rotate() {
  for s in 2 1 0; do
    dd if=$P of=$P bs=1048576 skip=$((s * SLOT_MIB)) seek=$(((s + 1) * SLOT_MIB)) count=$SLOT_MIB conv=notrunc 2>/dev/null
  done
  dd if=/dev/zero of=$P bs=1048576 count=$SLOT_MIB conv=notrunc 2>/dev/null
  sync
  rotated=1
}

fast_pass() {
  f=$((f + 1))
  {
    echo "ONN11DIAG fast $f boot_id $BOOT_ID uptime $(cat /proc/uptime)"
    echo "=== dmesg"; dmesg 2>&1 | tail -6000
    echo "ONN11DIAG end fast $f"
  } > $F 2>&1
  [ -n "$rotated" ] && dd if=$F of=$P bs=4096 seek=$FAST_SEEK count=$FAST_BLOCKS conv=notrunc,sync,fsync 2>/dev/null
}

full_pass() {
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
  [ -n "$rotated" ] && dd if=$T of=$P bs=4096 count=$FULL_BLOCKS conv=notrunc,sync,fsync 2>/dev/null
  [ -d /data/local/tmp ] && cp $T /data/local/tmp/onn11diag.txt 2>/dev/null && chmod 0644 /data/local/tmp/onn11diag.txt
  sync
}

# Wait for logdump in 0.2 s steps (up to 30 s), then rotate and write a fast pass at once.
i=0
while ! find_logdump && [ $i -lt 150 ]; do sleep 0.2; i=$((i + 1)); done
[ -n "$P" ] && rotate
fast_pass

while true; do
  [ -z "$P" ] && find_logdump && rotate
  up=$(cut -d. -f1 /proc/uptime)
  # The full pass runs in the background (logcat can take 8 s), one at a time.
  if [ $((up - last_full)) -ge 15 ] && { [ -z "$full_pid" ] || ! kill -0 $full_pid 2>/dev/null; }; then
    last_full=$up
    n=$((n + 1))   # here, not in the background subshell
    full_pass &
    full_pid=$!
  fi
  if [ $up -lt $FAST_SECS ]; then
    sleep 1
  else
    sleep 15
  fi
  fast_pass
done
