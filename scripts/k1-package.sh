#!/usr/bin/env bash
# Package a K1 kernel for a boot test: the running boot image with only the kernel swapped.
#
#   k1-package.sh <K1 dist dir> <reference boot.img (the one on boot_b now)> <out dir>
#
# The reference keeps everything else: header v4 layout, the Magisk ramdisk, cmdline, and
# the AVB hash footer properties, including com.android.build.boot.security_patch. The
# procedure is proven first: repacking the reference with its own kernel must reproduce
# it byte for byte, or nothing is written. Output: boot_k1.img, system_dlkm_k1.img
# (signed in the same build as the kernel, required with MODULE_SIG_PROTECT),
# SHA256SUMS and PACKAGE.txt. Host-only: this script never talks to a device.
set -euo pipefail
DIST=${1:?K1 dist dir}; REF=${2:?reference boot.img}; OUT=${3:?out dir}
cd "$(dirname "$0")/.."
KSRC=${KSRC:-$HOME/android/kernel/k1-16965219/src}
AVBTOOL=${AVBTOOL:-$KSRC/prebuilts/kernel-build-tools/linux-x86/bin/avbtool}
MKBOOTIMG=$KSRC/tools/mkbootimg/mkbootimg.py
UNPACK=$KSRC/tools/mkbootimg/unpack_bootimg.py
export AVBTOOL

tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
info=$("$AVBTOOL" info_image --image "$REF")
part_size=$(echo "$info" | awk '/Image size:/{print $3; exit}')
salt=$(echo "$info" | awk '/Salt:/{print $2; exit}')
algo=$(echo "$info" | awk '/Hash Algorithm:/{print $3; exit}')
props=()
while IFS= read -r line; do props+=(--prop "$line"); done < <(echo "$info" | sed -n "s/^ *Prop: \(\S*\) -> '\(.*\)'$/\1:\2/p" | awk '!seen[$0]++')
echo "reference: $REF ($part_size bytes, ${#props[@]} footer args)"

# Strip the footer, unpack, and note the mkbootimg arguments.
cp "$REF" "$tmp/ref.img"
"$AVBTOOL" erase_footer --image "$tmp/ref.img"
python3 "$UNPACK" --boot_img "$tmp/ref.img" --out "$tmp/unpacked" --format=mkbootimg > "$tmp/args"

repack() {  # <kernel> <out>
  local args; args=$(sed "s#--kernel [^ ]*#--kernel $1#" "$tmp/args")
  eval python3 "$MKBOOTIMG" "$args" --output "$2"
  "$AVBTOOL" add_hash_footer --image "$2" --partition_name boot --partition_size "$part_size" \
    --hash_algorithm "$algo" --salt "$salt" "${props[@]}"
}

# 1. Prove the procedure on the reference itself.
repack "$tmp/unpacked/kernel" "$tmp/proof.img"
if ! cmp -s "$tmp/proof.img" "$REF"; then
  echo "error: repacking the reference with its own kernel does not reproduce it; refusing" >&2
  exit 1
fi
echo "proof: reference reproduced byte for byte"

# 2. Swap the kernel.
mkdir -p "$OUT"
repack "$DIST/Image" "$OUT/boot_k1.img"
cp "$DIST/system_dlkm.img" "$OUT/system_dlkm_k1.img"

# 3. Checks: only the kernel differs; SPL kept; modules signed by this kernel's key.
python3 "$UNPACK" --boot_img "$OUT/boot_k1.img" --out "$tmp/ours" > /dev/null 2>&1 || true
for f in ramdisk; do cmp -s "$tmp/unpacked/$f" "$tmp/ours/$f" || { echo "error: $f changed" >&2; exit 1; }; done
cmp -s "$tmp/ours/kernel" "$DIST/Image" || { echo "error: kernel in boot_k1.img is not the dist Image" >&2; exit 1; }
python3 scripts/v2-check-spl.py --boot-img "$OUT/boot_k1.img"
# Every system_dlkm module must be signed by a key the kernel trusts: with
# MODULE_SIG_PROTECT a module signed by any other key loses the protected symbols.
perl "$KSRC/common/scripts/extract-sys-certs.pl" -s "$DIST/System.map" "$DIST/vmlinux" "$tmp/certs.der" > /dev/null 2>&1
# modinfo sig_key is the signer certificate's serial number (PKCS#7 names the signer by
# issuer + serial), so compare with the serial, colon-separated like modinfo prints it.
kernel_ski=$(openssl x509 -inform der -in "$tmp/certs.der" -noout -serial | sed 's/^serial=//; s/../&:/g; s/:$//')
mkdir -p "$tmp/sd"
debugfs -R "rdump / $tmp/sd" "$OUT/system_dlkm_k1.img" > /dev/null 2>&1
nmods=0
while IFS= read -r ko; do
  nmods=$((nmods+1))
  ski=$(modinfo -F sig_key "$ko")
  [ "$ski" = "$kernel_ski" ] || { echo "error: $(basename "$ko") signed by $ski, kernel trusts $kernel_ski" >&2; exit 1; }
done < <(find "$tmp/sd" -name '*.ko')
[ "$nmods" -gt 0 ] || { echo "error: no modules found in system_dlkm_k1.img" >&2; exit 1; }
echo "system_dlkm: $nmods modules, all signed by the kernel's own key $kernel_ski"

release=$(strings "$DIST/Image" | grep -oE '^Linux version [0-9][^ ]+' | head -1 || true)
(cd "$OUT" && sha256sum boot_k1.img system_dlkm_k1.img > SHA256SUMS)
cat > "$OUT/PACKAGE.txt" <<TXT
K1 boot test package
kernel:     ${release#Linux version } (dist $DIST)
reference:  $REF  sha256 $(sha256sum < "$REF" | cut -d' ' -f1)
changed:    kernel only (ramdisk, header args, AVB props copied from the reference)
boot SPL:   $(echo "$info" | sed -n "s/^ *Prop: com.android.build.boot.security_patch -> '\(.*\)'$/\1/p" | head -1)
system_dlkm: from the same K1 build (zram.ko, zsmalloc.ko signed with this kernel's key)
TXT
cat "$OUT/PACKAGE.txt"; cat "$OUT/SHA256SUMS"
