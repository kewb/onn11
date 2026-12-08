# TWRP debug recovery

**Status: working on the device (2026-12-08).** TWRP 3.7.1 (twrp-14.1) boots from `recovery_b`.
Display, touch and root adb work. `recovery_a` is still stock.

- Device tree: [kewb/android_device_boe_onn11tabletpro](https://github.com/kewb/android_device_boe_onn11tabletpro)
  (private), checked out at `~/android/android_device_boe_onn11tabletpro`. It is copied to
  `device/boe/onn11TabletPro` in the TWRP tree. Its README covers the image layout, the device
  quirks, building and installing.
- TWRP source: `~/android/twrp` (minimal manifest, twrp-14.1).
- Build here: `scripts/twrp-build.sh` → `out/twrp/recovery_twrp.img`. It calls the repo's
  `scripts/build.sh` and checks the header against the 12-05 stock dump.
- Images and rollback on Windows: `I:\WSL\twrp\` (`recovery_twrp.img`, and
  `rollback\recovery_b_stock-20261205.img`, sha256 `d219e899…`). The live `recovery_b` matched that
  hash before the first flash.

## Use

```powershell
adb reboot recovery
adb pull /tmp/onn11-logs     # previous boot: pstore, cmdline, bootconfig, reboot reason, dmesg
adb pull /tmp/recovery.log
```

Rollback:

```powershell
fastboot flash recovery_b I:\WSL\twrp\rollback\recovery_b_stock-20261205.img
```

Never use TWRP's *Install Recovery Ramdisk* or *Flash current TWRP*. Both rewrite `boot_b` (K1
kernel `f064560c…`, KeyMint-bound boot SPL 2026-09-05).

## Test log (2026-12-08)

Pre-checks: `boot_b` = K1 `f064560c…`, `recovery_b` = stock `d219e899…`, `vendor_boot_b` = live
`d2cf0020…`, unlocked, slot b, `snapshot-update-status: none`.

1. `fastboot boot` of K1 kernel + TWRP ramdisk: the bootloader accepted it, but Android booted.
   dmesg showed `magiskinit: First Stage Init`, so the ramdisk came from `init_boot`. Not usable
   on this bootloader.
2. Flashed `recovery_b` (owner-approved). TWRP restarted every 5 s and only the onn logo showed:
   SELinux enforcing, `FORTIFY: fgets: null FILE*` on `/etc/additional.fstab`. The recovery
   policy also denies init `setenforce`. Fix: `permissive recovery;` in the recovery-only policy.
3. adb dropped when the UI started: TWRP switched to `mtp,adb`, which has no configfs rule.
   Fix: adb-only USB (no MTP, no legacy `android_usb` rc).
4. Picture upside down. The panel is mounted 180° (DTBO). `TW_ROTATION` rotates only the picture,
   and `fts_ts` touch is already upright. Fix: `TW_ROTATION := 180`, no touch flip. Earlier
   rotation tests were confused by a build bug: TWRP's relink step had kept the first build's
   `libminuitwrp.so` in every image. The build script now clears the recovery root each time.

Recovery `recovery_b` was flashed 5 times in total, all with owner approval.

## Phase 2 (2026-12-08, device repo 7e76566)

Flashed `recovery_b` eight more times (owner-approved for recovery_b only); current image
`I:\WSL\twrp\recovery_twrp.img` sha256 `0e9f41a9...`, previous v1 kept as `recovery_twrp-v1.img`.
ecovery_twrp.img` sha256 `0e9f41a9...`, previous v1 kept as `recovery_twrp-v1.img`.

- All super partitions incl. the ColorOS `my_*` set mount read-only; `/metadata` now stays `ro`.
- logd, servicemanager, hwservicemanager and the health HAL run: `adb logcat` works, battery shows.
- QTI boot HAL (built from source) loads. fastbootd works via `adb reboot fastboot`:
  `current-slot b`, `slot-unbootable:a yes`, `slot-successful:b no`, `snapshot-update-status none`,
  `slot-count 3` (odd, from the QTI HAL; harmless for reads). No slot switch was performed.
- pstore was empty again after the fastbootd round trip: ramoops does not survive here.
- Key material backed up from Android before any decryption work:
  `~/android/backup/onn11-keys-20261208/` (metadata partition dump + `/data` key dirs, SHA256SUMS).

## Not yet

- `/data` decryption (FBE + metadata `wrappedkey_v0`, QTI KeyMint/qseecomd in recovery).
- pstore surviving a warm reset is still unverified. The pstore dir was empty after a clean reboot,
  as expected.
- Slot switching is untested (GPT write; needs owner approval). No MTP.
