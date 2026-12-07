#!/usr/bin/env bash
# Build V2 targets in the Lineage 23.2 tree.
#
#   v2-build.sh [--extract] [m target ...]     (no target: only copy the tree and lunch)
#
# The device tree lives in this repo. The Android build does not follow directory
# symlinks when it looks for products and Android.bp files, so the tree (and the staged
# K1 kernel) is copied into $L/device/onn with rsync --delete on every run: edit it here,
# never in $L. --extract re-runs extract-files.py from the 049 trees into
# $L/vendor/onn/onn11TabletPro (blobs, never committed).
#
# Env: L = Lineage tree, VARIANT = lunch target, JOBS = build jobs. Host-only.
set -euo pipefail
ONN=$(cd "$(dirname "$0")/.." && pwd)
L=${L:-$HOME/android/lineage}
VARIANT=${VARIANT:-lineage_onn11TabletPro-bp4a-userdebug}
EXTRACT=0
if [ "${1:-}" = --extract ]; then EXTRACT=1; shift; fi

[ -f "$ONN/device/onn/onn11TabletPro-kernel/Image" ] || {
  echo "error: stage the kernel first: scripts/v2-stage-kernel.sh <K1 dist> device/onn/onn11TabletPro-kernel" >&2; exit 1; }

mkdir -p "$L/device/onn"
for d in onn11TabletPro onn11TabletPro-kernel; do
  if [ -L "$L/device/onn/$d" ]; then rm "$L/device/onn/$d"; fi
  rsync -a --delete --exclude __pycache__ "$ONN/device/onn/$d/" "$L/device/onn/$d/"
done

cd "$L"
if [ $EXTRACT = 1 ]; then
  (cd device/onn/onn11TabletPro && PYTHONPATH="$L/tools/extract-utils" \
     python3 extract-files.py "$ONN/work/stock-049-trees")
fi
[ -f vendor/onn/onn11TabletPro/onn11TabletPro-vendor.mk ] || {
  echo "error: no extracted blobs; run with --extract" >&2; exit 1; }

# No owner AVB key yet: module builds sign nothing, so point at a path that does not
# exist. Anything that signs (vbmeta, images) then fails at avbtool instead of falling
# back to another key. Set ONN11_AVB_KEY to the real key for image builds.
if [ -z "${ONN11_AVB_KEY:-}" ]; then
  # Soong's filesystem generator needs an existing file inside the tree at analysis time.
  # The placeholder (written into the build copy only) is text, not a key: avbtool
  # cannot sign with it, so any image build fails instead of using another key.
  export ONN11_AVB_KEY=device/onn/onn11TabletPro/AVB_KEY_NOT_SET.pem
  printf '%s\n' 'NOT A KEY. Placeholder written by scripts/v2-build.sh for module builds.' \
    'Set ONN11_AVB_KEY to the owner AVB key (RSA4096, kept outside the tree) to build images.' \
    > "$L/$ONN11_AVB_KEY"
  echo "note: ONN11_AVB_KEY unset; module builds only (signing will fail)"
else
  # The key lives outside both trees; Soong refuses key paths outside the source tree.
  # Stage a copy (mode 600) into the build copy of the device tree only. rsync --delete
  # above removes it on the next run, and it is never in this repo.
  [ -f "$ONN11_AVB_KEY" ] || { echo "error: ONN11_AVB_KEY=$ONN11_AVB_KEY: no such file" >&2; exit 1; }
  openssl rsa -in "$ONN11_AVB_KEY" -check -noout >/dev/null 2>&1 || {
    echo "error: ONN11_AVB_KEY is not a valid RSA private key" >&2; exit 1; }
  bits=$(openssl rsa -in "$ONN11_AVB_KEY" -text -noout 2>/dev/null | sed -n 's/.*Private-Key: (\([0-9]*\) bit.*/\1/p')
  [ "$bits" = 4096 ] || { echo "error: ONN11_AVB_KEY must be RSA4096 (got ${bits:-?})" >&2; exit 1; }
  install -m 600 "$ONN11_AVB_KEY" "$L/device/onn/onn11TabletPro/avb_key.pem"
  export ONN11_AVB_KEY=device/onn/onn11TabletPro/avb_key.pem
fi

set +u
source build/envsetup.sh >/dev/null
lunch "$VARIANT"
set -u
[ "${TARGET_PRODUCT:-}" = "${VARIANT%%-*}" ] || { echo "error: lunch $VARIANT failed" >&2; exit 1; }
[ $# -eq 0 ] && exit 0
m ${JOBS:+-j$JOBS} "$@"
