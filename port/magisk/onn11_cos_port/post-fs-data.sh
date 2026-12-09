#!/system/bin/sh
# Start the onn11 OPLUS-compat binder services (port/compat) as early as possible.
# They run in the background and register OPLUS AIDL instances backed by onn. sysfs.
MODDIR=${0%/*}
(
  CLASSPATH=$MODDIR/onn11compat.jar exec app_process /system/bin onn11.Compat
) > /dev/onn11compat.log 2>&1 &

# OPLUS kernel modules built from OPPO's SM6225 source against our kernel (port/oplus-kmod).
# ColorOS's framework hooks into /proc/oplus_scheduler when system_server starts, so they load
# here, before zygote. Loaded only on the exact kernel they were built for. Boot guard: the
# marker is cleared by service.sh at boot_completed; if a boot with the modules never got
# there, the next boot skips them (delete the marker to retry).
KMOD=$MODDIR/kmod
GUARD=/data/adb/onn11_kmod_booting
if [ -d $KMOD ] && [ -f $KMOD/release ] && [ "$(cat $KMOD/release)" = "$(uname -r)" ]; then
  if [ -f $GUARD ]; then
    log -t onn11 "kmod: previous boot with OPLUS modules did not complete; skipping them"
  else
    touch $GUARD
    for m in $(cat $KMOD/load); do
      insmod $KMOD/$m.ko || log -t onn11 "kmod: insmod $m failed"
    done
  fi
fi

# Hardware features the onn. tablet does not have. ColorOS reads /my_stock permissions after
# AOSP applies <unavailable-feature>, so mask them in the OPLUS file itself (before zygote).
# android.hardware.biometrics.face: no face HAL; FaceService would wait forever for the
# AOSP virtual face HAL (not shipped in the donor).
F=/my_stock/etc/permissions/com.oplus.android-features.xml
T=/dev/onn11-android-features.xml
if [ -f "$F" ]; then
  grep -v 'name="android.hardware.biometrics.face"' "$F" > "$T"
  chmod 0644 "$T"
  chcon u:object_r:system_file:s0 "$T"
  mount -o bind "$T" "$F"
fi

# Refresh rate: Settings "High" writes secure oplus_customize_screen_refresh_rate=1 on a
# panel whose top mode is 90 Hz. Column 1 of the donor table (written for 60/90/120 panels)
# is 60 Hz for 1844 of 2150 apps, so "High" ran most apps at 60 Hz. Give column 1 the
# high-mode value (column 4; 120 requests fall back to the 90 Hz max). Entries that are low
# in every mode (video, CTS: 2-2-2-2) keep 60 Hz.
F=/my_product/etc/refresh_rate_config.xml
T=/dev/onn11-refresh_rate_config.xml
if [ -f "$F" ]; then
  sed -E 's/rateId="([0-9]+)-([0-9]+)-([0-9]+)-([0-9]+)"/rateId="\1-\4-\3-\4"/g' "$F" > "$T"
  chmod 0644 "$T"
  chcon u:object_r:system_file:s0 "$T"
  mount -o bind "$T" "$F"
fi


# Vendor seccomp policies written for an older bionic: the Android 17 runtime calls gettid
# at start-up, which these minijail policies do not list, so the kernel kills the service
# with SIGSYS and init restarts it every ~5 s (plus a flags_health_check exec each time).
# gettid only returns the caller's thread id. Affected: vendor.atfwd, wfdhdcphalservice.
for n in atfwd@2.0 wfdhdcphalservice; do
  F=/vendor/etc/seccomp_policy/$n.policy
  T=/dev/onn11-$n.policy
  if [ -f "$F" ] && ! grep -q "^gettid:" "$F"; then
    cp "$F" "$T"
    printf '\ngettid: 1\n' >> "$T"
    chmod 0644 "$T"
    chcon u:object_r:vendor_configs_file:s0 "$T"
    mount -o bind "$T" "$F"
  fi
done

# OPLUS camera SDK. ColorOS ships com.oplus.camera.unit.sdk(.adapter) under
# /my_product/product_overlay/{framework,etc/permissions}; OPLUS init overlays these onto
# /product/framework and /product/etc/permissions (the library XML points at
# /product/framework/...). That mount is missing here, so the library is never registered
# and OplusCamera crashes (NoClassDefFoundError CameraAdapterUtils). Same read-only overlayfs
# layout as the existing /product/overlay mount; must happen before system_server starts.
PO=/my_product/product_overlay
if [ -d $PO/framework ] && [ ! -f /product/framework/com.oplus.camera.unit.sdk.jar ]; then
  mount -t overlay overlay -o ro,lowerdir=$PO/framework:/product/framework /product/framework
fi
if [ -d $PO/etc/permissions ] && [ ! -f /product/etc/permissions/com.oplus.camera.unit.sdk_product.xml ]; then
  mount -t overlay overlay -o ro,lowerdir=$PO/etc/permissions:/product/etc/permissions /product/etc/permissions
fi

# Virtual modem (Pad borrows a paired OnePlus phone's cellular link) needs the OPLUS
# communication-center HAL (vendor.oplus.hardware.communicationcenter*::IDmtpService), which the
# onn. vendor does not have. With the feature declared, DmtpClient in com.oplus.subsys and
# com.android.phone retries the lookup forever (~40/s; the phone copy grows with uptime once OPLUS
# telephony starts). Drop the three virtualmodem features. Lost: virtual modem (needs that HAL anyway).
F=/my_product/etc/extension/com.oplus.oplus-feature.xml
T=/dev/onn11-oplus-feature.xml
if [ -f "$F" ] && grep -q "virtualmodem" "$F"; then
  grep -v "oplus.software.radio.virtualmodem" "$F" > "$T"
  chmod 0644 "$T"
  chcon u:object_r:system_file:s0 "$T"
  mount -o bind "$T" "$F"
fi

# Wi-Fi-only telephony. ro.carrier=wifi-only is the standard Android marker for Wi-Fi-only
# devices. Together with persist.vendor.radio.virtualcomm=0 it is the gate in
# QtiImsExtConnector.bindQtiImsExtService (ims-ext-common.jar): without it, com.android.phone
# rebinds org.codeaurora.ims every 500 ms forever (about 1.8% of a core; 109 -> 4 ticks/min).
# multisim ssss: one phone object instead of two (stock dsds, no slots exist). -p writes the
# persistent store as well, so init's load_persist_props cannot bring back the donor default
# (persist.vendor.radio.virtualcomm=1 in my_product/build.prop).
resetprop -n ro.carrier wifi-only
resetprop -p persist.vendor.radio.virtualcomm 0
resetprop -p persist.radio.multisim.config ssss
