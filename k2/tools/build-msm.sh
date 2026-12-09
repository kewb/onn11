#!/bin/bash
# Build msm-kernel vendor modules the way build.config.msm.bengal (VARIANT=gki) does:
# gki_defconfig + arch/arm64/configs/vendor/bengal_GKI.config, Clang r450784e.
# usage: build-msm.sh <msm-kernel dir> <out dir> [jobs]
set -euo pipefail
SRC=$(realpath "$1"); OUT=$(realpath -m "$2"); J=${3:-30}
# optional extra fragment applied after the vendor one (absolute path)
DELTA=${DELTA:-$(dirname "$(dirname "$(realpath "$0")")")/config/onn-delta.config}
CLANG=${CLANG:-$HOME/android/kernel/k1-16965219/src/prebuilts/clang/host/linux-x86/clang-r450784e/bin}
BT=${BT:-$HOME/android/kernel/k1-16965219/src/prebuilts/build-tools/linux-x86/bin}
export PATH=$CLANG:$BT:$PATH
M=(-C "$SRC" O="$OUT" ARCH=arm64 LLVM=1 LLVM_IAS=1 CROSS_COMPILE=aarch64-linux-gnu- \
   HOSTCC=clang HOSTCXX=clang++ KBUILD_BUILD_USER=build KBUILD_BUILD_HOST=build -j"$J")
mkdir -p "$OUT"
make "${M[@]}" gki_defconfig
(cd "$SRC" && KCONFIG_CONFIG="$OUT/.config" scripts/kconfig/merge_config.sh -m -r \
   "$OUT/.config" arch/arm64/configs/vendor/bengal_GKI.config ${DELTA:-})
make "${M[@]}" olddefconfig
# report fragment options that did not stick
grep -E '^CONFIG_|^# CONFIG_.* is not set' "$SRC/arch/arm64/configs/vendor/bengal_GKI.config" | while read -r l; do
  grep -qxF "$l" "$OUT/.config" || echo "FRAGMENT-NOT-APPLIED: $l"
done > "$OUT/fragment-drift.txt" || true
make "${M[@]}" Image modules
echo BUILD-DONE
