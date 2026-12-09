#!/system/bin/sh
# late_start: init has parsed the onn. vendor rc files before Magisk's overlays mount,
# so stop the 32-bit vendor services that cannot exec on the 64-bit-only ColorOS system
# (they would otherwise crash-loop forever).
# loc_sys_service (donor system_ext, QTI location) waitForService()s
# vendor.qti.gnss.ILocAidlGnss/default, which the onn. vendor does not provide (its
# declaration is commented out); it would poll servicemanager forever. Standard GNSS
# (android.hardware.gnss AIDL) is unaffected. Lost: QTI location extensions (izat).
for s in vendor.media.omx vendor.cas-hal-1-2 loc_sys_service; do
  stop "$s"
done

# No modem, SIM slot or eSIM on the onn. 11 Tablet Pro (Wi-Fi only). Stop the purely cellular
# vendor daemons: IMS (VoLTE/VoWiFi) and the modem AT-port bridge. Kept: rmt_storage,
# tftp_server, pd_mapper (the modem DSP also runs the Wi-Fi firmware on SM6225), ipacm
# (tethering offload), dpmd/netmgrd/cnd (also in the Wi-Fi data path).
for s in vendor.imsdaemon vendor.ims_rtp_daemon vendor.port-bridge; do
  stop "$s"
done

# Display defaults (settings db, so wait for boot). Real-time material blur is tuned for
# the Pad 4 GPU; on the Adreno 610 it roughly doubles launcher frame time (18 -> 9 ms
# median). Turned off once; the user can turn it back on in Settings.
(
  until [ "$(getprop sys.boot_completed)" = 1 ]; do sleep 2; done
  M=/data/adb/onn11_defaults_v1
  if [ ! -f $M ]; then
    settings put system system_material_blur_enable 0
    settings put system animationBlurrySwitch 0
    touch $M
  fi
) &

# Memory reclaim. init.oplus.nandswap.sh writes 0 to lru_gen/enabled at post-fs-data
# because OPLUS kernels reclaim through their own hybridswap engine; the onn. GKI kernel
# has no hybridswap, so that leaves the classic LRU. Multi-gen LRU (core only; this arm64
# kernel has no mm-walk) halves direct reclaim in the first minutes after boot (first
# launcher run at ~7 min uptime: jank 11.5% -> 8.4%, 99th pct 300 -> 69 ms; one run each).
# Once settled there is no measurable difference. min_ttl_ms stays 0 (no kernel OOM kills;
# lmkd decides). watermark_scale_factor 32 -> 100 starts kswapd earlier (not measured alone).
mm_tune() {
  echo y > /sys/kernel/mm/lru_gen/enabled
  echo 100 > /proc/sys/vm/watermark_scale_factor
}
mm_tune

# zram: lz4 instead of lzo-rle. Both reach a similar ratio on app memory (3.7x measured with
# lzo-rle), lz4 decompresses faster, so swapped-out apps come back sooner. The algorithm can
# only change on an empty device, so redo the swap right after the boot scripts set it up,
# while it holds almost nothing. Keeps their size and priority.
zram_lz4() {
  z=/sys/block/zram0
  grep -q '\[lz4\]' $z/comp_algorithm &&
    { [ ! -e $z/recomp_algorithm ] || grep -q '\[zstd\]' $z/recomp_algorithm; } && return
  grep -q zram0 /proc/swaps || return
  size=$(cat $z/disksize)
  # Magisk runs this under BusyBox ash, whose swapon applet does not take -p after the
  # device; call the system tools, options first.
  /system/bin/swapoff /dev/block/zram0 || return
  echo 1 > $z/reset
  echo lz4 > $z/comp_algorithm || echo lzo-rle > $z/comp_algorithm
  # K1.2+ kernels: zstd as the secondary algorithm for recompressing idle pages
  # (zram_recompress below). Must be set before disksize.
  [ -e $z/recomp_algorithm ] && echo "algo=zstd priority=1" > $z/recomp_algorithm
  echo "$size" > $z/disksize
  /system/bin/mkswap /dev/block/zram0 > /dev/null
  /system/bin/swapon -p 32758 /dev/block/zram0
  grep -q zram0 /proc/swaps || log -t onn11 "zram_lz4: swap did not come back on"
}

