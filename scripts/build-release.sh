#!/usr/bin/env bash
# Build a fastboot package for the onn. 11 Tablet Pro ColorOS 17 port from a pinned input list.
# Host only: flashes nothing.
#
#   scripts/build-release.sh config/release/snapshot.list <package-name> [dest-dir]
#
# The list has one input per line: "flash <partition> <path> <sha256>" for a physical
# partition image, "super <partition> <path> <sha256>" for a logical partition inside super.
# Paths are relative to the repo or absolute; $LINEAGE_OUT expands. Every input is
# hash-checked before use. super is built with plan-lp-metadata.py, the same builder as the
# super images flashed in v2-device-test attempts 5 and 6 (10 GiB, slot _b, separate layout).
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
WORK=out/release/$NAME
[ -e "$DEST" ] && { echo "error: $DEST exists; remove it or pick another name" >&2; exit 1; }
mkdir -p "$WORK" "$DEST"

declare -a FLASH_PART FLASH_PATH FLASH_SHA SUPER_ARGS
declare -A SUPER_SHA
echo "== checking inputs ($LIST)"
while read -r kind part path sha; do
  [[ -z "$kind" || "$kind" == \#* ]] && continue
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
for i in "${!FLASH_PART[@]}"; do cp "${FLASH_PATH[$i]}" "$DEST/${FLASH_PART[$i]}.img"; done
cp "$WORK/super.json" "$DEST/super-layout.json"

{
  for i in "${!FLASH_PART[@]}"; do echo "${FLASH_SHA[$i]}  ${FLASH_PART[$i]}"; done
  for p in "${!SUPER_SHA[@]}"; do echo "${SUPER_SHA[$p]}  ${p}_b"; done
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
function Get-Var($name) {
  $out = cmd /c "`"$fb`" getvar $name 2>&1"
  $line = $out | Where-Object { $_ -match "^${name}:" } | Select-Object -First 1
  if (-not $line) { throw "fastboot getvar $name returned nothing: $out" }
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
Write-Host "  current-slot=$slot unlocked=$unl partition-size:super=$sz"
if ($slot -ne 'b') { throw 'current slot is not b; this package is for slot b only' }
if ($unl -ne 'yes') { throw 'bootloader is not unlocked' }
if ([Convert]::ToUInt64(($sz -replace '^0x',''), 16) -ne 10737418240) { throw 'super is not 10 GiB (needs the expanded GPT)' }

EOF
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
# Read-only: compare every partition this package wrote with expected-device.sha256.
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
