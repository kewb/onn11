#!/usr/bin/env bash
# Build a 10 GiB super for the V2 device test (host-only; flashes nothing).
#
#   scripts/v2-build-test-super.sh v2        -> out/v2-test/super-v2.{img,sparse.img}
#   scripts/v2-build-test-super.sh rollback  -> out/v2-test/super-rollback.{img,sparse.img}
#
# The system side is exactly the super running on the tablet (out/cos17-vndk: donor
# ColorOS 17 + com.android.vndk.v33 in system_ext): each image is checked against the
# hash recorded in out/cos17-vndk/report.json before use. system_dlkm is the K1 image
# that dlkm-write.sh put on system_dlkm_b (I:\WSL\k1-test\system_dlkm_k1.img, b286d503…).
# The vendor side is the V2 build (v2) or the onn. 049 images from that same super
# (rollback): the rollback image is the current tablet state in one flashable file.
set -euo pipefail
cd "$(dirname "$0")/.."
KIND=${1:?usage: $0 v2|rollback}
O=${O:-$HOME/android/lineage/out/target/product/onn11TabletPro}
V=out/cos17-vndk
K1_DLKM=${K1_DLKM:-/mnt/i/WSL/k1-test/system_dlkm_k1.img}
K1_DLKM_SHA=b286d5036fc80bfa486be1a4be0553d860f728d2a28bc23c015f2aea0d6c2a13
OUT=out/v2-test
mkdir -p "$OUT"

declare -A IMG=(
  [system]=$V/unpacked/system_b.img [system_ext]=$V/system_ext.img [product]=$V/unpacked/product_b.img
  [my_product]=$V/unpacked/my_product_b.img [my_stock]=$V/unpacked/my_stock_b.img
  [my_region]=$V/unpacked/my_region_b.img [my_manifest]=$V/unpacked/my_manifest_b.img
  [my_engineering]=$V/unpacked/my_engineering_b.img [my_heytap]=$V/unpacked/my_heytap_b.img
  [my_carrier]=$V/unpacked/my_carrier_b.img [my_bigball]=$V/unpacked/my_bigball_b.img
)
case "$KIND" in
  v2) IMG[vendor]=$O/vendor.img; IMG[odm]=$O/odm.img; IMG[vendor_dlkm]=$O/vendor_dlkm.img ;;
  rollback) IMG[vendor]=$V/unpacked/vendor_b.img; IMG[odm]=$V/unpacked/odm_b.img; IMG[vendor_dlkm]=$V/unpacked/vendor_dlkm_b.img ;;
  *) echo "usage: $0 v2|rollback" >&2; exit 2 ;;
esac

echo "== checking inputs"
for name in "${!IMG[@]}"; do
  if [ "$KIND" = v2 ] && [[ $name =~ ^(vendor|odm|vendor_dlkm)$ ]]; then continue; fi
  want=$(python3 -c "import json,sys; print(json.load(open('$V/report.json'))['build']['verified'][sys.argv[1]])" "$name")
  got=$(sha256sum "${IMG[$name]}" | cut -d' ' -f1)
  [ "$got" = "$want" ] || { echo "error: ${IMG[$name]} is not the $name on the tablet ($got != $want)" >&2; exit 1; }
done
[ "$(sha256sum "$K1_DLKM" | cut -d' ' -f1)" = "$K1_DLKM_SHA" ] || { echo "error: $K1_DLKM is not the K1 system_dlkm" >&2; exit 1; }
cp "$K1_DLKM" "$OUT/system_dlkm_k1.img"
IMG[system_dlkm]=$OUT/system_dlkm_k1.img

args=()
for name in "${!IMG[@]}"; do args+=(--image "$name=${IMG[$name]}"); done
raw=$OUT/super-$KIND.img
# the report too: plan-lp-metadata.py will not overwrite an existing --output
rm -f "$raw" "$OUT/super-$KIND.sparse.img" "$OUT/super-$KIND.json"
python3 scripts/plan-lp-metadata.py reports/physical-super-live-2/lpdump-all.txt reports/cos17-userspace-audit.json \
  --layout separate --size-gib 10 "${args[@]}" --build "$raw" --output "$OUT/super-$KIND.json"
img2simg "$raw" "$OUT/super-$KIND.sparse.img"
sha256sum "$raw" "$OUT/super-$KIND.sparse.img" | tee "$OUT/super-$KIND.sha256"
python3 - "$OUT/super-$KIND.json" <<'EOF'
import json, sys
r = json.load(open(sys.argv[1]))['build']
print('partitions verified byte-for-byte:', len(r['verified']), 'metadata copies checked:', r['copies_checked'])
EOF
