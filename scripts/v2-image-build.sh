#!/usr/bin/env bash
# V2 image build with a disk guard. Host-only; flashes nothing.
#
#   ONN11_AVB_KEY=~/keys/onn11_avb_dev.pem scripts/v2-image-build.sh [--extract]
#
# TARGETS defaults to the vendor-side images only. V2 replaces the 049 vendor; the system
# side is the ColorOS port, so a Lineage system image (m droid) is not built. vbmetaimage is
# left out on purpose: the top-level vbmeta describes every partition, system included,
# and would pull the whole OS into the build. Each vendor-side image is still signed.
#
# The WSL disk lives on a Windows drive (HOST_MNT, default /mnt/i). The guard stops the
# build if that drive drops below MIN_FREE_GB, before the VHDX can fill it.
# Log: $LOG (default ~/android/v2-image-build.log).
set -uo pipefail
ONN=$(cd "$(dirname "$0")/.." && pwd)
HOST_MNT=${HOST_MNT:-/mnt/i}
MIN_FREE_GB=${MIN_FREE_GB:-25}
LOG=${LOG:-$HOME/android/v2-image-build.log}
TARGETS=${TARGETS:-vendorimage odmimage vendor_dlkmimage vendorbootimage}
export JOBS=${JOBS:-24}
[ -n "${ONN11_AVB_KEY:-}" ] || { echo "error: set ONN11_AVB_KEY (RSA4096, outside the tree)" >&2; exit 1; }

free_gb() { df -BG --output=avail "$HOST_MNT" 2>/dev/null | tail -1 | tr -dc 0-9; }
[ -n "$(free_gb)" ] || { echo "error: cannot read free space on $HOST_MNT" >&2; exit 1; }
echo "start: $(date -Is), targets: $TARGETS, $HOST_MNT free $(free_gb) GB, JOBS=$JOBS" | tee "$LOG"

# shellcheck disable=SC2086  # TARGETS is a word list
bash "$ONN/scripts/v2-build.sh" "$@" $TARGETS >> "$LOG" 2>&1 &
pid=$!
while kill -0 "$pid" 2>/dev/null; do
  f=$(free_gb)
  if [ -n "$f" ] && [ "$f" -lt "$MIN_FREE_GB" ]; then
    echo "disk guard: $HOST_MNT has ${f} GB free (< $MIN_FREE_GB); stopping the build" | tee -a "$LOG"
    pkill -TERM -P "$pid"; pkill -TERM -f soong_ui; pkill -TERM -f 'prebuilts/build-tools/linux-x86/bin/ninja'
    wait "$pid"; echo "end: $(date -Is) stopped by disk guard" | tee -a "$LOG"; exit 3
  fi
  sleep 30
done
wait "$pid"; rc=$?
echo "end: $(date -Is) exit $rc, $HOST_MNT free $(free_gb) GB" | tee -a "$LOG"
exit $rc
