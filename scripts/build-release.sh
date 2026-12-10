#!/usr/bin/env bash
# Build a fastboot package for the onn. 11 Tablet Pro ColorOS 17 port from a pinned input list.
# Host only: flashes nothing.
#
#   scripts/build-release.sh config/release/snapshot.list <package-name> [dest-dir]
#
# The list has one input per line: "flash <partition> <path> <sha256>" for a physical
# partition image, "super <partition> <path> <sha256>" for a logical partition inside super,
# "require <partition> - <sha256>" for a physical partition the package does not write but
# depends on (checked after boot), "note <text>" for a step the owner must confirm in
# flash.ps1 before anything is flashed. Paths are relative to the repo or absolute; $LINEAGE_OUT
# expands. Every input is hash-checked before use. super is built with plan-lp-metadata.py,
# the same builder as the super images flashed in v2-device-test attempts 5 and 6
# (10 GiB, slot _b, separate layout).
#
# Environment: WORK=<dir> for the raw super (default out/release/<name>);
# REUSE_SUPER=1 rewrites the text files of an existing package and keeps its super.sparse.img
# (its hash is checked against the old SHA256SUMS); ALLOW_DIRTY=1 builds from a dirty tree.
#
# Output (dest-dir, default /mnt/i/WSL/cos-release/<package-name>):
#   *.img, super.sparse.img   the images to flash
#   SHA256SUMS                hashes of the files in the package
#   MANIFEST.txt              every input, its source path and hash; the super layout
#   expected-device.sha256    what each partition must read back as on the tablet afterwards
#   flash.ps1                 owner-run flash script (Windows fastboot.exe), with guards
#   check-device.sh           read-only post-boot check (adb push + su -c sh)
# The raw super is built in out/release/ (sparse on disk) and removed once converted.
set -euo pipefail
cd "$(dirname "$0")/.."
LIST=${1:?usage: $0 <list> <package-name> [dest-dir]}
NAME=${2:?usage: $0 <list> <package-name> [dest-dir]}
DEST=${3:-/mnt/i/WSL/cos-release/$NAME}
LINEAGE_OUT=${LINEAGE_OUT:-$HOME/android/lineage/out/target/product/onn11TabletPro}
WORK=${WORK:-out/release/$NAME}
if [ -z "${ALLOW_DIRTY:-}" ] && [ -n "$(git status --porcelain)" ]; then
  echo "error: the tree has uncommitted changes; commit first so MANIFEST names the real source (or ALLOW_DIRTY=1)" >&2; exit 1
fi
if [ -n "${REUSE_SUPER:-}" ]; then
  [ -f "$DEST/super.sparse.img" ] && [ -f "$DEST/SHA256SUMS" ] && [ -f "$DEST/MANIFEST.txt" ] ||
    { echo "error: REUSE_SUPER needs an existing package in $DEST" >&2; exit 1; }
  old_super=$(awk '$2 == "super.sparse.img" {print $1}' "$DEST/SHA256SUMS")
  [ "$(sha256sum "$DEST/super.sparse.img" | cut -d' ' -f1)" = "$old_super" ] ||
    { echo "error: $DEST/super.sparse.img does not match its SHA256SUMS" >&2; exit 1; }
  raw_sha=$(sed -n 's/.*raw sha256 \([0-9a-f]*\).*/\1/p' "$DEST/MANIFEST.txt")
elif [ -e "$DEST" ]; then
  echo "error: $DEST exists; remove it or pick another name" >&2; exit 1
fi
mkdir -p "$WORK" "$DEST"
rm -f "$WORK/inputs.txt"

