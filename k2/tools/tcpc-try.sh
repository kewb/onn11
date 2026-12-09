#!/bin/bash
# Build the TCPC trio from one candidate tree and count export CRC matches vs stock.
# usage: tcpc-try.sh <name> <git url> <branch> <path in repo>
set -u
n=$1 url=$2 br=$3 sub=$4
KP=$HOME/android/k2src/kp15900
C=$HOME/android/k2src/tcpc-cand/$n
S=$(dirname "$(realpath "$0")")
if [ ! -d "$C/src" ]; then
  mkdir -p "$C" && git clone -q --depth=1 --filter=blob:none --sparse -b "$br" "$url" "$C/repo" || exit 1
  (cd "$C/repo" && git sparse-checkout set --no-cone "/$sub/") || exit 1
  cp -a "$C/repo/$sub" "$C/src"
fi
D=$KP/vendor/onn/tcpc-$n
rm -rf "$D"; cp -a "$C/src" "$D"; rm -f "$D/Makefile" "$D/Kconfig"
cp "$KP/vendor/onn/tcpc/Kbuild" "$KP/vendor/onn/tcpc/onn_tcpc_config.h" "$D/"
python3 "$S/tcpc_onn_patch.py" "$D" >/dev/null 2>&1
grep -q "typec_role_new" "$D/inc/tcpci_core.h" && sed -i 's/^#ifdef OPLUS_FEATURE_CHG_BASIC$/#if 1 \/* OPLUS_FEATURE_CHG_BASIC *\//' "$D/inc/tcpci_core.h"
"$HOME/android/onn11/k2/tools/build-ext.sh" "$KP" "vendor/onn/tcpc-$n" > "$C/build.log" 2>&1
echo "== $n rc=$? $(grep -h -m1 -E 'TCPC_CORE_VERSION\s' "$D"/tcpci_core.c) $(grep -h -m1 RT1711H_DRV_VERSION "$D"/tcpc_rt1711h.c)"
grep -E "error" "$C/build.log" | sort -u | head -3
[ -f "$D/tcpc_class.ko" ] || exit 0
python3 - "$D/tcpc_class.ko" <<'EOF'
import json, os, sys, subprocess
sys.path.insert(0, os.path.expanduser("~/android/onn11/k2/tools"))
os.environ.setdefault("LLVM_NM", os.path.expanduser("~/android/kernel/k1-16965219/src/prebuilts/clang/host/linux-x86/clang-r450784e/bin/llvm-nm"))
import modspec
r = modspec.spec(sys.argv[1])
s = json.load(open(os.path.expanduser("~/android/onn11/k2/spec/tcpc_class.json")))
same = sum(1 for k, v in s["exports"].items() if r["exports"].get(k) == v)
miss = sum(1 for k in s["exports"] if k not in r["exports"])
fid = len(set(s["defined"]) & set(r["defined"])) / len(s["defined"])
print("   exports crc-equal %d / %d, missing %d, fidelity %.3f" % (same, len(s["exports"]), miss, fid))
EOF
