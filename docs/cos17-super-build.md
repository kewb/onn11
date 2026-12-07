# ColorOS 17 super image — first build

Status: **super (10 GiB) and a patched vendor_boot_b are built and verified offline; vbmeta_b already has verification disabled. Ready to flash on owner approval. Nothing flashed yet.**

## Tools

- `scripts/build-lptools.sh` builds AOSP `lpmake` and `lpunpack` from pinned source (`platform-tools-34.0.4`, android.googlesource.com). It links against Ubuntu's matching AOSP runtime libraries, so it needs no sudo and no prebuilt binaries. The pin is recorded in `config/tools.lock.json`.
- `scripts/lpmeta.py` is an independent liblp reader written from `metadata_format.h`. It checks:
  - geometry, header and table SHA-256 for every metadata copy;
  - that each slot's primary copy equals its backup;
  - extent bounds and overlaps;
  - optionally, each partition's bytes against its source file.

  It was cross-checked on the live 6 GiB super dump and agrees with the tablet's own `lpdump`. That dump also showed metadata slot 2 still holds older stock `_a` metadata.

## Build

```bash
python3 scripts/plan-lp-metadata.py reports/physical-super-live-2/lpdump-all.txt reports/cos17-userspace-audit.json \
  --layout separate --size-gib 10 \
  --image system=work/cos17-userspace/system.img ...   # 11 donor + 4 onn. hardware images
  --build out/super-10g/super.img --output out/super-10g/report.json
```

Result: `out/super-10g/super.img`, a raw 10 GiB image with 7.2 GiB of data.

| | |
| --- | --- |
| Metadata | v10.2, 3 slots × 64 KiB, `virtual_ab_device`. All 6 copies valid and identical. |
| Groups | `qti_dynamic_partitions_a` and `_b`, each with a maximum of 10,733,223,936 B (10 GiB − 4 MiB, as stock) |
| Populated slot | **`_b`**, the active slot holding the verified 049 boot chain. All `_a` partitions are declared empty. |
| Donor (ColorOS 17, OnePlus Pad 4) | system, system_ext, product, and 8 × my_* (EROFS, payload-verified) |
| onn. hardware (049, dumped from the device) | vendor, odm, vendor_dlkm, system_dlkm (ext4) |
| Verification | All 15 partitions are byte-identical to their sources inside the image |

The image uses 1 MiB block-device alignment (lpmake default). Stock records 4096 B. Extents are 1 MiB-aligned either way.

## Compatibility findings

| Check | Result |
| --- | --- |
| onn. vendor FCM target-level | `7` (vendor SDK 33, `ro.board.api_level=33`) |
| Donor framework compatibility matrices | Includes `compatibility_matrix.7.xml`, so level 7 is still supported by the Android 17 framework. A full `checkvintf` has not been run. |
| SELinux platform → vendor mapping | Donor ships `mapping/33.0.cil` and `33.0.compat.cil` |
| Kernel EROFS | `CONFIG_EROFS_FS=y`, with ZIP (LZ4), ACL and security xattrs. **LZMA is off.** |
| Donor EROFS compression | All 11 images are LZ4 with `big_pcluster`/`compr_cfgs` (incompat, supported since 5.13). `xattr_filter` is compat-only. **The kernel can mount them.** |

## Before it can boot

1. **First-stage fstab (in `vendor_boot_b` ramdisk).**
   - The onn. fstab declares `system`, `system_ext` and `product` as **ext4** only, so EROFS lines must be added (fs_mgr accepts duplicate entries with different fs types).
   - It has no `my_*` entries. Either add one per `my_*` partition (`logical,first_stage_mount,slotselect`), or fold the `my_*` trees into `system` and keep only the system/system_ext/product lines.
   - Only the vendor_boot ramdisk copy matters for `first_stage_mount` entries, so the `vendor` image stays untouched.
2. **AVB.**
   - `system`, `system_ext` and `product` are verified with `avb=vbmeta_system` and GSI keys. The donor images carry OnePlus hashtree descriptors that this device's `vbmeta_system` does not describe.
   - Plan: flash `vbmeta_b` with verity and verification disabled (allowed because the device is unlocked). A modified `vendor_boot` also needs this.
