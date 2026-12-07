#!/usr/bin/env bash
# K1 Gate 1: compare our ACK build against Google's GKI build of the same manifest.
#
# Usage: k1-gate1.sh <our dist dir> <google ref dir> <google Image> <google System.map> [work dir]
#   google ref dir    holds vmlinux.symvers, abi_symbollist, system_dlkm_staging_archive.tar.gz
#                     (ci.android.com artifacts of the same build number)
#   google Image      uncompressed Image unpacked from Google's boot image
#
# PASS requires: identical symbol/CRC/namespace set, identical abi_symbollist symbol
# set, identical .config (ignoring the build-path-only CONFIG_UNUSED_KSYMS_WHITELIST),
# identical release string, identical .text/CFI layout, identical system_dlkm module set, identical IKHEADERS archive.
# Reported but not gating: whole-Image byte identity (module signing key, build paths in
# __FILE__ strings and the IKHEADERS whitelist path differ by design).
set -uo pipefail
DIST=${1:?our dist dir}; REF=${2:?google ref dir}; GIMG=${3:?google Image}; GMAP=${4:?google System.map}
for f in Image System.map vmlinux.symvers abi_symbollist system_dlkm_staging_archive.tar.gz; do
  [ -s "$DIST/$f" ] || { echo "GATE 1: FAIL ($DIST/$f missing: build incomplete)"; exit 1; }
done
OUT=${5:-$(mktemp -d)}
mkdir -p "$OUT"
EXTRACT_IKCONFIG=${EXTRACT_IKCONFIG:-$(dirname "$DIST")/../src/common/scripts/extract-ikconfig}
fail=0
check() { if [ "$1" = 0 ]; then echo "  PASS  $2"; else echo "  FAIL  $2"; fail=1; fi; }

norm_symvers() { awk -F'\t' '{print $2"\t"$1"\t"$4"\t"$5}' "$1" | sort; }
norm_symvers "$REF/vmlinux.symvers" > "$OUT/ref.symvers"
norm_symvers "$DIST/vmlinux.symvers" > "$OUT/our.symvers"
cmp -s "$OUT/ref.symvers" "$OUT/our.symvers"
check $? "vmlinux.symvers: $(wc -l < "$OUT/our.symvers") symbols, CRCs, namespaces (ref $(wc -l < "$OUT/ref.symvers"))"

syms() { grep -E '^\s+[A-Za-z_]' "$1" | awk '{print $1}' | sort -u; }
syms "$REF/abi_symbollist" > "$OUT/ref.syms"; syms "$DIST/abi_symbollist" > "$OUT/our.syms"
cmp -s "$OUT/ref.syms" "$OUT/our.syms"
check $? "abi_symbollist symbol set: $(wc -l < "$OUT/our.syms") symbols"

cfg() { "$EXTRACT_IKCONFIG" "$1" | grep -E '^(CONFIG_|# CONFIG_)' | grep -v '^CONFIG_UNUSED_KSYMS_WHITELIST=' | sort; }
cfg "$GIMG" > "$OUT/google.cfg"; cfg "$DIST/Image" > "$OUT/our.cfg"
[ -s "$OUT/our.cfg" ] && cmp -s "$OUT/google.cfg" "$OUT/our.cfg"
check $? "embedded .config ($(wc -l < "$OUT/our.cfg") lines)"

rel() { strings "$1" | grep -m1 -oE '^Linux version [0-9][^ ]+' ; }
g=$(rel "$GIMG"); o=$(rel "$DIST/Image")
[ -n "$o" ] && [ "$g" = "$o" ]
check $? "release string: ${o#Linux version } (google ${g#Linux version })"

sec() { grep -E " (_stext|__cfi_jt_start|__cfi_jt_end|_etext|__start_rodata)$" "$1" | awk '{print $3"="$1}'; }
diff <(sec "$GMAP") <(sec "$DIST/System.map") > /dev/null
check $? ".text and CFI jump table layout ($(sec "$DIST/System.map" | tr '\n' ' '))"

mods() { tar -tzf "$1" | grep '\.ko$' | sed 's#.*/##' | sort; }
diff <(mods "$REF/system_dlkm_staging_archive.tar.gz") <(mods "$DIST/system_dlkm_staging_archive.tar.gz") > /dev/null
check $? "system_dlkm module set: $(mods "$DIST/system_dlkm_staging_archive.tar.gz" | tr '\n' ' ')"

# IKHEADERS (/sys/kernel/kheaders.tar.xz): a sandboxed Kleaf build stores the headers as
# absolute symlinks into the build machine (fixed by kernel/k1-patches/0001). Extract the
# archive from both Images and require the same files with the same content, except the
# build-path-only CONFIG_UNUSED_KSYMS_WHITELIST line in autoconf.h.
kh_extract() {  # <Image> <System.map> <dir>
  python3 - "$1" "$2" "$3/kh.tar.xz" <<'PY'
import sys
img, mp, out = sys.argv[1:]
s = {}
for line in open(mp):
    a, _, n = line.split()[:3]
    s[n] = int(a, 16)
d = open(img, 'rb').read()
open(out, 'wb').write(d[s['kernel_headers_data'] - s['_text']:s['kernel_headers_data_end'] - s['_text']])
PY
  mkdir -p "$3/x" && tar -xJf "$3/kh.tar.xz" -C "$3/x"
}
kh_sums() {
  (cd "$1/x" && find . \( -type f -o -type l \) | LC_ALL=C sort | while read -r f; do
     if [ -L "$f" ]; then echo "link $(readlink "$f")  $f"
     else echo "$(grep -v 'CONFIG_UNUSED_KSYMS_WHITELIST' "$f" | sha256sum | cut -c1-64)  $f"; fi
   done)
}
rm -rf "$OUT/kh-g" "$OUT/kh-o"; mkdir -p "$OUT/kh-g" "$OUT/kh-o"
kh_extract "$GIMG" "$GMAP" "$OUT/kh-g" && kh_extract "$DIST/Image" "$DIST/System.map" "$OUT/kh-o"
kh_sums "$OUT/kh-g" > "$OUT/kh-g.sums"; kh_sums "$OUT/kh-o" > "$OUT/kh-o.sums"
abs_links=$(grep -c '^link /' "$OUT/kh-o.sums" || true)
[ "$abs_links" = 0 ] && [ -s "$OUT/kh-o.sums" ] && cmp -s "$OUT/kh-g.sums" "$OUT/kh-o.sums"
check $? "IKHEADERS: $(wc -l < "$OUT/kh-o.sums") entries identical to Google's ($abs_links absolute symlinks)"

echo "  info  Image bytes: google $(stat -c %s "$GIMG"), ours $(stat -c %s "$DIST/Image"); identical: $(cmp -s "$GIMG" "$DIST/Image" && echo yes || echo no)"
# __FILE__ strings carry each builder's absolute source path (Google's: /mnt/disks/build-disk/...)
echo "  info  __FILE__ build paths: ours $(strings "$DIST/Image" | grep -c "^$HOME/" || true) under \$HOME (Google's Image carries its own builder path the same way)"

echo
if [ $fail = 0 ]; then echo "GATE 1: PASS"; else echo "GATE 1: FAIL (details in $OUT)"; fi
exit $fail
