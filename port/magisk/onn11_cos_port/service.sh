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
(
  until [ "$(getprop sys.boot_completed)" = 1 ]; do sleep 2; done
  # the script's boot_completed stage (zram setup) runs after this; re-apply once it ends
  sleep 20
  until [ "$(getprop init.svc.init.oplus.nandswap.sh)" != running ]; do sleep 2; done
  mm_tune
) &