3. **Donor `vendor_boot` reference.** It mounts `/my_*` early and overlays onto `/product`. Those mount points and options need copying into the onn. fstab.
4. **Runtime.** OPLUS framework services expect OPLUS vendor HALs. That is the main bring-up risk once it boots: boot loops in `system_server`, missing `vendor.oplus.*` interfaces, and properties.

## Next steps

1. Extract the onn. 049 `vendor_boot_b` (from the raw backup), add the EROFS and `my_*` first-stage fstab lines, and repack it.
2. Prepare `vbmeta_b` with verification disabled.
3. Flash order, once approved:
   - Flash `super`, which overwrites DerpFest; keep the `out/restore-current` and DerpFest images for rollback.
   - Flash `vendor_boot_b` and `vbmeta_b`.
   - Format `userdata`.
   - Capture logcat over ADB from the first boot.

## Update 2026-12-05 — boot images prepared (offline)

### vbmeta_b: no change needed
`avbtool info_image` on the device's `vbmeta_b` shows **Flags: 3** (verity and verification already disabled, presumably since the DerpFest install). Chained `vbmeta_system`, the `vendor_boot` hash and the logical-partition hashtrees are therefore not enforced. It is left untouched.

### vendor_boot_b: first-stage fstab patched
- Source: the device's own 049 `vendor_boot_b` (raw backup, `e7f2e523…`).
- `scripts/vendor_boot.py` is a header-v4 repacker. It rebuilds the original image **byte-for-byte** (round-trip proven) and edits the cpio in place, so every other ramdisk entry keeps its owner, mode, inode and mtime.
- `scripts/patch-fstab.py` only **adds** lines to `first_stage_ramdisk/fstab.default` and `fstab.emmc`. Nothing existing changes.
  - It adds an EROFS line after the ext4 lines for system, system_ext and product, keeping the onn. flags.
  - It adds eight EROFS `my_*` lines (`wait,slotselect,logical,first_stage_mount,nofail`).
- AVB hash footer: regenerated with the original salt and fingerprint property. The same command reproduces the original partition byte-for-byte. The new digest is `b95bba18…` and was verified manually.
- Output: `out/vendor-boot-cos17/vendor_boot_b.img` (100,663,296 B, `d2cf0020…`). Both fstabs read back from it match the patched files.

### super
`out/super-10g/super.sparse.img` (7.2 GiB, `f5484f69…`) expands to the identical raw image (`5f828165…`).

### Flash plan (not executed; needs owner approval)
1. `adb reboot bootloader`. Confirm `current-slot: b` and `partition-size:super 0x280000000`.
2. `fastboot flash vendor_boot_b out/vendor-boot-cos17/vendor_boot_b.img`
3. `fastboot reboot fastboot` (fastbootd), then `fastboot flash super out/super-10g/super.sparse.img`. In bootloader mode instead, the raw `super` partition can be flashed directly with the sparse image.
4. `fastboot -w`, or erase userdata and metadata. ColorOS cannot start on DerpFest's data.
5. `fastboot reboot`, then capture `adb logcat` and `dmesg` from the first boot if ADB comes up.

**Rollback to DerpFest:**
- Flash `~/android/backup/onn11-raw-20261205T200758Z/partitions/vendor_boot_b.img` and `~/android/backup/onn11-raw-20261205T200758Z/partitions/super.img`. The 6 GiB metadata works inside the 10 GiB partition, as already shown on this device.
- Erase userdata and metadata.

The patched `init_boot_b` (Magisk) stays as is.

## Update 2026-12-06 — boot test 1: result and root cause

### What was flashed and what happened
- **Flashed:** `vendor_boot_b` (patched fstab), the 10 GiB ColorOS `super`, and a diagnostic Magisk `init_boot_b`. `metadata` and `userdata` were erased.
- **Symptom:** the onn. logo for about 5 minutes, no USB at all, then init rebooted into stock recovery. Recovery ADB is useless there: its shell aborts on an SELinux context error, and pulling files returns "Permission denied".

