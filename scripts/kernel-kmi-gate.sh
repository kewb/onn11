#!/usr/bin/env bash
# KMI gate for our own kernels after K1: a new build must keep every symbol the
# running kernel exports, with the same CRC and namespace, so the binary vendor
# modules keep loading. Unlike k1-gate1.sh it does not require identity with
# Google's build; config differences are listed for review instead.
#
# Usage: kernel-kmi-gate.sh <base dist dir> <new dist dir>
#   base  the dist dir of the kernel the vendor modules run on today (e.g. K1 dist-r3)
#   new   the candidate build
#
# PASS requires: every base symbol present in new with identical CRC and namespace,
# same KMI generation in the release string, same system_dlkm module set.
# Reported, not gating: added symbols, .config differences, release strings.
set -uo pipefail
BASE=${1:?base dist dir}; NEW=${2:?new dist dir}
for d in "$BASE" "$NEW"; do
  for f in Image vmlinux.symvers system_dlkm_staging_archive.tar.gz; do
    [ -s "$d/$f" ] || { echo "KMI GATE: FAIL ($d/$f missing)"; exit 1; }
  done
done
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
fail=0
check() { if [ "$1" = 0 ]; then echo "  PASS  $2"; else echo "  FAIL  $2"; fail=1; fi; }

# symvers columns: CRC  symbol  module  export-type  namespace
key() { awk -F'\t' '{print $2"\t"$1"\t"$5}' "$1" | sort; }
key "$BASE/vmlinux.symvers" > "$tmp/base"; key "$NEW/vmlinux.symvers" > "$tmp/new"
comm -23 "$tmp/base" "$tmp/new" > "$tmp/lost"
[ ! -s "$tmp/lost" ]
check $? "$(wc -l < "$tmp/base") base symbols kept with identical CRC/namespace"
if [ -s "$tmp/lost" ]; then
  echo "        changed or missing (first 20):"; head -20 "$tmp/lost" | sed 's/^/          /'
fi
added=$(comm -13 <(cut -f1 "$tmp/base" | sort -u) <(cut -f1 "$tmp/new" | sort -u) | wc -l)
echo "  info  $added symbols added"

rel() { strings "$1" | grep -m1 -oE '^Linux version [0-9][^ ]+' | sed 's/Linux version //'; }
rb=$(rel "$BASE/Image"); rn=$(rel "$NEW/Image")
kmi() { echo "$1" | grep -oE 'android[0-9]+-[0-9]+' ; }
[ -n "$rn" ] && [ "$(kmi "$rb")" = "$(kmi "$rn")" ]
check $? "KMI generation: $(kmi "$rn") (base $rb, new $rn)"

mods() { tar -tzf "$1" | grep '\.ko$' | sed 's#.*/##' | sort; }
diff <(mods "$BASE/system_dlkm_staging_archive.tar.gz") <(mods "$NEW/system_dlkm_staging_archive.tar.gz") > /dev/null
check $? "system_dlkm module set: $(mods "$NEW/system_dlkm_staging_archive.tar.gz" | tr '\n' ' ')"

EXTRACT_IKCONFIG=${EXTRACT_IKCONFIG:-$HOME/android/kernel/k1-16965219/src/common/scripts/extract-ikconfig}
cfg() { "$EXTRACT_IKCONFIG" "$1" | grep -E '^(CONFIG_|# CONFIG_)' | grep -v '^CONFIG_UNUSED_KSYMS_WHITELIST=' | sort; }
if cfg "$BASE/Image" > "$tmp/bc" && cfg "$NEW/Image" > "$tmp/nc"; then
  echo "  info  .config differences (- base, + new):"
  diff "$tmp/bc" "$tmp/nc" | grep -E '^[<>]' | sed 's/^</          -/; s/^>/          +/'
fi

if [ $fail = 0 ]; then echo "KMI GATE: PASS"; else echo "KMI GATE: FAIL"; fi
exit $fail
