#!/system/bin/sh
# bm-device.sh - on-device half of the onn11 benchmark (run as root).
#
# Usage: bm-device.sh OUTDIR [ITER] [SECTIONS]
#   ITER      cold-launch iterations per app (default 10; the first is warm-up)
#   SECTIONS  space-separated subset of: boot launch launch_dc frames retention
#             (default: all of them, in that order)
#
# App lists can be overridden with LAUNCH_APPS / RETAIN_APPS (package names).
# Missing packages are skipped and listed in OUTDIR/skipped.txt.
#
# Writes plain text and CSV only; bm-summary.py on the host parses them.
# Never records the device serial or account data.

OUT=$1
ITER=${2:-10}
SECTIONS=${3:-"boot launch launch_dc frames retention"}
[ -n "$OUT" ] || { echo "usage: $0 OUTDIR [ITER] [SECTIONS]" >&2; exit 2; }
[ "$(id -u)" = 0 ] || { echo "must run as root" >&2; exit 2; }

: "${LAUNCH_APPS:=com.android.settings com.oneplus.note andes.oplus.documentsreader com.oneplus.soundrecorder com.oplus.camera com.android.chrome}"
: "${RETAIN_APPS:=com.android.settings com.oneplus.note andes.oplus.documentsreader com.oneplus.soundrecorder com.oplus.camera com.android.chrome com.google.android.youtube com.google.android.apps.youtube.music com.google.android.apps.docs com.google.android.calendar com.coloros.translate}"
COOL_MC=${COOL_MC:-42000}     # wait until the hottest CPU zone is below this (millidegrees)
COOL_MAX=${COOL_MAX:-180}     # but no longer than this many seconds
BRIGHTNESS=${BRIGHTNESS:-400} # fixed manual brightness during the run

mkdir -p "$OUT" || exit 1
log() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$OUT/run.log"; }

# ---------------------------------------------------------------- helpers

resolve() { # pkg -> component, empty if none
	cmd package resolve-activity --brief "$1" 2>/dev/null | tail -1 | grep '/'
}

cpu_max_temp() {
	m=0
	for z in /sys/class/thermal/thermal_zone*; do
		case "$(cat $z/type 2>/dev/null)" in cpu*|cpuss*) ;; *) continue ;; esac
		t=$(cat $z/temp 2>/dev/null) || continue
		[ "$t" -gt "$m" ] 2>/dev/null && m=$t
	done
	echo $m
}

cooldown() { # label
	s=0
	while [ "$(cpu_max_temp)" -ge "$COOL_MC" ] && [ $s -lt "$COOL_MAX" ]; do
		sleep 5; s=$((s + 5))
	done
	echo "$1 waited=${s}s cpu_max=$(cpu_max_temp)" >> "$OUT/cooldown.txt"
}

temps() { # label -> thermal.txt
	{
		echo "== $1 $(date +%s)"
		for z in /sys/class/thermal/thermal_zone*; do echo "$(cat $z/type) $(cat $z/temp)"; done
	} >> "$OUT/thermal.txt" 2>/dev/null
}

mem_snapshot() { # label
	{
		echo "== $1 $(date +%s)"
		echo "-- meminfo"; cat /proc/meminfo
		echo "-- vmstat"; cat /proc/vmstat
		echo "-- zram_mm_stat"; cat /sys/block/zram0/mm_stat
		for f in memory cpu io; do
			[ -r /proc/pressure/$f ] && { echo "-- psi_$f"; cat /proc/pressure/$f; }
		done
	} >> "$OUT/mem.txt" 2>/dev/null
}

home() { input keyevent KEYCODE_HOME; sleep 1; }

screen_on() {
	input keyevent KEYCODE_WAKEUP
	sleep 1
	wm dismiss-keyguard >/dev/null 2>&1
	sleep 1
}

top_pkg() {
	dumpsys activity activities 2>/dev/null | grep -m1 'topResumedActivity' \
		| sed 's/.* u[0-9]* \([^/ ]*\)\/.*/\1/'
}

keyguard_up() { dumpsys window 2>/dev/null | grep -q 'isKeyguardShowing=true'; }

# am start -W output -> "state total wait"
am_launch() { # component [extra am flags...]
	c=$1; shift
	am start -W "$@" -n "$c" 2>&1 | awk '
		/LaunchState:/ {s=$2}
		/TotalTime:/   {t=$2}
		/WaitTime:/    {w=$2}
		END {printf "%s %s %s\n", (s==""?"NA":s), (t==""?"NA":t), (w==""?"NA":w)}'
}

# ------------------------------------------------------------ conditions

