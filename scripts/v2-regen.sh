#!/usr/bin/env bash
# Regenerate every derived file of the V2 device tree from the extracted onn. 049 trees,
# then check the blob list's dependency closure. Host-only: touches no device.
#
# Inputs (override by env): W = extracted 049 trees, R = creek reference checkout,
# VNDK = AOSP target/product/gsi/33.txt.
set -euo pipefail
cd "$(dirname "$0")/.."
W=${W:-work/stock-049-trees}
R=${R:-$HOME/android/ref/creek}
VNDK=${VNDK:-$HOME/android/ref/aosp/vndk-33.txt}
RD=${RD:-work/vendor-boot-b/rd}   # unpacked 049 vendor_boot ramdisk
T=device/boe/onn11TabletPro
mkdir -p reports/v2

echo '== blob list'
python3 scripts/vendor-blob-map.py --onn vendor "$W/vendor.files" --onn odm "$W/odm.files" \
  --links "$W/links.txt" --arm64-only --decisions "$T/blob-decisions.tsv" --options "$T/blob-options.tsv" \
  --ref-blobs "$R/android_device_xiaomi_creek/proprietary-files.txt" --ref-stock "$R/dump/all_files.txt" \
  --output reports/v2/blob-map.json --draft "$T/proprietary-files.txt"

echo '== stock text configs'
python3 scripts/v2-import-stock-config.py --vendor "$W/vendor" --vendor-ramdisk "$RD" --tree "$T"

echo '== props and VINTF manifest'
python3 scripts/v2-gen-vendor-config.py --stock-vendor-prop "$W/vendor/build.prop" \
  --stock-odm-prop "$W/odm/etc/build.prop" --stock-manifest "$W/vendor/etc/vintf/manifest.xml" --tree "$T"

echo '== config.fs (vendor AIDs, file capabilities)'
python3 scripts/v2-gen-config-fs.py --stock-vendor "$W/vendor" \
  --aid-header "${AIDH:-$HOME/android/lineage/system/core/libcutils/include/private/android_filesystem_config.h}" --tree "$T" >/dev/null

echo '== blob closure'
rcs=()
for f in "$T"/rootdir/etc/*.rc; do rcs+=(--rc "$f"); done
python3 scripts/v2-check-blob-closure.py --list "$T/proprietary-files.txt" --vendor "$W/vendor" --odm "$W/odm" \
  --vndk "$VNDK" --source-libs "$T/source-built.txt" --source-bins "$T/source-built.txt" \
  --rc-absent "$T/rc-absent-services.txt" --needed-fixups "$T/needed-fixups.tsv" "${rcs[@]}" --output reports/v2/blob-closure.json

echo '== VINTF declarations vs servers'
# A HAL is dropped only together with its server (docs/vintf-audit.md section 7). Ground
# truth: HAL instance -> server executable on the running 049 vendor.
SERVERS=${SERVERS:-reports/vintf-audit/raw/servers.txt}
if [ -f "$SERVERS" ]; then
  python3 scripts/v2-check-vintf-servers.py --tree "$T" --stock "$W" --servers "$SERVERS" \
    --report reports/v2/vintf-servers.txt
else
  echo "SKIPPED: $SERVERS missing (collect it on the device, see docs/vintf-audit.md)"
fi
