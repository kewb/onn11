#!/usr/bin/env bash
# Full V2 image build (m droid) with a disk guard. Host-only; flashes nothing.
#
#   ONN11_AVB_KEY=~/keys/onn11_avb_dev.pem scripts/v2-full-build.sh [--extract]
#
# The WSL disk lives on a Windows drive (HOST_MNT, default /mnt/i). The guard stops the
# build if that drive drops below MIN_FREE_GB, before the VHDX can fill it.
# Log: $LOG (default ~/android/v2-full-build.log).
set -uo pipefail
ONN=$(cd "$(dirname "$0")/.." && pwd)
HOST_MNT=${HOST_MNT:-/mnt/i}
MIN_FREE_GB=${MIN_FREE_GB:-25}
LOG=${LOG:-$HOME/android/v2-full-build.log}
export JOBS=${JOBS:-24}
[ -n "${ONN11_AVB_KEY:-}" ] || { echo "error: set ONN11_AVB_KEY (RSA4096, outside the tree)" >&2; exit 1; }

free_gb() { df -BG --output=avail "$HOST_MNT" 2>/dev/null | tail -1 | tr -dc 0-9; }
[ -n "$(free_gb)" ] || { echo "error: cannot read free space on $HOST_MNT" >&2; exit 1; }
echo "start: $(date -Is), $HOST_MNT free $(free_gb) GB, JOBS=$JOBS" | tee "$LOG"

bash "$ONN/scripts/v2-build.sh" "$@" droid >> "$LOG" 2>&1 &
pid=$!
while kill -0 "$pid" 2>/dev/null; do
  f=$(free_gb)
  if [ -n "$f" ] && [ "$f" -lt "$MIN_FREE_GB" ]; then
    echo "disk guard: $HOST_MNT has ${f} GB free (< $MIN_FREE_GB); stopping the build" | tee -a "$LOG"
    pkill -TERM -P "$pid"; pkill -TERM -f soong_ui; pkill -TERM -f 'prebuilts/build-tools/linux-x86/bin/ninja'
    wait "$pid"; echo "end: $(date -Is) stopped by disk guard" | tee -a "$LOG"; exit 3
  fi
  sleep 60
done
wait "$pid"; rc=$?
echo "end: $(date -Is) exit $rc, $HOST_MNT free $(free_gb) GB" | tee -a "$LOG"
exit $rc