conditions() {
	f="$OUT/conditions.txt"
	{
		echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
		echo "kernel=$(uname -r)"
		echo "kernel_version=$(cat /proc/version)"
		for p in ro.build.display.id ro.build.fingerprint ro.vendor.build.fingerprint \
		         ro.vendor.build.id ro.vendor.build.date ro.board.api_level \
		         ro.boot.slot_suffix ro.boot.verifiedbootstate ro.build.version.security_patch \
		         ro.vendor.build.security_patch; do
			echo "$p=$(getprop $p)"
		done
		echo "uptime_s=$(cut -d' ' -f1 /proc/uptime)"
		echo "cmdline=$(cat /proc/cmdline | sed 's/androidboot\.serialno=[^ ]*//g')"
		dumpsys battery | awk -F': ' '/level|temperature|powered|status/ {gsub(/^ +/,"",$1); gsub(/ /,"_",$1); print "battery_" $1 "=" $2}'
		for p in /sys/devices/system/cpu/cpufreq/policy*; do
			n=${p##*/}
			echo "${n}_governor=$(cat $p/scaling_governor)"
			echo "${n}_min=$(cat $p/scaling_min_freq) ${n}_max=$(cat $p/scaling_max_freq)"
		done
		echo "lru_gen=$(cat /sys/kernel/mm/lru_gen/enabled 2>/dev/null)"
		echo "lru_gen_min_ttl_ms=$(cat /sys/kernel/mm/lru_gen/min_ttl_ms 2>/dev/null)"
		for k in swappiness watermark_scale_factor watermark_boost_factor min_free_kbytes \
		         extra_free_kbytes page-cluster dirty_ratio dirty_background_ratio vfs_cache_pressure; do
			[ -r /proc/sys/vm/$k ] && echo "vm_$k=$(cat /proc/sys/vm/$k)"
		done
		echo "zram_algo=$(cat /sys/block/zram0/comp_algorithm)"
		echo "zram_disksize=$(cat /sys/block/zram0/disksize)"
		echo "zram_max_comp_streams=$(cat /sys/block/zram0/max_comp_streams 2>/dev/null)"
		echo "psi=$( [ -d /proc/pressure ] && echo yes || echo no)"
		echo "modules=$(wc -l < /proc/modules)"
		echo "display_refresh=$(dumpsys display | grep -m1 -o 'renderFrameRate [0-9.]*')"
		echo "window_animation_scale=$(settings get global window_animation_scale)"
		echo "transition_animation_scale=$(settings get global transition_animation_scale)"
		echo "animator_duration_scale=$(settings get global animator_duration_scale)"
		echo "wifi_on=$(settings get global wifi_on)"
		echo "bluetooth_on=$(settings get global bluetooth_on)"
		echo "magisk_modules=$(ls /data/adb/modules 2>/dev/null | tr '\n' ' ')"
		echo "iter=$ITER"
		echo "sections=$SECTIONS"
		echo "launch_apps=$LAUNCH_APPS"
		echo "retain_apps=$RETAIN_APPS"
	} > "$f"
	cp /proc/config.gz "$OUT/config.gz" 2>/dev/null
}

# ----------------------------------------------------------------- setup

ORIG_BRIGHT_MODE=$(settings get system screen_brightness_mode)
ORIG_BRIGHT=$(settings get system screen_brightness)
ORIG_TIMEOUT=$(settings get system screen_off_timeout)
restore() {
	settings put system screen_brightness_mode "$ORIG_BRIGHT_MODE"
	settings put system screen_brightness "$ORIG_BRIGHT"
	settings put system screen_off_timeout "$ORIG_TIMEOUT"
	svc power stayon false
	chmod -R a+rX "$OUT"
}
trap restore EXIT INT TERM

svc power stayon true
settings put system screen_off_timeout 1800000
settings put system screen_brightness_mode 0
settings put system screen_brightness "$BRIGHTNESS"
screen_on
if keyguard_up; then
	log "ERROR: keyguard still showing after dismiss (secure lock?). Unlock the tablet and rerun."
	exit 3
fi

conditions
temps start
mem_snapshot start
log "start sections=[$SECTIONS] iter=$ITER"

# resolve app lists once
: > "$OUT/skipped.txt"
LAUNCH=""
for p in $LAUNCH_APPS; do c=$(resolve $p); if [ -n "$c" ]; then LAUNCH="$LAUNCH $c"; else echo "launch $p" >> "$OUT/skipped.txt"; fi; done
RETAIN=""
for p in $RETAIN_APPS; do c=$(resolve $p); if [ -n "$c" ]; then RETAIN="$RETAIN $c"; else echo "retain $p" >> "$OUT/skipped.txt"; fi; done

# ---------------------------------------------------------------- boot

sec_boot() {
	log "boot"
	{
		getprop | grep -E '^\[ro\.boottime\.'
		echo "-- boot_progress"
		logcat -b events -d 2>/dev/null | grep -E 'boot_progress_|sf_stop_bootanim|wm_boot_animation_done'
		echo "-- uptime_at_capture=$(cut -d' ' -f1 /proc/uptime)"
		echo "-- dmesg_boot_completed"
		dmesg 2>/dev/null | grep -m3 -E 'sys.boot_completed|Boot is finished'
	} > "$OUT/boot.txt"
}

# --------------------------------------------------------- cold launches

# process-cold: am start -S (force-stop first), page cache kept
sec_launch() { # name dropcaches iters
	name=$1; dc=$2; n=$3
	log "$name x$n"
	f="$OUT/$name.csv"
	echo "app,iter,state,total_ms,wait_ms,cpu_max_mc" > "$f"
	for c in $LAUNCH; do
		cooldown "$name $c"
		i=1
		while [ $i -le $n ]; do
			home
			am force-stop "${c%%/*}"
			if [ "$dc" = 1 ]; then sync; echo 3 > /proc/sys/vm/drop_caches; sleep 2; fi
			sleep 2
			r=$(am_launch "$c" -S)
			set -- $r
			echo "${c%%/*},$i,$1,$2,$3,$(cpu_max_temp)" >> "$f"
			sleep 3
			i=$((i + 1))
		done
		am force-stop "${c%%/*}"
		home
	done
	temps "after_$name"
}

# ----------------------------------------------------------- frame timing

scroll() { # count
	k=0
	while [ $k -lt $1 ]; do
		input swipe 640 1500 640 450 250; sleep 0.6
		input swipe 640 450 640 1500 250; sleep 0.6
		k=$((k + 1))
	done
}

sec_frames() {
	log "frames"
	reps=3
	r=1
	while [ $r -le $reps ]; do
		cooldown "frames $r"
		# Settings: list scrolling
		home
		am_launch com.android.settings/.Settings -S > /dev/null
		sleep 3
		# ColorOS hosts the Settings home in another package; measure what is on screen
		sp=$(top_pkg)
		echo "settings_surface_pkg=$sp" >> "$OUT/conditions.txt"
		dumpsys gfxinfo "$sp" reset > /dev/null
		scroll 8
		dumpsys gfxinfo "$sp" > "$OUT/frames_settings_$r.txt"
		am force-stop com.android.settings
		am force-stop "$sp"

		# Launcher: page swipes and app drawer open/close
		home; sleep 2
		dumpsys gfxinfo com.android.launcher reset > /dev/null
		k=0
		while [ $k -lt 6 ]; do
			input swipe 1100 900 180 900 200; sleep 0.8
			input swipe 180 900 1100 900 200; sleep 0.8
			input swipe 640 1750 640 500 250; sleep 1.2
			input keyevent KEYCODE_BACK; sleep 1
			k=$((k + 1))
		done
		dumpsys gfxinfo com.android.launcher > "$OUT/frames_launcher_$r.txt"

		# System UI: notification shade pull/close
		dumpsys gfxinfo com.android.systemui reset > /dev/null
		k=0
		while [ $k -lt 6 ]; do
			input swipe 640 5 640 1300 250; sleep 1
			input swipe 640 1300 640 5 250; sleep 1
			k=$((k + 1))
		done
		dumpsys gfxinfo com.android.systemui > "$OUT/frames_systemui_$r.txt"
		r=$((r + 1))
	done
	home
	temps after_frames
}

# ----------------------------------------------- retention under pressure

sec_retention() {
	log "retention"
	rounds=3
	for c in $RETAIN; do am force-stop "${c%%/*}"; done
	home; sleep 5
	cooldown retention
	logcat -b events -c 2>/dev/null
	logcat -b main -c 2>/dev/null
	mem_snapshot retention_before
	f="$OUT/retention.csv"
	echo "round,app,state,total_ms,wait_ms,memavail_kb" > "$f"
	r=1
	while [ $r -le $rounds ]; do
		for c in $RETAIN; do
			res=$(am_launch "$c")
			set -- $res
			ma=$(awk '/MemAvailable/ {print $2}' /proc/meminfo)
			echo "$r,${c%%/*},$1,$2,$3,$ma" >> "$f"
			sleep 4
			home
		done
		r=$((r + 1))
	done
	mem_snapshot retention_after
	logcat -b events -d 2>/dev/null | grep -E 'am_kill|am_proc_died|am_low_memory|kill_one_process' > "$OUT/retention_kills.txt"
	logcat -b main -d -s lowmemorykiller lmkd 2>/dev/null > "$OUT/retention_lmkd.txt"
	for c in $RETAIN; do am force-stop "${c%%/*}"; done
	home
	temps after_retention
}

for s in $SECTIONS; do
	case $s in
		boot) sec_boot ;;
		launch) sec_launch launch 0 "$ITER" ;;
		launch_dc) sec_launch launch_dc 1 $(( (ITER + 1) / 2 + 1 )) ;;
		frames) sec_frames ;;
		retention) sec_retention ;;
		*) log "unknown section $s" ;;
	esac
done

mem_snapshot end
temps end
log "done"
