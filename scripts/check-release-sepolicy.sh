#!/usr/bin/env bash
# Compile the full on-device SELinux policy on the host, as init does at boot
# (system/core/init/selinux.cpp split-policy compile), with port/release/sepolicy/onn11.cil
# appended to the donor system_ext policy. Host only.
#
#   scripts/check-release-sepolicy.sh [system_ext.img]   default: the donor out/cos17-vndk/system_ext.img
#                                                        (then onn11.cil is appended here)
# Two compiles: as init (-N, neverallows not checked) must succeed; a second with neverallows
# on reports any violation (the donor + onn. vendor already have some; onn11 must add none).
set -euo pipefail
cd "$(dirname "$0")/.."
SECILC=${SECILC:-$HOME/android/lineage/out/host/linux-x86/bin/secilc}
LINEAGE_OUT=${LINEAGE_OUT:-$HOME/android/lineage/out/target/product/onn11TabletPro}
SE_IMG=${1:-out/cos17-vndk/system_ext.img}
FUSE=tools/erofsfuse-deb/root
T=$(mktemp -d)
mnt() { mkdir -p "$T/$2"; LD_LIBRARY_PATH=$FUSE/lib/x86_64-linux-gnu $FUSE/usr/bin/erofsfuse "$1" "$T/$2" >/dev/null 2>&1; }
cleanup() { for d in sys se prod; do fusermount -u "$T/$d" 2>/dev/null || true; done; rm -rf "$T"; }
trap cleanup EXIT
mnt out/cos17-vndk/unpacked/system_b.img sys
mnt "$SE_IMG" se
mnt out/cos17-vndk/unpacked/product_b.img prod

VS=$LINEAGE_OUT/vendor/etc/selinux
VER=$(cat "$VS/plat_sepolicy_vers.txt")
SYS=$T/sys/system/etc/selinux
SECIL=$T/se/etc/selinux/system_ext_sepolicy.cil
if [ $# -eq 0 ]; then
  cat "$SECIL" - port/release/sepolicy/onn11.cil <<< '' > "$T/system_ext_sepolicy.cil"
  SECIL=$T/system_ext_sepolicy.cil
fi
GENFS=$(ls "$SYS"/plat_sepolicy_genfs_*.cil | sort | head -1)   # init picks by vendor API; log shows 202504
args=("$SYS/plat_sepolicy.cil" "$GENFS" "$SYS/mapping/$VER.cil")
[ -f "$SYS/mapping/$VER.compat.cil" ] && args+=("$SYS/mapping/$VER.compat.cil")
args+=("$SECIL")
[ -f "$T/se/etc/selinux/mapping/$VER.cil" ] && args+=("$T/se/etc/selinux/mapping/$VER.cil")
[ -f "$T/prod/etc/selinux/product_sepolicy.cil" ] && args+=("$T/prod/etc/selinux/product_sepolicy.cil")
[ -f "$T/prod/etc/selinux/mapping/$VER.cil" ] && args+=("$T/prod/etc/selinux/mapping/$VER.cil")
args+=("$VS/plat_pub_versioned.cil" "$VS/vendor_sepolicy.cil")
[ -f "$LINEAGE_OUT/odm/etc/selinux/odm_sepolicy.cil" ] && args+=("$LINEAGE_OUT/odm/etc/selinux/odm_sepolicy.cil")
echo "vendor plat version $VER, genfs $(basename "$GENFS"), system_ext policy $SECIL"

echo "== compile as init (-N)"
"$SECILC" -m -M true -G -N -c 30 "${args[@]}" -o "$T/policy" -f /dev/null
echo "ok: $(stat -c%s "$T/policy") bytes"

echo "== neverallow check"
"$SECILC" -m -M true -G -c 30 "${args[@]}" -o "$T/policy.nv" -f /dev/null > "$T/nv.log" 2>&1 || true
grep -E "neverallow|Failed" "$T/nv.log" | grep -c . | sed 's/^/neverallow lines: /'
grep -E -B3 -A1 "onn11_(compat|touch|absent|legacy)" "$T/nv.log" | head -60 || true
