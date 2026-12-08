#!/bin/bash
# Build TWRP for onn11TabletPro from the device repo (kewb/android_device_boe_onn11tabletpro).
#   scripts/twrp-build.sh [twrp_tree]   (default ~/android/twrp)
# Output: out/twrp/recovery_twrp.img + SHA256SUMS + INFO.txt, header checked against the
# 2026-12-05 stock recovery_b dump. Host-only. Flashes nothing.
set -euo pipefail
ONN=$(cd "$(dirname "$0")/.." && pwd)
DEVREPO=${DEVREPO:-$HOME/android/android_device_boe_onn11tabletpro}
STOCK=${STOCK:-$HOME/android/backup/onn11-raw-20261205T200758Z/partitions/recovery_b.img} \
  "$DEVREPO/scripts/build.sh" "${1:-$HOME/android/twrp}" "$ONN/out/twrp"