### How the logs were captured
- **The logger** (`scripts/init_boot_diag.py`; `out/init-boot-diag/`): a Magisk `overlay.d` rc plus a script. Every 15 s it wrote getprop, mounts, ps, dmesg and logcat to the unused 64 MiB `logdump` partition.
- **The copy:** after rolling back, the auto-root `init_boot` (`out/init-boot-root/`) copied `logdump` to `/data/local/tmp/onn11` on first boot.
- **Saved logs:** `reports/cos17-boot1/` (`logdump.bin`, `logdump-text.txt`).

### Root cause: no VNDK v33 APEX
```
linkerconfig: Unable to access VNDK APEX at path: /apex/com.android.vndk.v33
linkerconfig: Check failed: !"undefined var" SANITIZER_DEFAULT_VENDOR is not defined
linkerconfig terminated by signal 6
init: failed to execute linkerconfig
```
- **The trigger:** the onn. vendor reports `ro.vndk.version=33` (vendor API 33). The Android 17 donor `system` has no `com.android.vndk.v33` APEX: VNDK is deprecated, and the Pad 4 vendor does not need it.
- **What follows:** linkerconfig aborts, so no linker namespace config exists. Every vendor and system daemon then exits with status 1 in a loop (`logd`, `vold`, `vendor.keymint-qti`, `vendor.qseecomd`). `/data` never mounts, and init falls back to recovery.
- **What worked:** first-stage mount (all EROFS `my_*`, system, system_ext and product mounted) and SELinux. Second-stage init and apexd-bootstrap ran.

