#!/bin/bash
# Gate every .ko under the given dirs whose file name matches a stock module.
# usage: gate-tree.sh <json out> <dir>...
set -u
K2=$(dirname "$(dirname "$(realpath "$0")")")
export LLVM_NM=${LLVM_NM:-$HOME/android/kernel/k1-16965219/src/prebuilts/clang/host/linux-x86/clang-r450784e/bin/llvm-nm}
out=$1; shift
L=$(find "$@" -name "*.ko" | while read -r f; do [ -f "$K2/spec/$(basename "$f" .ko).json" ] && echo "$f"; done)
python3 "$K2/tools/swapgate.py" --spec "$K2/spec" --k1 "${K1_DIST:-$HOME/android/kernel/k1-16965219/out/dist}" --json "$out" $L
