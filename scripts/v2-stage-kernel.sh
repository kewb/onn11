#!/usr/bin/env bash
# Stage the prebuilt kernel directory the V2 BoardConfig.mk reads ($(KERNEL_PATH)).
#
#   v2-stage-kernel.sh <K1 dist dir> <output dir, e.g. device/onn/onn11TabletPro-kernel>
#
# Image and system_dlkm come from our own K1 build. DTB, DTBO and vendor modules come from
# onn. 049 byte-for-byte (they are onn.'s, built against the same KMI). Never a donor or
# Xiaomi kernel. Writes STAGED.sha256 listing every staged file. Host-only.
#
# Inputs (override by env): RD = 049 vendor_boot ramdisk, VDLKM = 049 vendor_dlkm root,
# DTB = 049 vendor_boot dtb, DTBO = 049 dtbo.img.
set -euo pipefail
DIST=${1:?K1 dist dir}; OUT=${2:?output dir}
cd "$(dirname "$0")/.."
RD=${RD:-work/vendor-boot-b/rd}
VDLKM=${VDLKM:-work/stock-049-trees/vendor_dlkm}
DTB=${DTB:-work/vendor-boot-b/dtb}
DTBO=${DTBO:-work/stock-049-dtbo/dtbo.img}
# Recorded hashes of the 049 inputs (docs/device-facts.md); refuse anything else.
DTB_SHA=7c5853dcdb68cec1b9698131ae485315e470b5b09fb7a8f11579a0e200519f3e
DTBO_SHA=06e7e58d3d736488c366097add0a4fd6213022bbd07f08724966858e85d5cdaa

verify() { [ "$(sha256sum < "$1" | cut -d' ' -f1)" = "$2" ] || { echo "error: $1 is not the recorded 049 file" >&2; exit 1; }; }
verify "$DTB" "$DTB_SHA"
verify "$DTBO" "$DTBO_SHA"
for f in Image system_dlkm_staging_archive.tar.gz; do [ -f "$DIST/$f" ] || { echo "error: $DIST/$f missing" >&2; exit 1; }; done

rm -rf "$OUT"
mkdir -p "$OUT"/{dtb,vendor_ramdisk,vendor_dlkm,system_dlkm}
cp "$DIST/Image" "$OUT/Image"
cp "$DTB" "$OUT/dtb/onn049.dtb"           # one file keeps the 049 concatenation order
cp "$DTBO" "$OUT/dtbo.img"

stage_mods() {  # <src modules dir> <dest>
  cp "$1"/*.ko "$2"/
  for f in modules.load modules.blocklist modules.softdep modules.load.recovery; do
    [ -f "$1/$f" ] && cp "$1/$f" "$2/$f"
  done
  return 0
}
stage_mods "$RD/lib/modules" "$OUT/vendor_ramdisk"
stage_mods "$VDLKM/lib/modules" "$OUT/vendor_dlkm"

tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
tar -xzf "$DIST/system_dlkm_staging_archive.tar.gz" -C "$tmp"
sd=$(dirname "$(find "$tmp" -name modules.load | head -1)")
find "$tmp" -name '*.ko' -exec cp {} "$OUT/system_dlkm/" \;
cp "$sd/modules.load" "$OUT/system_dlkm/modules.load"
sed -i 's#.*/##' "$OUT/system_dlkm/modules.load"

# Every module named in a load list must be staged somewhere: the build only copies the
# .ko files, and init loads by name from each partition's own list.
rc=0
for part in vendor_ramdisk vendor_dlkm system_dlkm; do
  n=0; elsewhere=0
  while read -r m; do
    m=${m##*/}; [ -n "$m" ] || continue; n=$((n+1))
    if [ ! -f "$OUT/$part/$m" ]; then
      if ls "$OUT"/*/"$m" > /dev/null 2>&1; then elsewhere=$((elsewhere+1))
      else echo "error: $part/modules.load names $m, staged nowhere" >&2; rc=1; fi
    fi
  done < "$OUT/$part/modules.load"
  echo "$part: $(ls "$OUT/$part"/*.ko | wc -l) modules, load list $n ($elsewhere loaded from another partition, as on 049)"
done
[ $rc = 0 ] || exit 1

(cd "$OUT" && find . -type f ! -name STAGED.sha256 | sort | xargs sha256sum) > "$OUT/STAGED.sha256"
echo "release: $(strings "$OUT/Image" | grep -m1 -oE '^Linux version [0-9][^ ]+')"
echo "staged into $OUT ($(wc -l < "$OUT/STAGED.sha256") files)"
