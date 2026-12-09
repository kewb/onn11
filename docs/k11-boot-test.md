# K1.1 boot test: December ACK update, MGLRU and lz4 zram by default

**Result: PASS (2026-12-09).** The tablet runs our K1.1 kernel and system_dlkm on slot b.

## What changed from K1

Kernel branch `onn11-k1.1` in the K1 build tree (`common/`), on top of Google's
`android13-5.15-2026-12` (`b2db35955f70`):

| Commit | Change |
|---|---|
| `346d7c46703d` | kheaders: dereference Bazel sandbox symlinks (the K1 patch, now committed) |
| `8d5dbfad991f` | gki_defconfig: `CONFIG_LRU_GEN_ENABLED=y`, `CONFIG_ZRAM_DEF_COMP_LZ4=y` |

Release: `5.15.223-android13-8-03917-g8d5dbfad991f` (was 5.15.211). Built with
`tools/bazel run --config=release //common:kernel_aarch64_dist -- --dist_dir=out/dist-k11`.

K1 Gate 1 (identity with Google's build) no longer applies. Its replacements:

- **KMI gate** (`scripts/kernel-kmi-gate.sh`, base K1 `dist-r3`): PASS. All 8652 symbols
  the K1 kernel exports are kept with identical CRC and namespace; 52 added, none removed;
  KMI generation android13-8; system_dlkm module set zram.ko, zsmalloc.ko. `.config`
  differences: the two options above, plus the 2026-12 branch's own additions
  (`ANDROID_WRAPFD`, `CRYPTO_HCTR2`, `CRYPTO_POLYVAL(_ARM64_CE)`, `CRYPTO_XCTR`, and
  the `CAN_ESD_USB2` rename).
- **Gate 2** (`//common:kernel_aarch64_abi_dist`, `out/abi-k11`): PASS. All 7 reports in
  `abi_diff` empty, `KMI_ENFORCED=1`. Its `vmlinux.symvers` is identical to `dist-k11`'s.

## Package and flash

`scripts/k1-package.sh out/dist-k11 I:/WSL/k1-test/boot_k1.img I:/WSL/k11-test`, files
renamed to `boot_k11.img` (sha256 `bbef14f9…`) and `system_dlkm_k11.img` (`44556fe7…`).
The reference was checked first: boot_b read back byte-identical to `boot_k1.img`. Only
the kernel changed; boot SPL stays 2026-09-05. Module key serial `16:C0:13:A2:…`.

Owner-approved, 2026-12-09:

1. In Android, as root: `sh /data/local/k11/dlkm-write.sh /data/local/k11/system_dlkm_k11.img b286d503…`
   (the partition held the K1 image), then reboot to the bootloader.
2. `fastboot flash boot_b I:\WSL\k11-test\boot_k11.img`, `fastboot reboot`.

## Checks after boot

| Check | Result |
|---|---|
| `uname -r` | `5.15.223-android13-8-03917-g8d5dbfad991f` |
| Modules | 284, the same set as on K1 |
| Symbol / version / protected-symbol errors | none; only onn.'s unsigned `qcom_apcs_ipc_mailbox` notice, as before |
| Oops / BUG / call trace | none |
| zram | lz4 by default, 2 GiB swap active |
| MGLRU | `0x0001` (ColorOS writes 0 at post-fs-data; `service.sh` turns it back on) |
| Root | Magisk, uid 0 |
| KeyMint / storage | keystore2 and keymint running, user 0 `RUNNING_UNLOCKED` |
| Display / GPU | 1280×1840 at 90 Hz, Adreno 610 GLES 3.2 |
| Audio / touch / pen | sound card present; `fts_ts` and pen input present |
| Wi-Fi | scan returns 9 networks. Not connected: no network is saved, and the device clock already read 2026-01-01 on K1 before the flash (no network time), so this predates K1.1 |
| Bluetooth | enable succeeds (state ON), restored to off |
| Verified boot | orange, slot b |

**Still for the owner to check:** joining a Wi-Fi network, lock-screen PIN/pattern after a
reboot, camera, audio playback.

## Rollback to K1

Staged on the tablet in `/data/local/k11` (root-only) with `dlkm-write.sh`.

1. In Android, as root: `sh /data/local/k11/dlkm-write.sh /data/local/k11/system_dlkm_k1.img 44556fe7f1268180e15bba93b24bd44362a3e509b1b245606dac9f52e7268457`,
   then `reboot bootloader`.
2. `fastboot flash boot_b I:\WSL\k1-test\boot_k1.img`, `fastboot reboot`.

If K1.1 ever fails to boot, do step 2 first (power + volume down reaches the bootloader);
K1 then boots without zram, since system_dlkm holds modules under the K1.1 release
directory, and step 1 runs afterwards.