declare -a FLASH_PART FLASH_PATH FLASH_SHA SUPER_ARGS REQ_PART REQ_SHA
declare -A SUPER_SHA
echo "== checking inputs ($LIST)"
declare -a NOTES
while IFS= read -r line; do
  read -r kind part path sha <<< "$line"
  [[ -z "$kind" || "$kind" == \#* ]] && continue
  if [ "$kind" = note ]; then
    NOTES+=("${line#note }")
    echo "note $(sed 's/^ *//' <<< "${line#note }")" >> "$WORK/inputs.txt"
    continue
  fi
  if [ "$kind" = require ]; then
    REQ_PART+=("$part"); REQ_SHA+=("$sha")
    printf '  req %-6s %-15s %s (not written; checked after boot)\n' "" "$part" "${sha:0:16}"
    echo "require $part $sha (on the device, not written)" >> "$WORK/inputs.txt"
    continue
  fi
  path=${path/\$LINEAGE_OUT/$LINEAGE_OUT}
  path=${path/#\~/$HOME}
  [ -f "$path" ] || { echo "error: $part: $path is missing" >&2; exit 1; }
  got=$(sha256sum "$path" | cut -d' ' -f1)
  [ "$got" = "$sha" ] || { echo "error: $part: $path is $got, the list pins $sha" >&2; exit 1; }
  printf '  ok  %-6s %-15s %s\n' "$kind" "$part" "${sha:0:16}"
  case "$kind" in
    flash) FLASH_PART+=("$part"); FLASH_PATH+=("$path"); FLASH_SHA+=("$sha") ;;
    super) SUPER_ARGS+=(--image "$part=$path"); SUPER_SHA[$part]=$sha ;;
    *) echo "error: unknown kind $kind" >&2; exit 1 ;;
  esac
  echo "$kind $part $sha $path" >> "$WORK/inputs.txt"
done < "$LIST"

if [ -n "${REUSE_SUPER:-}" ]; then
  echo "== keeping the existing super.sparse.img (raw sha256 ${raw_sha:0:16})"
  python3 - "$DEST/super-layout.json" "${SUPER_ARGS[@]}" <<'EOF'
import json, sys
# the kept super must hold exactly the partitions this list pins
r = json.load(open(sys.argv[1]))['build']['verified']
want = {a.split('=', 1)[0] for a in sys.argv[2:] if a != '--image'}
have = set(r)
if want != have:
    sys.exit(f'error: the kept super holds {sorted(have)}, the list pins {sorted(want)}')
EOF
else
  echo "== building super (10 GiB, slot _b)"
  raw=$WORK/super.img
  rm -f "$raw" "$WORK/super.json"
  python3 scripts/plan-lp-metadata.py reports/physical-super-live-2/lpdump-all.txt reports/cos17-userspace-audit.json \
    --layout separate --size-gib 10 "${SUPER_ARGS[@]}" --build "$raw" --output "$WORK/super.json"
  python3 - "$WORK/super.json" "${#SUPER_SHA[@]}" <<'EOF'
import json, sys
r = json.load(open(sys.argv[1]))['build']
n = len(r['verified'])
print('partitions verified byte-for-byte in super:', n, 'metadata copies checked:', r['copies_checked'])
sys.exit(0 if n == int(sys.argv[2]) else 1)
EOF
  raw_sha=$(sha256sum "$raw" | cut -d' ' -f1)
  echo "== writing package to $DEST"
  img2simg "$raw" "$DEST/super.sparse.img"
  rm -f "$raw"
  cp "$WORK/super.json" "$DEST/super-layout.json"
fi
for i in "${!FLASH_PART[@]}"; do cp "${FLASH_PATH[$i]}" "$DEST/${FLASH_PART[$i]}.img"; done

{
  for i in "${!FLASH_PART[@]}"; do echo "${FLASH_SHA[$i]}  ${FLASH_PART[$i]}"; done
  for p in "${!SUPER_SHA[@]}"; do echo "${SUPER_SHA[$p]}  ${p}_b"; done
  for i in "${!REQ_PART[@]}"; do echo "${REQ_SHA[$i]}  ${REQ_PART[$i]}"; done
} | sort -k2 > "$DEST/expected-device.sha256"

{
  echo "Package:   $NAME"
  echo "Built:     $(date -u +%FT%TZ) from $(git rev-parse --short HEAD) ($(git rev-parse --abbrev-ref HEAD)), list $LIST"
  echo "Slot:      b only.  super: 10 GiB, raw sha256 $raw_sha"
  echo
  echo "Inputs (kind partition sha256 source):"
  sed 's/^/  /' "$WORK/inputs.txt"
} > "$DEST/MANIFEST.txt"

# shellcheck disable=SC2016
{
cat <<'EOF'
# Flash this package to slot b of the onn. 11 Tablet Pro (owner-run).
# Run from this folder in PowerShell:   powershell -ExecutionPolicy Bypass -File .\flash.ps1
# The tablet must be in bootloader fastboot (adb reboot bootloader, or power + volume down).
# Nothing is wiped: userdata and metadata are not touched.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$fb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\fastboot.exe"
if (-not (Test-Path $fb)) { $fb = (Get-Command fastboot.exe).Source }
function Get-Var($name, $missing) {
  $out = cmd /c "`"$fb`" getvar $name 2>&1"
  $line = $out | Where-Object { $_ -match "^${name}:" } | Select-Object -First 1
  if (-not $line) {
    if ($null -ne $missing) { return $missing }
    throw "fastboot getvar $name returned nothing: $out"
  }
  return ($line -replace "^${name}:\s*", '').Trim()
}
function Invoke-Fb([string[]]$fbArgs) {
  & cmd /c "`"$fb`" $($fbArgs -join ' ') 2>&1" | Write-Host
  if ($LASTEXITCODE -ne 0) { throw "fastboot $($fbArgs -join ' ') failed ($LASTEXITCODE)" }
}

Write-Host '== checking package files'
foreach ($l in Get-Content SHA256SUMS) {
  $want, $file = $l -split '\s+', 2
  $got = (Get-FileHash -Algorithm SHA256 $file).Hash.ToLower()
  if ($got -ne $want) { throw "$file is $got, SHA256SUMS says $want" }
  Write-Host "  ok  $file"
}

Write-Host '== checking the tablet'
$slot = Get-Var 'current-slot'; $unl = Get-Var 'unlocked'; $sz = Get-Var 'partition-size:super'
# fastbootd always answers is-userspace=yes; the bootloader may not know the variable
$usr = Get-Var 'is-userspace' 'no'; $snap = Get-Var 'snapshot-update-status'
Write-Host "  current-slot=$slot unlocked=$unl partition-size:super=$sz is-userspace=$usr snapshot-update-status=$snap"
if ($slot -ne 'b') { throw 'current slot is not b; this package is for slot b only' }
if ($unl -ne 'yes') { throw 'bootloader is not unlocked' }
if ($usr -ne 'no') { throw 'this is fastbootd; reboot to the bootloader (fastboot reboot bootloader) and run again' }
if ($snap -ne 'none') { throw "a snapshot update is pending ($snap); do not flash super over it" }
if ([Convert]::ToUInt64(($sz -replace '^0x',''), 16) -ne 10737418240) { throw 'super is not 10 GiB (needs the expanded GPT)' }

EOF
if [ ${#NOTES[@]} -gt 0 ]; then
  echo "Write-Host ''"
  echo "Write-Host '== before flashing, this package needs:'"
  for n in "${NOTES[@]}"; do
    n=$(sed "s/^ *//; s/'/''/g" <<< "$n")
    echo "Write-Host '  - $n'"
  done
  echo "if ((Read-Host 'Done? Type yes to flash') -ne 'yes') { throw 'stopped before flashing' }"
fi
for i in "${!FLASH_PART[@]}"; do
  echo "Invoke-Fb @('flash', '${FLASH_PART[$i]}', '${FLASH_PART[$i]}.img')"
done
cat <<'EOF'
Write-Host '== flashing super (about 4 minutes)'
Invoke-Fb @('flash', 'super', 'super.sparse.img')
Write-Host ''
Write-Host 'Done. fastboot reboot does not reach this tablet after a long flash:'
Write-Host 'choose START in the bootloader menu (volume keys, then power).'
Write-Host 'After boot: adb push check-device.sh expected-device.sha256 /data/local/tmp/'
Write-Host '            adb shell su -c "sh /data/local/tmp/check-device.sh"'
EOF
} > "$DEST/flash.ps1"

cat > "$DEST/check-device.sh" <<'EOF'
#!/system/bin/sh
# Read-only: compare every partition this package wrote, and every partition it depends on
# without writing (vbmeta, dtbo), with expected-device.sha256.
D=$(dirname "$0"); fail=0
while read -r want part; do
  dev=/dev/block/mapper/$part; [ -e "$dev" ] || dev=/dev/block/by-name/$part
  size=$(blockdev --getsize64 "$dev")
  got=$(sha256sum < "$dev" | cut -c1-64)
  if [ "$got" = "$want" ]; then echo "ok   $part"; else echo "DIFF $part ($got, size $size)"; fail=1; fi
done < "$D/expected-device.sha256"
echo "boot_completed=$(getprop sys.boot_completed) selinux=$(getenforce) slot=$(getprop ro.boot.slot_suffix) kernel=$(uname -r)"
exit $fail
EOF

( cd "$DEST" && sha256sum -- *.img | sed 's/ \*/  /' > SHA256SUMS )
echo "== done: $DEST"
cat "$DEST/SHA256SUMS"
