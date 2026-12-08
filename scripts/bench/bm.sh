#!/usr/bin/env bash
# bm.sh - run the onn11 benchmark on the tablet and pull the results.
#
# Usage: scripts/bench/bm.sh [options]
#   -l LABEL     run label, e.g. k1-baseline (default: bench)
#   -r RUNS      repeat the whole benchmark RUNS times (default 1)
#   -n ITER      cold-launch iterations per app (default 10)
#   -s "SECS"    sections (default: boot launch launch_dc frames retention)
#   -b           reboot before every run, then wait for boot_completed and settle
#   -w SECONDS   settle time after boot (default 300)
# LAUNCH_APPS / RETAIN_APPS (package lists) are passed to the device script.
#
# Results: reports/bench/LABEL/<UTC timestamp>/ (reports/ is not committed),
# then scripts/bench/bm-summary.py writes summary.json next to them.
# Needs a rooted device (su). ADB: $ADB, else adb on PATH, else the Windows
# platform-tools adb.exe from WSL.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)

label=bench runs=1 iter=10 sections="boot launch launch_dc frames retention" reboot=0 settle=300
while getopts "l:r:n:s:bw:" o; do
	case $o in
		l) label=$OPTARG ;; r) runs=$OPTARG ;; n) iter=$OPTARG ;;
		s) sections=$OPTARG ;; b) reboot=1 ;; w) settle=$OPTARG ;;
		*) sed -n '2,16p' "$0"; exit 2 ;;
	esac
done

find_adb() {
	if [[ -n ${ADB:-} ]]; then echo "$ADB"; return; fi
	# Under WSL the USB device belongs to Windows, so prefer its adb.exe.
	if command -v cmd.exe >/dev/null 2>&1; then
		local la p
		la=$(cmd.exe /c 'echo %LOCALAPPDATA%' 2>/dev/null | tr -d '\r')
		p="$(wslpath -u "$la")/Android/Sdk/platform-tools/adb.exe"
		[[ -x $p ]] && { echo "$p"; return; }
	fi
	if command -v adb >/dev/null 2>&1; then command -v adb; return; fi
	echo "adb not found; set ADB=" >&2; exit 2
}
ADB=$(find_adb)
win=0; [[ $ADB == *.exe ]] && win=1
hostpath() { if ((win)); then wslpath -w "$1"; else echo "$1"; fi; }

adbs() { "$ADB" shell "$@" | tr -d '\r'; }

[[ $("$ADB" get-state 2>/dev/null | tr -d '\r') == device ]] || { echo "no device" >&2; exit 2; }
[[ $(adbs su -c id) == uid=0* ]] || { echo "su not available" >&2; exit 2; }

wait_boot() {
	"$ADB" wait-for-device
	local t=0
	until [[ $(adbs getprop sys.boot_completed) == 1 ]]; do
		sleep 5; t=$((t + 5))
		((t < 600)) || { echo "boot_completed not reached in 600s" >&2; exit 3; }
	done
}

for ((k = 1; k <= runs; k++)); do
	ts=$(date -u +%Y%m%dT%H%M%SZ)
	out="$repo/reports/bench/$label/$ts"
	mkdir -p "$out"
	echo "== run $k/$runs -> ${out#"$repo"/}"
	if ((reboot)); then
		echo "rebooting"
		"$ADB" reboot
		sleep 20
		wait_boot
		echo "boot_completed; settling ${settle}s"
		sleep "$settle"
	fi
	dev=/data/local/tmp/bench/$ts
	"$ADB" push "$(hostpath "$here/bm-device.sh")" /data/local/tmp/bm-device.sh >/dev/null 2>&1
	envs=""
	[[ -n ${LAUNCH_APPS:-} ]] && envs+="LAUNCH_APPS='$LAUNCH_APPS' "
	[[ -n ${RETAIN_APPS:-} ]] && envs+="RETAIN_APPS='$RETAIN_APPS' "
	# adb shell joins its arguments unquoted, so hand the remote sh one string
	"$ADB" shell "su -c \"$envs sh /data/local/tmp/bm-device.sh $dev $iter '$sections'\"" | tr -d '\r' \
		|| echo "device script exit $?" >&2
	"$ADB" pull "$dev/." "$(hostpath "$out")" >/dev/null 2>&1
	adbs su -c "rm -rf $dev"
	python3 "$here/bm-summary.py" summarize "$out"
done

python3 "$here/bm-summary.py" aggregate "$repo/reports/bench/$label"