### Fix candidate
- **Add the APEX:** put `com.android.vndk.v33.apex` (on the device in the DerpFest GSI's `/system/apex`, 47.7 MB) into the ColorOS `system` image under `/system/apex/`. This means rebuilding that EROFS image.
- **Then re-check:**
  - whether Android 17 linkerconfig still accepts a VNDK v33 vendor;
  - the other gaps logged above: OPLUS rc files referring to missing `/odm` paths, `vendor_saures` GID, `ro.vendor.qti.soc_model`.

### Rollback (done)
- **DerpFest restored:**
  - flashed `out/restore-current/super.sparse.img` (img2simg of the backup `super.img`, because raw 6 GiB made fastboot hit `bad_alloc`) and the backup `vendor_boot_b`;
  - erased `metadata` and `userdata`;
  - flashed `init_boot_b` = `out/init-boot-root/init_boot_b-root.img`.
- **What the auto-root `init_boot` does:**
  - Magisk plus `ro.adb.secure=0`, so ADB has no authorization prompt;
  - su is pre-granted to the adb shell (uid 2000);
  - `logdump` is copied on boot.
- **Revert to plain Magisk:** `work/magisk-patch/init_boot_b-magisk-30.7.img`.

## Update 2026-12-06 — test 2 build: VNDK v33 added (offline, not flashed)

### `system_ext`
- **Change:** `com.android.vndk.v33.apex` (`31ff4ae8…`, from the DerpFest GSI's `/system_ext/apex`) is added at `/system_ext/apex/`. It is `root:root 0644` and labelled `u:object_r:system_file:s0`, the same label its sibling APEXes use.
- **Tool:** `scripts/erofs-add-files.py`, which needs no root:
  1. Mounts the donor image with `erofsfuse`. This is Ubuntu's `erofsfuse` and `libfuse2t64` 1.7.1 package, unpacked into `tools/erofsfuse-deb`.
  2. Writes a PAX tar with numeric owners, modes, mtimes and `SCHILY.xattr.*`.
  3. Runs `mkfs.erofs --tar=f -zlz4hc,12 -C262144`, keeping the donor UUID.
  4. Re-mounts the result and compares every entry: type, owner, mode, size, mtime, link target, xattrs and SHA-256.
- **Result:** all 3,287 entries are verified. Output: `out/cos17-vndk/system_ext.img`, 878,620,672 B, `07b1e2a9…`.

### `super`
- **Build:** `out/cos17-vndk/super.img` (`7a44bd18…`). The other 14 partitions came from `lpunpack` of `out/super-10g/super.img`; the `system_ext` from that unpack matched the donor image byte-for-byte before it was replaced.
- **Checks:** all 6 metadata copies are valid, and all 15 partitions are byte-identical to their sources.
- **Sparse image:** `super.sparse.img` (`81478186…`) expands back to the exact raw image.

### Diagnostic `init_boot_b` v2
- **Change:** the logger now writes with `bs=4096 conv=notrunc,sync,fsync`. In test 1, the first pages of `logdump` kept pass 1 while later pages had pass 17.
- **File:** `out/init-boot-diag/init_boot_b-diag.img` (`d989edb7…`).

### Test 2 flash plan (needs approval)
1. Flash `init_boot_b` with the diag v2 image.
2. Flash `vendor_boot_b` with `out/vendor-boot-cos17/vendor_boot_b.img`.
3. Flash `super` with `out/cos17-vndk/super.sparse.img`.
4. Erase `metadata` and `userdata`, then reboot.

The rollback is as before. DerpFest `super` is in `out/restore-current/super.sparse.img`.

## Update 2026-12-06 — test 2 result: ColorOS 17 boots

- **Flashed:** diag v2 `init_boot_b`, the patched `vendor_boot_b`, and `out/cos17-vndk/super.sparse.img`. `metadata` and `userdata` were erased (the `metadata` erase took 468 s).
- **ADB:** up 60 s after reboot. `ro.build.display.id` = `OPD2514_17.0.1.200(EX01)`, Android 17.
- **Boot timeline** (`boot_progress_*`, ms):
  - Zygote starts at 35,753; `system_server` at 42,844; PackageManager is ready at 54,166.
- **System server restart:** `system_server` restarted once (pid 2309 → 4901). The cause was not in the logcat buffer by the time it was read.
- **Boot completed:** `boot_progress_enable_screen` at 276,935; `sys.boot_completed=1` at about 300 s uptime.
- **Foreground at boot complete:** the ColorOS setup wizard (`com.coloros.bootreg/.settings.activity.GuidePage`).
- **`/data`:** mounted, `ro.crypto.state=encrypted` (FBE on the onn. metadata key path), 43 GB.
- **Known noise:**
  - Media services are restarting: `media`, `mediadrm`, `mediaextractor`, `vendor-qti-media-c2-hal-1-0`, `wfdhdcphalservice`.
  - Some init children abort.
  - `minidumpreader` segfaults.
- **Logs:** `reports/cos17-boot2/`.

### Test 2: why the setup wizard is slow (logcat `reports/cos17-boot2/logcat-wiz2.txt`)

**Load:**
- The load average is about 8 on 8 cores, and RAM is close to full: 3.7 GB total, about 540 MB already in swap.
- `servicemanager` uses about 90 % of a core and `init` about 34 %.

**The loop:** OPLUS framework code keeps asking for vendor HALs that the onn. vendor does not have. Every request is denied (`default_android_service`). In 38 s of log:

| Requests | Service |
|---:|---|
| 1,328 | `vendor.oplus.hardware.charger.ICharger/default` (`OplusBatteryServiceFeature: getIChargerService fail`, in a retry loop in system_server) |
| 153 | `vendor.oplus.hardware.performance.IPerformance/default` |
| 77 | `vendor.oplus.hardware.urcc.IUrcc/default` |
| 76 | `vendor.qti.qspmhal.IQspmhal/default` |
| 15 | `vendor.qti.hardware.perf2.IPerf/default` |
| 12 | `vendor.oplus.hardware.cryptoeng.ICryptoeng/default` |
| 11 | `vendor.oplus.hardware.communicationcenter.IDmtpService/default` |

**Other failures:**
- Camera: the camera service is unavailable, and `com.oplus.camera` crashes with `NoClassDefFoundError: com.oplus.ocs.camera...CameraAdapterUtils`.
- Media: the media services keep restarting.

**Setup wizard:** no crash was logged. It moved from WelcomePage to GuidePage, then LanguagePage, then AgreementPage. It just takes several seconds per page.

**Next step:** find in the donor `services.jar` / OPLUS framework jars what gates `OplusBatteryServiceFeature`'s ICharger retry, and the other HAL lookups. Then either turn those features off (feature flags or props) or provide stub services.
