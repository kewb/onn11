# Release: the Magisk module baked into the images

`scripts/bake-release.py` rebuilds four ColorOS images from the running system side
(`out/cos17-vndk`, hash-pinned) with every fix of the Magisk module `onn11_cos_port`;
`scripts/build-release.sh` packs them with the unchanged partitions into a fastboot package.
Vendor, odm, vendor_dlkm (K2 modules), system_dlkm and boot (K1.2) are taken as they run on the
tablet, so the baked package differs from the snapshot package only in the system side.

```
port/compat/build.sh                                   # out/compat/onn11compat.jar
scripts/check-release-sepolicy.sh                      # full policy compile, as init does it
scripts/bake-release.py out/release/bake-debug         # 4 images + baked.list
scripts/build-release.sh out/release/bake-debug/baked.list <name>
```

## Where each module piece went

| Module (`port/magisk/onn11_cos_port`) | Baked into |
| --- | --- |
| `system.prop` (density, heap, 64-bit mediaserver, VRR, SF offsets, Dolphin, saupwk, noril, `ro.debuggable=0`) | `my_product/build.prop`: the donor's own lines rewritten, the rest appended (only my_product defines any of them, and it loads after vendor) |
| `resetprop` of `ro.carrier`, `persist.vendor.radio.virtualcomm`, `persist.radio.multisim.config` | `my_product/build.prop` (persist values are defaults; an existing persistent store keeps its value) |
| bind mount: `com.oplus.android-features.xml` without face | `my_stock`, file edited |
| bind mount: `refresh_rate_config.xml` column 1 = column 4 | `my_product`, file edited |
| bind mount: `com.oplus.oplus-feature.xml` without virtualmodem | `my_product`, file edited |
| overlayfs of `my_product/product_overlay` (OPLUS camera SDK) | the 2 jars, their 4 oat files and 2 permission files copied into `product` |
| `onn11compat.jar` from post-fs-data | `system_ext/framework/onn11compat.jar`, init service `onn11_compat` (`onn11.rc`), domain `onn11_compat`, services labelled `onn11_compat_service` |
| `sepolicy.rule` find rules | `onn11_compat_client` (find + binder to our services); `IRadioStable/OplusRadio0` labelled `onn11_absent_service` (radio may find, gets null) |
| `system/etc/permissions/onn11-unavailable-features.xml` | `system_ext/etc/permissions/` |
| service.sh: `stop loc_sys_service` | `system_ext/etc/init/loc_sys_service.rc` without its `early-boot` start (still not served by V2: no `ILocAidlGnss` in `service list`) |
| service.sh: blur off once (marker file) | `Defaults` thread in the compat daemon; marker is the settings key `global onn11_defaults_v1` |
| service.sh: MGLRU, watermark, swappiness, uclamp, mq-deadline, read-ahead | `onn11.rc` trigger on `vendor.post_boot.parsed=1 && init.svc.init.oplus.nandswap.sh=stopped` |
| service.sh: zram lz4 + zstd recompression loop | `system_ext/bin/onn11_zram.sh`, labelled `nandswap_exec` (ColorOS's own zram domain) |
| service.sh: FocalTech 0x86 active-scan loop | `TouchScan` thread in the compat daemon; register node labelled `onn11_touch_sysfs` (genfscon) |

## Dropped, with the reason

| Module piece | Why |
| --- | --- |
| `kmod/oplus_bsp_sched_assist.ko` and its proc policy | not loaded on the running kernel (release string guard; `/proc/oplus_scheduler` absent) |
| seccomp `gettid` binds (atfwd, wfdhdcphalservice) | V2 vendor ships neither policy |
| `stop vendor.media.omx / vendor.cas-hal-1-2` | V2 vendor ships neither service |
| `stop vendor.imsdaemon / ims_rtp_daemon / port-bridge` | not defined on V2 (no `init.svc.*` entries) |
| `vendor.049-disabled/` | already disabled; 049-only |

## Debug build (B-debug) and what changes for release

The first baked package keeps the debug `init_boot` (Magisk, logger) and two debug-only policy
statements, so its first boot collects what is still missing without losing anything:

- `typepermissive onn11_compat`: the daemon runs even if a rule is missing; every missing rule is
  logged once.
- `onn11_legacy_find` + `auditallow`: the module's broad `find` on unlabelled names stays, and
  every lookup through it is logged (`avc: granted`). Each name found gets a label like
  `IRadioStable`; then the broad rule goes. This is the one rule that fails the neverallow check
  (`scripts/check-release-sepolicy.sh`); the donor policy alone has 36 neverallow lines, ours 38.

Before the first boot of a baked package, the module must be disabled
(`touch /data/adb/modules/onn11_cos_port/disable`), or its binds, props and second compat daemon
apply on top.

## Checks after the first boot

- `check-device.sh`: every written partition and vbmeta/dtbo read back as expected.
- `ps -AZ | grep onn11_compat` runs as `u:r:onn11_compat:s0`; `service list` has the 4 names;
  `dmesg | grep onn11compat` shows 4 `registered`.
- `getprop` for every key in `scripts/bake-release.py` PROPS equals the value there.
- `ls -Z /sys/bus/spi/devices/spi0.0/fts_rw_reg` is `onn11_touch_sysfs`; with the screen on,
  `echo 86 > fts_rw_reg; cat fts_rw_reg` reads `86: 00`.
- `/sys/block/zram0/comp_algorithm` `[lz4]`, `recomp_algorithm` `[zstd]`; swappiness 150,
  watermark_scale_factor 100, lru_gen 0x0001, latency_sensitive 1, mq-deadline, read-ahead 128.
- `pm list features` has no `android.hardware.biometrics.face`; no `virtualmodem` feature.
- `/proc/mounts` has no `onn11` binds and no product overlay mounts.
- `dmesg | grep -E "avc: +denied.*onn11|avc: +granted"`: the input for the release policy.
- Values on /data are not proof (the persist props, blur settings, the old marker): they survive
  the flash. Check those statically in the images, or clear them first (a device change).
