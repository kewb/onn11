# V2 device test plan (hand-built vbmeta)

Status 2026-12-08: **attempt 6 runs the rebuilt V2 vendor stably with no overlays** (see
[Attempt 6](#attempt-6-2026-12-08-rebuilt-vendor-stable-without-overlays)). Attempt 5 found the
two missing pieces (soundtrigger impl, `handheld_core_hardware.xml`) with a Magisk overlay.

Status 2026-12-07: **D0 passed. Stage 0 skipped (owner's choice). Stage 1 tried three
times; attempt 3's log shows V2 boots to system_server and restarts in a loop (power HAL
unlabelled, no USB gadget HAL, audio HAL crash, display_boot rc missing)**: see
[Attempts 2 and 3](#attempts-2-and-3-2026-12-07-v2-boots-then-restarts-in-a-loop). All
six are fixed in the build; attempt 4 (2026-12-07) then reset within a minute and left no
trace, cause open (see [Attempt 4](#attempt-4-2026-12-07-restarts-within-a-minute-leaves-no-trace));
next step is the attempt 3 super as a control. The fixes attempt 3's log called for
(USB gadget configfs ownership, missing power_supply/typec genfscon labels, vendor_init
writes, logger blind window) are built for attempt 5 (2026-12-08, host only, not flashed;
see [Fixes for attempt 5](#fixes-for-attempt-5-host-only-2026-12-08)). The
tablet is back on the 049 vendor side with `init_boot_b-diag3`; userdata was wiped by the
owner after attempt 1.
Every device step needs the owner's approval, given separately for D0, Stage 0 and
Stage 1. All host artefacts below are built and checked.

## Goal and shape

Boot the ColorOS 17 port on the **V2 vendor side** (vendor, odm and vendor_dlkm built in
the Lineage tree; see the [device README](../device/boe/onn11TabletPro/README.md)), with a
`vbmeta_b` signed by **our own key**. The test is split so each risk is met alone:

| Stage | Writes | What it isolates |
|---|---|---|
| D0 | nothing (read-only) | confirms the tablet is in the recorded state; captures a baseline |
| 0 | `vbmeta_b` only | the verified-boot key change, with the known-good 049 vendor |
| 1 | `super` + `vbmeta_b` (+ one Magisk module directory moved) | the V2 vendor side |

`boot_b` (K1), `init_boot_b` (Magisk diag), `dtbo_b`, `vendor_boot_b` and
`vbmeta_system_b` are **not written** in any stage.

## Current tablet state (from the records, confirmed by D0 on 2026-12-07)

| Partition | Content | Source |
|---|---|---|
| `boot_b` | K1 kernel, SPL 2026-09-05 | `docs/k1-boot-test.md` |
| `init_boot_b` | `out/init-boot-diag/init_boot_b-diag.img` (Magisk 30.7) | `HANDOVER-2026-12-06.md` |
| `vendor_boot_b` | `out/vendor-boot-cos17/vendor_boot_b.img` (049 + EROFS/`my_*` fstab) | `cos17-super-build.md` |
| `vbmeta_b` | stock 102 vbmeta, **onn. key** `2597c218…`, **Flags 3**, rollback index 0, SPL props 2024-11-05 | backup `onn11-raw-20261205T200758Z/partitions/vbmeta_b.img` (`15810d49…`); not written since |
| `vbmeta_system_b` | onn. key `cdbb7717…` (relocated in the 10 GiB GPT) | `out/restore-current/vbmeta_system_b.img` |
| `super` | `out/cos17-vndk/super.sparse.img`, then `system_dlkm_b` overwritten in place with K1 `system_dlkm_k1.img` (`b286d503…`) | `cos17-super-build.md`, `k1-boot-test.md` |
| Magisk module | `onn11_cos_port`, including `system/vendor/...` overlays (049-derived VINTF manifest, blanked OMX/CAS rc) | `HANDOVER-2026-12-06.md` |

KeyMint runs at boot SPL 2026-09-05 and vendor SPL 2025-05-05. The vbmeta props say
2024-11-05, so on this tablet KeyMint does **not** take its SPLs from the vbmeta props:
boot from the boot image's own footer, vendor from the vendor side (`/vendor/build.prop`
says 2025-05-05). At runtime the property `ro.vendor.build.security_patch` reads
2026-11-01, because ColorOS's `/my_manifest/build.prop` sets it after vendor (D0). Neither
source changes in this test: the V2 vendor declares 2025-05-05 (`v2-check-spl.py` PASS) and
`my_manifest` is not rebuilt.

## The one owner decision: the verified-boot key

Today the bootloader hands KeyMint a root of trust that names **onn.'s vbmeta key**.
Stage 0 replaces it with our dev key. KeyMint may bind keys to the verified-boot key;
if this implementation does, every existing keystore key becomes unusable after Stage 0:
the lock-screen credential (synthetic password), app keys, and possibly the file-based
encryption of user 0. Recovery from that is a userdata format. This cannot be settled on
the host; Stage 0 exists to learn it while everything else is known-good.

Before Stage 0 the owner backs up anything on the tablet they want to keep.

If Stage 0 shows the key change breaks KeyMint, stop and restore the onn.-signed `vbmeta_b`.
Stage 1 can still run with the **original** `vbmeta_b`: with Flags 3 its stale vendor
descriptors are not checked, exactly as today. The own-key vbmeta then moves to release
hardening, where a userdata format is planned anyway.

## Host artefacts (built 2026-12-07)

| File | sha256 | Built by |
|---|---|---|
| `out/v2-test/vbmeta_b-stage0.img` | `4c730c9e…` | `scripts/v2-make-vbmeta.py --base <backup vbmeta_b>`: all 30 descriptors identical to the tablet's, dev key `e664786c…`, Flags 3 |
| `out/v2-test/vbmeta_b-stage1.img` | `71340c24…` (attempt-5 images; attempt 4 `22dc84f6…`, earlier `41beb618…`) | as stage 0, plus `--keep-base-props --replace vendor/odm/vendor_dlkm=<V2 images>`: only those three hashtree descriptors differ |
| `out/v2-test/super-v2.sparse.img` | `b565a035…` (raw `968e5580…`, attempt-5 images; attempt 4 `3795ba8a…`, kept as `super-v2-a4.*`; attempts 1–3 `599bbaf1…`) | `scripts/v2-build-test-super.sh v2`: the running system side (hash-checked against `out/cos17-vndk/report.json`), V2 vendor/odm/vendor_dlkm, K1 system_dlkm |
| `out/v2-test/super-rollback.sparse.img` | `19d33f5a…` (raw `eb66af43…`) | `scripts/v2-build-test-super.sh rollback`: today's tablet state in one image (049 vendor side, K1 system_dlkm) |

Both supers: all 15 partitions verified byte-for-byte by `scripts/lpmeta.py` and all 6
metadata copies checked; each sparse image expands (`simg2img`) to exactly its raw image.

Each vbmeta pins the SPL props it carries (`--expect`): boot, init_boot and vendor
2024-11-05, the same as the tablet's. Host checks on the V2 side, all passing:

- `scripts/v2-diff-vendor-boot.py`: the V2 `vendor_boot` has **0 differences** from the
  running `vendor_boot_b` (header, cmdline, bootconfig, 8 DTBs, every ramdisk file
  including the patched fstab, `modules.load`/`.recovery`/`.blocklist`, every `.ko`). It is
  therefore not flashed.
- vendor_dlkm `modules.load`, `modules.blocklist`, `modules.softdep` identical to 049.
- `scripts/v2-check-spl.py`: boot 2026-09-05 and vendor 2025-05-05, exactly at the floors.
- `scripts/v2-check-sepolicy.py`: version 202504 mapped by ColorOS 17; no unexpected
  permissive domain; 0 missing hwservice/service/property contexts.
- Blob closure and VINTF gates (`scripts/v2-regen.sh`): 0 errors.
- `scripts/v2-check-vendor-linking.py`: the V2 vendor is VNDK-less (no `ro.vndk.version`;
  049 had 33), so linkerconfig gives it no VNDK apex. All 947 vendor and odm ELFs resolve
  every `NEEDED` inside the built vendor/odm trees or ColorOS 17's 29 LLNDK libraries
  (`system/etc/llndk.libraries.txt`); 0 unresolved. The first ColorOS boot died on a
  linkerconfig abort, so this is checked before the flash, not after.

## D0: read-only checks and baseline (needs approval; writes nothing)

Over ADB with root (`su`). Every command only reads.

1. Partition hashes, compared with the host files:
   - `vbmeta_b` (whole partition) = `15810d49…` (the backup);
   - `vendor_boot_b`, first `stat -c %s out/vendor-boot-cos17/vendor_boot_b.img` bytes =
     that file's hash;
   - logical `_b` partitions under `/dev/block/mapper/` = the hashes in
     `out/cos17-vndk/report.json`, except `system_dlkm_b`, whose first 356,352 bytes =
     `b286d503…`.
2. `getprop` of `ro.boot.verifiedbootstate`, `ro.boot.vbmeta.digest`,
   `ro.boot.vbmeta.device_state`, `ro.boot.vbmeta.avb_version`,
   `ro.vendor.build.security_patch`, `ro.build.version.security_patch`.
3. Baseline for Stage 1 comparison: `service list`, `lshal -i`, `getenforce`,
   `logcat -b all -d` (avc count and list), `dmesg`, `dumpsys battery`, `dumpsys wifi`
   (state only), `dumpsys media.audio_flinger` (devices only). Saved under
   `reports/v2-test/d0/`, with hardware identifiers redacted before anything is shared.

Any hash that does not match stops the plan: the tablet is not in the recorded state.

### D0 results (2026-12-07)

**PASS: all 21 hashes match.** The baseline is kept locally in `reports/v2-test/d0/`
(gitignored: `dmesg` and `logcat` carry hardware identifiers).

- Physical: `vbmeta_b` `15810d49…`, `vbmeta_system_b` `6934e98f…`, and the image-sized
  prefixes of `vendor_boot_b` `d2cf0020…`, `boot_b` `f064560c…`, `init_boot_b` `d989edb7…`,
  `dtbo_b` `50bda79b…`.
- Logical: all 15 `_b` partitions equal `out/cos17-vndk/report.json`, except `system_dlkm_b`,
  which is the K1 image `b286d503…`. The partition is exactly 356,352 bytes, so the whole
  partition hashes the same as the prefix. Current sizes: `odm_b` 1,380,352 and
  `vendor_dlkm_b` 57,917,440, both smaller than the V2 images, so Stage 1 flashes the whole
  super.
- Props: `ro.boot.verifiedbootstate` = orange; `ro.boot.avb_version` = 1.2; slot `_b`;
  `ro.vndk.version` = 33 (049 vendor); `ro.build.version.security_patch` and
  `ro.vendor.build.security_patch` both 2026-11-01 (see above).
- **ABL passes no `androidboot.vbmeta.*`:** `ro.boot.vbmeta.digest`, `.device_state`,
  `.avb_version` and `.hash_alg` are empty, and `/proc/bootconfig` and `/proc/cmdline`
  have no vbmeta entries. The Stage 0 and Stage 1 checks below therefore read the
  partition back instead of using the digest prop.
- `ro.vendor.build.fingerprint` is the donor's OnePlus fingerprint (from the ColorOS
  `my_*` props, not from vendor), so it cannot identify the vendor build either.
- Baseline: SELinux Enforcing; `service list` 376 lines; `lshal -i` 267 lines; 378 `avc:`
  lines in `logcat -b all` and 168 in `dmesg`; Wi-Fi off at capture time; USB powered;
  one Magisk module (`onn11_cos_port`).

## Stage 0: own-key vbmeta, 049 vendor (needs approval; one write)

1. `adb reboot bootloader`; `fastboot getvar current-slot` = `b`, `fastboot getvar unlocked` = `yes`.
2. `fastboot flash vbmeta_b out/v2-test/vbmeta_b-stage0.img` (no `--disable-verity`
   flags: the image already carries Flags 3).
3. `fastboot reboot`.

Checks (owner and ADB):
- boots to the lock screen; `ro.boot.verifiedbootstate` still orange, other D0 props as before;
- `su -c 'sha256sum < /dev/block/by-name/vbmeta_b'` = `4c730c9e…` (ABL exposes no vbmeta
  digest, so read the partition back);
- **unlock with the PIN/pattern after the reboot** (the credential binding);
- an app that uses keystore still works; no keystore2 / KeyMint errors in logcat;
- KeyMint still at boot SPL 2026-09-05.

**If the PIN/pattern is rejected:** no second attempt, no new credential, no "forgot
PIN" or reset path. Each of those can make the device re-create or wipe keys, after which
restoring the old key no longer helps. Go straight to the bootloader (`adb reboot
bootloader`, or the key combination), flash the original `vbmeta_b`, and reboot.

Rollback: `fastboot flash vbmeta_b <backup>/partitions/vbmeta_b.img` (the onn.-signed original).

## Stage 1: V2 vendor side (needs approval; three writes)

Run Stage 1 only after Stage 0 has passed, or has failed and been rolled back.

1. Move the module's vendor overlays aside (they would replace V2's VINTF manifest and
   rc files with 049 copies):
   `su -c 'mv /data/adb/modules/onn11_cos_port/system/vendor /data/adb/modules/onn11_cos_port/vendor.049-disabled'`.
   The compat jar, `system.prop` and `post-fs-data.sh` stay active.
2. `adb reboot bootloader`; confirm slot `b`, unlocked, and
   `fastboot getvar partition-size:super` = `0x280000000` (10 GiB). Stop if it is anything
   else: the super-expansion notes doubt what ABL reports for super.
3. `fastboot flash super out/v2-test/super-v2.sparse.img` (bootloader fastboot: fastbootd
   never appeared on this tablet).
4. `fastboot flash vbmeta_b out/v2-test/vbmeta_b-stage1.img` (or the original `vbmeta_b`
   if Stage 0 failed).
5. `fastboot reboot`. No userdata or metadata format: the system side and data are unchanged.

**The first boot is slow; do not force a reboot.** init compiles the SELinux policy on the
device (the odm `precompiled_sepolicy` hashes do not match the ColorOS system), and
`/data` is relabelled because the vendor file_contexts changed. Wait at least **10
minutes** before treating it as a failed boot and starting the rollback.

Checks, each against the D0 baseline:
- boots; `getenforce` = Enforcing; `ro.vndk.version` empty (VNDK-less V2 vendor; 049 = 33);
  `/vendor/build.prop` is the V2 one (the runtime `ro.vendor.build.fingerprint` shows the
  donor's, see D0); `vbmeta_b` reads back as `41beb618…` (or the original `15810d49…`);
- avc denials: list every new one (the device policy work list);
- the Magisk log shows the module's `sepolicy.rule` applied cleanly on top of V2's policy;
- `service list` / `lshal -i`: every 049 HAL still registered, the source-built ones
  (health, memtrack, boot 1.2, clearkey drm, wpa_supplicant) from V2 binaries;
- KeyMint: PIN unlock after reboot, keystore app, `check_keymaster` ran once
  (`init.svc.check_keymaster` = stopped, no avc);
- hardware: display/GPU, touch, rotation sensors, Wi-Fi, Bluetooth, audio playback and
  mic, camera, charging and battery level, USB, GNSS, suspend/resume, power-button latency.

### Stage 1 attempt 1 (2026-12-07): hung, rolled back

What was done (owner approved "test the new vendor", skipping Stage 0):
- Images copied to C: for `fastboot.exe` and re-hashed (`599bbaf1…`, `19d33f5a…`, `15810d49…`).
- Module `system/vendor` moved to `vendor.049-disabled`.
- Bootloader: slot b, unlocked, `partition-size:super` = `0x280000000`,
  `snapshot-update-status` = none. `fastboot flash super super-v2.sparse.img`: 10 chunks,
  all OKAY, 241 s. `vbmeta_b` **not written** (it already was the original `15810d49…`).
- **`fastboot reboot` after the long flash does not reach the tablet:** it prints
  `Rebooting OKAY`, then every command fails with "no link". The owner has to choose START
  in the bootloader menu. The same happened after the rollback flash.

Result: the onn. logo for more than 10 minutes, **no USB device of any kind** (no adb, no
fastboot, no Qualcomm mode). The owner forced the bootloader (power + volume down);
`fastboot flash super super-rollback.sparse.img` (11 chunks, 262 s); START; the 049 side
booted (558 s first boot). The owner had also wiped userdata, which removed Magisk's app
and the module; both were reinstalled from the 2026-12-05 backup APK and
`port/magisk/onn11_cos_port` and checked (props, stopped services, overlay, compat
service, `sepolicy.rule` in `/metadata/watchdog/magisk/`).

No log survived: the diag logger writes `logdump` from offset 0 on every boot, so the
rollback boots overwrote it, and `/sys/fs/pstore` is empty (no ramoops on this kernel).

What "no USB at all" means: on this tablet the USB gadget is configured from vendor
`init.qcom.usb.rc` at `on boot`, so any hang before `on boot` (first-stage mount,
SELinux, `early-init` … `late-fs`, the `/data` mount) looks the same. Boot test 1 (the
linkerconfig abort) looked the same too.

Ruled out on the host (tree diff kept locally in `reports/v2/v2-vs-049-trees.txt`):
- **SELinux:** the split policy compiles with `secilc` exactly as init builds it
  (ColorOS plat + 202504 mappings + system_ext + product + V2 vendor + V2 odm + genfs 202504):
  rc 0. The V2 `precompiled_sepolicy` is not used (its sha256 files do not match the ColorOS
  system), so this on-device compile is what runs.
- **Kernel modules:** the vendor_dlkm `.ko` files are byte-identical to 049, and so are
  `modules.load`, `vendor_modprobe.sh` and the `/vendor/lib/modules` link. `modules.dep`
  only adds the `zram`/`zsmalloc` lines. The `vendor_modprobe` policy rules are the same as
  049's (only the version suffix differs), so `vendor.all.modules.ready` (which
  `init.qti.kernel.rc` waits for at post-fs) should be set as before.
- **hwservicemanager:** the ColorOS `android.hidl.manager` entry has `max-level="8"` and
  both vendors declare `target-level="7"`, so `hwservicemanager.ready` (waited for at
  late-fs) is set.
- **`exec_start wait_for_keymaster`:** ColorOS has no such service, so it returns at once.
  The KeyMint, SharedSecret, SecureClock and RKP declarations are identical to 049, the
  keymint/qseecomd rc files are identical, and both binaries have their file labels and
  `init` domain transitions.

Still open (V2 differs from 049 here and none is checked on device): V2 vendor has 1,851
files against 049's 3,255 (most of the 1,595 missing are 32-bit, test, modem, NFC and
Wi-Fi-display files); `init.qti.display_boot.rc` and the HIDL USB rc files are gone
(the AIDL `android.hardware.usb-service.qti` replaces them); `vendor/build.prop` and the
VINTF manifests are regenerated; odm now carries its own SELinux files.

### Before attempt 2: a logger that keeps the hung boot's log

`port/diag/onn11diag.sh` (logger v2) splits `logdump` into four 16 MiB slots. On its
first pass each boot it moves slots 2→3, 1→2, 0→1, then writes the current boot to
slot 0, so the last three boots survive later reboots. Each snapshot is tagged with the
kernel `boot_id`. It is built into `out/init-boot-diag2/init_boot_b-diag2.img`
(`37c8e9c4…`) with `scripts/init_boot_diag.py --replace`: the source is the running
`init_boot_b-diag.img` (`d989edb7…`), and only `overlay.d/sbin/onn11diag.sh` changes
(replacing it with the old script reproduces `d989edb7…` byte for byte). The rotation was
simulated on the host over three boots.

Attempt 2, each write approved by the owner:
1. `fastboot flash init_boot_b out/init-boot-diag2/init_boot_b-diag2.img`; START; check the
   049 side boots and `logdump` slot 0 shows this boot's `boot_id`.
2. Stage 1 as above (module overlay aside, `flash super super-v2.sparse.img`, START).
3. If it hangs: **do not wipe and do not power off**. Power + volume down to the
   bootloader, flash `super-rollback.sparse.img`, START.
4. On the first rollback boot, as root: `dd if=/dev/block/by-name/logdump bs=1M skip=16
   count=16` (slot 1 = the V2 boot) to the host. If the logger never ran in the V2 boot
   (no second `boot_id`), the hang is in first-stage init or earlier.

Rollback of the logger: `fastboot flash init_boot_b out/init-boot-diag/init_boot_b-diag.img`.

### Attempts 2 and 3 (2026-12-07): V2 boots, then restarts in a loop

Attempt 2 (`init_boot_b-diag2`, logger v2) looked the same as attempt 1 and its log was
lost: the 049 rollback then restarted four times, the logger keeps three old boots, and
root was gone. Cause of the restarts: **Magisk Safe Mode.** Magisk counts boots that
never complete; at 2 it disables every module (`disable` file in `onn11_cos_port`) and
skips su. Without the module, ColorOS restarted repeatedly (RescueParty, then
`boot_monitor_service` with `reboot,opex_incremental_disable`), so the counter kept
rising (5). Fixed with a root runner in `init_boot_b-diag3.img` (`9b582512…`;
`port/diag/onn11run.sh`, triggered by `setprop debug.onn11.run 1`, works without
Magisk's su): counter reset (`magisk --sqlite "REPLACE INTO settings ... bootloop 0"`),
`disable` removed, overlay moved back. Stable afterwards.

Attempt 3 (diag3 + V2 super; logdump copied on the first rollback boot,
`reports/v2-test/attempt3/`, local): **V2 is not hanging. It boots to system_server and
restarts in a loop**; the onn. logo stays because nothing draws and the bootloader logo
returns on each restart. Three V2 boots in slots 1–3 (counter 4). Seen in all of them:
- `/data` decrypted and mounted (`ro.crypto.state=encrypted`, FBE), vold, keystore2,
  servicemanager, surfaceflinger, zygote, adbd running; `ro.vndk.version` empty (V2).
- **Restart loop:** system_server blocks on `android.hardware.power.IPower/default`
  ("Waited one second…", `ctl.interface_start` refused): `android.hardware.power-service-qti`
  has no file_contexts entry (`vendor_file`), so init cannot start it under Enforcing.
  pre-watchdog at 30 s, watchdog kill at ~108 s, zygote restart, boot monitor reboot.
- **USB never enabled:** `vendor.usb.use_gadget_hal=1` → `sys.usb.configfs=2` → `usbd`
  needs an `IUsbGadget` HAL; V2 ships only `android.hardware.usb-service.qti` (IUsb).
  049 had `android.hardware.usb.gadget@1.1-service-qti`.
- **Audio HAL crash loop:** AOSP `android.hardware.audio.service` aborts every ~5 s with
  "Could not register Audio Core API" (manifest declares HIDL audio @7.0; the V2 vendor
  carries `@7.1-impl`; 049 used its own `android.hardware.audio.service_64`).
- **Graphics:** gralloc `GetGpuPixelFormat: No map for format: 0x3c`; V2 lacks
  `init.qti.display_boot.rc` (049 starts `init.qti.display_boot.sh` at post-fs-data,
  which sets `vendor.gralloc.use_dma_buf_heaps 1` and the khaje `vendor.display.*` props).
- Also from the host audit: `init.onn11.rc` sits in `etc/init/hw/` and nothing imports it;
  both the AIDL and the HIDL thermal HALs are shipped.

### Fixes for attempt 4 (host only)

| Problem | Fix |
|---|---|
| `power-service-qti` unlabelled | `sepolicy/vendor/file_contexts`: `hal_power_default_exec` (sm6225 labels only `android.hardware.power-service`; its `hal_power_default.te` rules already exist) |
| no `IUsbGadget` | `android.hardware.usb.gadget-service.qti` (AIDL, source) added; sepolicy_vndr already labels it `vendor_hal_usb_qti_exec`, a `hal_usb_gadget` server. `use_gadget_hal=1` kept, as on 049 |
| audio @7.1 impl vs @7.0 manifest | `android.hardware.audio@7.0-impl` instead of `@7.1-impl`; the manifest stays as generated from 049 (IDevicesFactory @7.0, effect @7.0) |
| no `init.qti.display_boot.rc` | imported from 049 (`v2-import-stock-config.py`), installed to `etc/init`; its script is labelled `qti_display_boot_exec` and `ro.board.platform=bengal`, so it sets the gralloc prop |
| `init.onn11.rc` never loaded | installed to `etc/init` instead of `etc/init/hw` |
| two thermal HALs | AIDL `thermal-service.qti` dropped; the 049 pair (HIDL `thermal@2.0-service.qti-v2` + `thermal-engine-v2`) stays |

New host check `scripts/v2-check-service-labels.py`: every vendor/odm init service must
have its binary in the image and a file_contexts entry more specific than the
`vendor_file` catch-all (or a `seclabel`). It would have caught the power HAL.

Rebuilt 2026-12-07 (vendor-only targets, 2 min 11 s): vendor `381f5278…`, odm `eb5a9805…`,
vendor_dlkm `d2279c1d…`; `vendor_boot` unchanged (0 differences from the running one, not
flashed). Checked on the built output and on the vendor image itself:
- `init.onn11.rc`, `init.qti.display_boot.rc` and the gadget rc are in `vendor/etc/init`;
  `etc/init/hw/init.onn11.rc` is gone; `audio@7.0-impl.so` present, `@7.1` gone; one thermal
  HAL (binary, rc and VINTF fragment); power label in the built `vendor_file_contexts`.
- `v2-check-service-labels.py`: 91 services, 0 unlabelled; 2 binaries absent and harmless
  (`boringssl_self_test32`, 64-bit-only vendor; `init.qti.fm.sh`, no FM).
- VINTF: AIDL `usb.gadget` v1 is in ColorOS's 202604 matrix, and the framework combines
  every matrix from level 7 up (AIDL `usb` v1, also 202404 and up only, registered in
  attempt 3). HIDL audio 7.0 and effect 7.0 are in matrix 7; HIDL thermal 2.0 is in matrix 7.
- Regen gates 0 errors, sepolicy, vendor linking (0 unresolved), SPL floors: all pass.

New artefacts: `out/v2-test/super-v2.sparse.img` `3795ba8a…` (raw `8957394f…`; 15
partitions byte-for-byte, 6 metadata copies, sparse expands to the raw image) and
`vbmeta_b-stage1.img` `22dc84f6…`. Attempt 4 is the same as attempt 3: diag3 `init_boot`
stays, flash only `super`, original `vbmeta_b`.

### Attempt 4 (2026-12-07): restarts within a minute, leaves no trace

Flashed `super-v2.sparse.img` `3795ba8a…` only (diag3 `init_boot`, original `vbmeta_b`,
module vendor overlay moved aside, Magisk counter 0). Owner: after START it restarted to
the onn. logo within 15–60 s, repeatedly; only the logo was ever shown; fastboot was forced
with Volume-down. Rolled back with `super-rollback`, logdump copied on the first boot.

Nothing from attempt 4 exists: logdump slot 1 is still the 049 boot before the flash (the
diag logger, started at `on init`, never ran), Magisk's counter did not move (no
post-fs-data), and `/data` has no tombstone, ANR, watchdog trace or other write from it.
The `/data` crash records first read as attempt 4 are attempt 3's (their dmesg parses
`android.hardware.thermal-service.qti.rc`; the device clock is not continuous across
boots, so mtimes cannot place them). An init fatal error would have rebooted to the
bootloader by itself, so this is a kernel-level reset before second-stage `on init`.

Attempt 3 vs 4 image diff (super partitions extracted with `scripts/lpmeta.py`): only the
intended files, one `vendor_file_contexts` line and build timestamps; `vendor_sepolicy.cil`,
property contexts, `ueventd.rc`, fstab, `vendor_boot`, `init_boot` unchanged. The split
policy compiles on the host (`secilc`, ColorOS 17 system side + V2 vendor/odm). Labels in
`vendor.img` are right (power HAL `hal_power_default_exec`). The module `sepolicy.rule`
(applied by magiskinit from `/metadata`) uses only types the V2 policy defines.
Open: device state or a non-deterministic early reset. Decisive test: reflash the
unchanged attempt 3 super (`599bbaf1…`).

Procedure for every attempt from now on: after the rollback START, the first boot copies
`logdump` with the root runner, resets Magisk's counter, removes `disable` and moves the
overlay back (`grab2.sh` steps), before anything else.

Rollback, in order of preference:
1. `fastboot flash super out/v2-test/super-rollback.sparse.img`, then the Stage 0 or
   original `vbmeta_b`, then move `vendor.049-disabled` back.
2. Last resort, the proven images: `fastboot flash super out/cos17-vndk/super.sparse.img`
   (049 `system_dlkm`; boots with Google's zram modules, as in the K1 test) and rewrite
   `system_dlkm_b` with `I:\WSL\k1-test\dlkm-write.sh`.

### Fixes for attempt 5 (host only, 2026-12-08)

From the review of attempt 3's log and the attempt 4 build. None of them explains
attempt 4's early reset; they are what attempt 3 showed would fail next.

| Problem | Fix |
|---|---|
| USB/ADB: the AIDL gadget and USB HALs run as `system:usb`, but 049's `init.qcom.usb.rc` (written for a root HIDL HAL) creates `/config/usb_gadget/g1/*` as `root:root` 0770; its three uac2 `chown` lines used relative paths | `rootdir/etc/init.qcom.usb.rc`: new `on zygote-start` block with the 89 `chown system usb` lines of `vendor/qcom/opensource/usb/etc/init.qcom.usb.rc` that apply to nodes this file creates (skipped: `ffs.aoa`, `ffs.ctrl`, `ncm.gs6`, `uac1`, which it does not create); uac2 paths made absolute |
| USB HAL device path: `android.hardware.usb-service.qti` defaults to `a600000.ssusb` | `device.mk`: `vendor.usb.device=4e00000.ssusb` (bengal) |
| 1,466 `hal_health_default` sysfs denials, `IHealth` never registered (attempt 3) | `sepolicy/vendor/genfs_contexts`: the 31 genfscon entries 049's vendor policy has and no V2 policy has (power_supply parents of the charger, battery and USB supplies, their `wakeup` nodes, `/class/typec`, `/class/typec/usbc0`, RTC, LEDs). Not `/power/mem_sleep`: the A16 platform labels it `sysfs_mem_sleep` (`plat_sepolicy_genfs_202504.cil`); the first build with 049's label failed in secilc ("conflicting genfscon rules") |
| `system_app`, `system_server` denied on `current_now`/`voltage_now` | `boe_charge.te`: read access to `sysfs_boe_charge`, as 049 gave `system_app` |
| `init.onn11.rc` write to `/proc/sys/vm/watermark_scale_factor` denied | new `sepolicy/vendor/vendor_init.te`: `allow vendor_init proc_watermark_scale_factor:file w_file_perms` (compiles, no neverallow) |
| 8 `vendor_init` property-set denials at boot | `v2-gen-vendor-config.py` drops `persist.backup.ntpServer`, `ro.qc.sdk.audio.{ssr,fluencetype}`, `persist.audio.fluence.*`, `persist.demo.hdmirotationlock`, `persist.vendor.bt.a2dp_offload_cap` (no vendor context; the BT cap stays as `persist.vendor.qcom.bluetooth.a2dp_offload_cap`) |
| dead `nqnfcinfo`, `qseeproxydaemon` services (binaries not on 049 either) | removed from `rootdir/etc/init.qcom.rc` |
| logger blind window: logdump missing on pass 1 meant a 15 s sleep, and the first write waited for logcat | logger v3 (`port/diag/onn11diag.sh`), see below |

Host checks extended:
- `v2-check-service-labels.py` treats `/system/vendor/...` as `/vendor/...` (before, such
  services were skipped). It now reports 13 services without a binary, all harmless:
  - 7 were dead on 049 too: `iop`, `qcomsysd`, `ptt_socket_app`, `ptt_ffbm`, `wifi_ftmd`,
    `esepmdaemon`, `poweroffhandler`.
  - 2 are absent by design: `boringssl_self_test32_vendor` (64-bit-only vendor) and
    `fm_dl` (no FM).
  - 4 have 049 binaries that the V2 list drops. They are disabled modem/diag services:
    `vendor.shsusrd` (started only by a `persist.vendor.data` prop), `diag_mdlog_start`,
    `diag_mdlog_stop` and `vendor.cnss_diag`.

  All 13 are left as they are.
- `v2-check-sepolicy.py` compares genfscon: every 049 vendor/odm entry must be labelled by
  some V2 policy (vendor, odm, plat, the `plat_sepolicy_genfs_<ver>.cil` compat file,
  system_ext, product), and no V2 vendor/odm entry may label a path differently from the
  system side. Both fail the check. Result: 0 of 409 missing, 0 conflicts, 2 relabelled
  (a pm7250b `bms` node, not on this board; `/power/mem_sleep`, by the platform).
- 96 tests pass.

Not done: dropping the orphan `vendor/bin/hw/android.hardware.audio.service_64` (no rc
starts it). `v2-check-vintf-servers.py` maps 049's audio, PAL, AGM, soundtrigger and BT
audio instances to that binary, so dropping it fails the regen gate. Revisit with the
audio server question.

Logger v3: logdump is polled every 0.2 s (up to 30 s). Then the slots rotate, slot 0 is
zeroed (no stale data from an older boot), and a fast snapshot (uptime and dmesg) is
written at once, at 12 MiB in the slot. The fast snapshot repeats every second for
the first 150 s of uptime, then every 15 s. The full snapshot (getprop, mounts, ps,
dmesg, logcat; capped at 12 MiB) runs every 15 s in the background, one at a time.
It was simulated on the host with a fake logdump: old slots rotated, slot 0
zeroed, one full pass at 0 and fast passes at 12 MiB. Built as
`out/init-boot-diag4/init_boot_b-diag4.img` `e0f52fad…` from diag3 with
`init_boot_diag.py --replace overlay.d/sbin/onn11diag.sh=...`; the same command with the
old script reproduces diag3 (`9b582512…`) byte for byte. It still cannot record a reset
before second-stage `on init`, which is what attempt 4 looked like.

Rebuilt 2026-12-08 (vendor-only targets): vendor `82d51f8c…`, odm `90c51ef8…`,
vendor_dlkm `bb7f05f9…`, `vendor_boot` 0 differences from the running one. Asserts on the
built tree and `vendor.img`: the chowns, `vendor.usb.device`, dropped props, dead
services gone, genfscon and allow rules in the vendor cil. Regen gates 0 errors,
service labels 0 unlabelled, sepolicy (with genfscon) pass, vendor linking 0 unresolved,
SPL floors pass.

The on-device split-policy compile also passes on the host (`secilc`, as init links it:
ColorOS 17 plat, `mapping/202504`, system_ext, product, V2 vendor/odm). It passes both
without and with `plat_sepolicy_genfs_202504.cil`. Init adds that file because the V2
vendor's `genfs_labels_version.txt` is 202504; attempt 4's host compile had left it out.

The new labels have readers:
- `hal_health` reads `vendor_sysfs_battery_supply` and `vendor_sysfs_usb_supply`.
- `vendor_hal_usb_qti` reads `vendor_sysfs_usb_c` and the supply types.

`/devices/platform/soc/4e00000.ssusb/usb_data_enabled` exists on the tablet (attempt 3
dmesg).

New artefacts: `out/v2-test/super-v2.sparse.img` `b565a035…` (raw `968e5580…`; 15
partitions byte-for-byte, 6 metadata copies), `vbmeta_b-stage1.img` `71340c24…`, and
`init_boot_b-diag4.img` `e0f52fad…`. Attempt 4's files are kept as `super-v2-a4.*`
(`3795ba8a…`) and `vbmeta_b-stage1-a4.img` (`22dc84f6…`). Attempt 3's super
(`599bbaf1…`, for the control test) is only in the Stage 1 staging folder.

A possible attempt 5 (each write needs the owner's approval):
1. Optional, if the control test has not shown attempt 4's reset was device state:
   flash the attempt 3 super first.
2. `fastboot flash init_boot_b out/init-boot-diag4/init_boot_b-diag4.img`, START, and check
   that slot 0 on the 049 side shows a fast snapshot at 12 MiB.
3. Move the module overlay aside and flash `super-v2.sparse.img` `b565a035…`, as in
   attempt 4.

### Attempt 5 (2026-12-08): V2 boots to boot_completed

Before the flash, from TWRP (read-only): every recorded partition matched. `vbmeta_b`
`15810d49`, `vbmeta_system_b`, the `boot_b`, `init_boot_b` (diag3), `dtbo_b` and
`vendor_boot_b` prefixes, and all 15 logical `_b` partitions (system_dlkm = K1 `b286d503`).
Then `init_boot_b-diag4` was flashed and the 049 side booted: logger v3 wrote slot 0 and the
fast snapshot at 12 MiB, the Magisk counter was 0, there was no `disable` file and the overlay
was in place. The module overlay was moved aside, then the bootloader checks passed (slot b,
unlocked, super 0x280000000, snapshot-update-status none). `super-v2.sparse.img` `b565a035`
was flashed (10 chunks, 241 s); `vbmeta_b` was not written. START.

Result: **the first V2 boot that brings up USB.** The bootloader menu was left at 22:43:36
and adb appeared at 22:44:29; the boot animation was shown. `ro.vndk.version` was empty
(V2), Enforcing, `/data` decrypted. Power, health, USB, USB gadget and audio @7.0 were
all registered: the attempt 3 and 4 fixes work.

Blocker: system_server's `SoundTriggerMiddlewareService` waited on
`android.hardware.soundtrigger@2.0::ISoundTriggerHw/default` on its main thread. The manifest
declares soundtrigger 2.3 and `sound_trigger.primary.bengal.so` is shipped, but nothing
registered the interface: V2 lacked the passthrough `android.hardware.soundtrigger@2.3-impl`
that `android.hardware.audio.service` loads, and the interface libraries. The watchdog
restarted system_server at about 200 s of uptime.

Test without a rebuild (drive I: had 4 GB free, too little for a vendor and super
rebuild): a Magisk module `onn11_v2_soundtrigger` overlays `/vendor/lib64` with 049's
`hw/android.hardware.soundtrigger@2.3-impl.so` and `android.hardware.soundtrigger@2.1/2.2/2.3.so`,
plus `android.hardware.soundtrigger@2.0.so`, `@2.0-core.so` and `android.hardware.audio.common@2.0.so`
copied from the system side's `/apex/com.android.vndk.v33/lib64` (labelled `vendor_file`).
After a reboot: soundtrigger 2.0 to 2.3 registered, no waits, **`sys.boot_completed=1`**, the
system_server pid stable. The source fix is in `device.mk` (`android.hardware.soundtrigger@2.3-impl`),
not yet built.

Second blocker: about 120 s after `boot_completed` the device rebooted with
`reboot,opex_incremental_disable`. ColorOS BootMonitor counted crash loops of the launcher
(NullPointerException in `WidgetManagerHelper.getAllProviders`) and the weather app
(`AppWidgetManager.getAppWidgetIds` on a null object). `service check appwidget` found
nothing and `pm list features` had no `android.software.app_widgets`: V2 lacked
`/vendor/etc/permissions/handheld_core_hardware.xml`, which 049 ships. The test module got
AOSP's `frameworks/native/data/etc/handheld_core_hardware.xml` (labelled
`vendor_configs_file`); after a reboot there were 113 features, `appwidget` was found, the
launcher and weather crashes stopped and uptime passed 220 s. The source fix is a
`PRODUCT_COPY_FILES` entry in `device.mk`, not yet built.

Hardware over adb on that boot: display 1280x1840 at 90 Hz, touch (`fts_ts`, pen), 33
sensors running, Wi-Fi enabled, audio HAL status 0, 2 cameras (provider legacy/0-0 v2.5).
Bluetooth was off and not tested. Other permission files that 049 ships and V2 lacks are
not added yet (camera flash-autofocus/full/raw, hardware_keystore, light, location.gps,
proximity/step sensors, midi, ipsec_tunnels, sip.voip, device_id_attestation, qti fingerprint);
each must match hardware the device actually has.

Open from this boot (log kept locally, not committed):
- `/vendor/bin/check_keymaster` crashes (SIGSEGV) in V2's `/vendor/lib64/libcrypto.so`
  (`ASN1_item_ex_new`), called from the 049 blob `libkeymasterutils.so`
  (`parse_attestation_record`): the 049 KeyMint blobs against V2's source-built BoringSSL.
  KeyMint itself (`libqtikeymint`) uses the same libraries; check attestation and keystore.
- `/system_ext/bin/minidumpreader` (ColorOS) crashes in `readRestartInfo()`; system side.
- `vendor.qti.data.nwmgr.INwMgr` is declared but not served (2 waits, not on system_server's
  main thread).
- avc denials (excluding adb shell): zygote, system_server, system_suspend and system_app read
  `vendor_default_prop` and `vendor_system_prop`; `vendor_hal_usb_qti` searches
  `vendor_sysfs_graphics`; `find` on `default_android_hwservice` and `default_android_service`
  (system_server, surfaceflinger, cameraserver, bluetooth, radio, lmkd); bluetooth to `ISubsysService`.

### Attempt 6 (2026-12-08): rebuilt vendor, stable without overlays

The vendor side was rebuilt with both attempt 5 fixes in `device.mk` (the
`android.hardware.soundtrigger@2.3-impl` package and `handheld_core_hardware.xml`): the first
build from the `device/boe` layout, blobs re-extracted from the 049 trees, signed with the
owner AVB key. Both fixes are in `vendor.img` itself (`/etc/permissions/handheld_core_hardware.xml`,
`/lib64/hw/android.hardware.soundtrigger@2.3-impl.so`, the soundtrigger 2.0 to 2.3 and
`audio.common@2.0` interface libraries). `super-v2.sparse.img` `25cbe928` (15 partitions
verified byte-for-byte) was flashed the same way as attempt 5 (240 s); `vbmeta_b` was not
written. Before the flash the `onn11_v2_soundtrigger` test module was disabled (left on the
device with a `disable` file).

Result: adb 2 minutes after the flash, `sys.boot_completed=1` 28 s later. VNDK-less, Enforcing,
no module mounts. 113 features including `android.software.app_widgets`, `appwidget` found,
soundtrigger 2.0 to 2.3 registered from `/vendor/lib64/hw`. Uptime passed 229 s with the same
system_server pid and no BootMonitor reboot. Remaining crashes are the known
`minidumpreader` and `check_keymaster` (see attempt 5). On the attempt 5 boot touch, the camera
and turning Bluetooth on were checked on screen by the owner.

## Not covered here (release hardening)

- Flags 0 (verity and verification on) needs a `vbmeta_system` that describes the
  ColorOS system, system_ext, product and `my_*` hashtrees, signed with our key; the
  current chain uses onn.'s `vbmeta_system` key and GSI `avb_keys`.
- The real (non-dev) key, SPL exactly 2026-09-05 in the boot footer, a `user` build
  (drops the userdebug test policy and diag), and `onn11_compat` in system_ext (Phase C).
