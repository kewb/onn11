#!/usr/bin/env bash
# Build onn11compat.jar from spec.json and src/ (host only).
#
#   port/compat/build.sh [output.jar]      default: out/compat/onn11compat.jar
#
# 1. gen_compat.py regenerates src/onn11/Compat.java from spec.json; the build stops if the
#    result differs from the committed file (commit the regenerated file first).
# 2. javac --release 8 against the android.os stubs in stubs/ (stubs are not packaged).
# 3. dx 10 (tools/dx-deb) with --min-sdk-version 26: DEX 038, no lambdas (dx 10 cannot
#    link invoke-custom here).
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=${1:-out/compat/onn11compat.jar}
DX=tools/dx-deb/root/usr/share/java/com.android.dx-10.0.0.jar
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT

python3 port/compat/gen_compat.py port/compat/spec.json "$T/Compat.java" > /dev/null
diff -q "$T/Compat.java" port/compat/src/onn11/Compat.java > /dev/null ||
  { echo "error: src/onn11/Compat.java is not what gen_compat.py makes from spec.json" >&2; exit 1; }

mkdir "$T/cls"
javac --release 8 -Xlint:-options -d "$T/cls" -sourcepath port/compat/stubs port/compat/src/onn11/*.java
rm -rf "$T/cls/android"
mkdir -p "$(dirname "$OUT")"
java -cp "$DX" com.android.dx.command.Main --dex --min-sdk-version=26 --output="$T/onn11compat.jar" "$T/cls"
cp "$T/onn11compat.jar" "$OUT"
echo "$(unzip -p "$OUT" classes.dex | sha256sum | cut -d' ' -f1)  classes.dex in $OUT"