# Late tuning, written after the vendor post_boot script, which resets these:
# - swappiness 100 -> 150: file-cache refaults outnumbered anon ones about 7:1 (555k vs 82k)
#   while switching 4 apps, so reclaim was dropping page cache apps still needed instead of
#   compressing idle anon pages into zram.
# - I/O scheduler bfq -> mq-deadline, read-ahead 512 -> 128 KB on the UFS LUNs. bfq costs CPU
#   per request on fast flash, and 512 KB read-ahead wastes RAM on a 4 GB device. Background
#   I/O stays deprioritized: init.rc sets blkio.prio.class, which mq-deadline honors.
#
# - uclamp latency_sensitive for top-app, foreground and systemui: the AOSP/Pixel hint that
#   makes the scheduler prefer an idle CPU for these tasks over packing them. ColorOS gets
#   this from OPLUS kernel UX hooks that GKI does not have. Launcher swipes: janky frames
#   11.0/10.9% -> 9.3/9.9% (two runs each).
late_tune() {
  for g in top-app foreground systemui; do
    echo 1 > /dev/cpuctl/$g/cpu.uclamp.latency_sensitive
  done
  echo 150 > /proc/sys/vm/swappiness
  for b in /sys/block/sd?; do
    echo mq-deadline > $b/queue/scheduler
    echo 128 > $b/queue/read_ahead_kb
  done
}
# Idle-page recompression (K1.2+ kernels): every 30 minutes, recompress with zstd the zram
# pages nobody touched since the previous pass, then mark everything idle again. Hot pages
# stay lz4 (fast swap-in); cold ones shrink. Each page is recompressed at most once; the
# kernel keeps the lz4 copy when zstd does not save a size class.
zram_recompress() {
  z=/sys/block/zram0
  [ -e $z/recompress ] && grep -q '\[zstd\]' $z/recomp_algorithm || return
  echo all > $z/idle
  while sleep 1800; do
    # the kernel does the work in the writing task, so write from a low-priority one
    nice -n 19 /system/bin/sh -c "echo type=idle > $z/recompress"
    echo all > $z/idle
  done
}

(
  until [ "$(getprop sys.boot_completed)" = 1 ]; do sleep 2; done
  # the script's boot_completed stage (zram setup) runs after this; re-apply once it ends
  sleep 20
  until [ "$(getprop init.svc.init.oplus.nandswap.sh)" != running ]; do sleep 2; done
  until [ "$(getprop vendor.post_boot.parsed)" = 1 ]; do sleep 2; done
  mm_tune
  zram_lz4
  late_tune
  zram_recompress
) &

# Touch: the FocalTech FT8206 (fts_ts) drops to a ~30 Hz monitor scan when no finger is on the
# screen: reg 0x86=01 (monitor mode on), 0x87=05 (after 5 s), 0x89=0x21 (~33 ms idle period);
# active scan is 0x88=06 (6 ms, measured 167 Hz while swiping). The first touch after a pause
# can wait up to ~33 ms just to be seen. 0x86=00 keeps the IC in active scan while the screen
# is on (it still sleeps with the panel). The driver re-initialises the IC on resume and on
# ESD recovery, which restores 01, so check every few seconds while the backlight is on.
# Applied without a before/after measurement. Cost: touch IC idle power with the screen on.
# fts_rw_reg (FocalTech V4.1 driver): "86" selects a register to read ("Read 86: xx"),
# "8600" writes 00 to 0x86. Not "86 00": 5+ characters go to the driver's multi-byte
# command parser, which does not write 0x86.
touch_active() {
  R=/sys/bus/spi/devices/spi0.0/fts_rw_reg
  B=/sys/class/backlight/panel0-backlight/brightness
  [ -w $R ] || return
  fails=0
  while :; do
    if [ "$(cat $B 2>/dev/null)" != 0 ]; then
      echo 86 > $R 2>/dev/null
      if ! grep -q '86: 00' $R 2>/dev/null; then
        echo 8600 > $R 2>/dev/null
        echo 86 > $R 2>/dev/null
        if grep -q '86: 00' $R 2>/dev/null; then
          fails=0
        else
          fails=$((fails + 1))
          [ $fails = 3 ] && log -t onn11 "touch_active: fts reg 0x86 does not stay at 00; giving up"
          [ $fails -ge 3 ] && return
        fi
      fi
    fi
    sleep 5
  done
}
(
  until [ "$(getprop sys.boot_completed)" = 1 ]; do sleep 2; done
  touch_active
) &
