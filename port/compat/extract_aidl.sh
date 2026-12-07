#!/bin/bash
# extract_aidl.sh JAR DEX CLASS_PATH OUTPREFIX
#   CLASS_PATH like vendor/oplus/hardware/performance/IPerformance
# Writes OUTPREFIX-stub.txt and OUTPREFIX-iface.txt (dexdump -d sections) and prints the
# interface VERSION/HASH and transaction count.
set -e
cd "$(dirname "$0")/../.."
. tools/dexdump-deb/env.sh
DD="env LD_LIBRARY_PATH=$LIBS tools/dexdump-deb/root/usr/lib/android-sdk/build-tools/debian/dexdump"
JAR=$1; DEX=$2; CLS=$3; OUT=$4
mkdir -p work/dex
key=$(echo "$JAR-$DEX" | tr '/' '_')
[ -f "work/dex/$key.txt" ] || { unzip -p "$JAR" "$DEX" > "work/dex/$key.dex"; $DD -d "work/dex/$key.dex" > "work/dex/$key.txt" 2>/dev/null; }
T=work/dex/$key.txt
section() {
  s=$(grep -n "Class descriptor  : 'L$1;'" "$T" | head -1 | cut -d: -f1)
  [ -n "$s" ] || { echo "class L$1; not in $T" >&2; return 1; }
  e=$(awk -v s="$s" 'NR>s && /Class descriptor/ {print NR; exit}' "$T")
  sed -n "${s},${e:-\$}p" "$T"
}
section "$CLS\$Stub" > "$OUT-stub.txt"
section "$CLS" > "$OUT-iface.txt"
echo "$CLS from $JAR:$DEX: version=$(grep -A4 "name *: 'VERSION'" "$OUT-iface.txt" | grep -oE 'value *: *[0-9]+' | grep -oE '[0-9]+') hash=$(grep -A4 "name *: 'HASH'" "$OUT-iface.txt" | grep -oE '"[0-9a-f]+"') transactions=$(grep -c "name *: 'TRANSACTION_" "$OUT-stub.txt")"
