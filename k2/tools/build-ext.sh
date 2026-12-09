#!/bin/bash
# Build an external (techpack) module tree against a built msm-kernel, the way
# device/qcom/common/dlkm does it: make -C <kernel> O=<out> M=<dir> modules.
# usage: build-ext.sh <kp root> <M dir, relative to kp root> [KEY=VAL ...]
# env:   EXTRA_SYMS="dir1 dir2"  (M dirs whose Module.symvers this build needs)
set -euo pipefail
KP=$(realpath "$1"); MD=$(realpath "$KP/$2"); shift 2
CLANG=${CLANG:-$HOME/android/kernel/k1-16965219/src/prebuilts/clang/host/linux-x86/clang-r450784e/bin}
BT=${BT:-$HOME/android/kernel/k1-16965219/src/prebuilts/build-tools/linux-x86/bin}
export PATH=$CLANG:$BT:$PATH
SYMS=""
for d in ${EXTRA_SYMS:-}; do
  f=$(realpath "$KP/$d")/Module.symvers
  [ -f "$f" ] || { echo "missing $f" >&2; exit 2; }
  SYMS="$SYMS $f"
done
make -C "$KP/msm-kernel" O="$KP/out" M="$MD" ARCH=arm64 LLVM=1 LLVM_IAS=1 \
  CROSS_COMPILE=aarch64-linux-gnu- HOSTCC=clang KBUILD_BUILD_USER=build KBUILD_BUILD_HOST=build \
  BOARD_PLATFORM=bengal KBUILD_EXTRA_SYMBOLS="${SYMS# }" -j"${J:-24}" "$@" modules
