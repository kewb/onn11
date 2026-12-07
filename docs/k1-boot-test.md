# K1 boot test: our own build of GKI 16965219 on the tablet

**What changes:** the kernel only. `boot_b` gets the image running now
(`I:\WSL\gki-flash\boot_magisk_spl.img`) with only the kernel swapped, and `system_dlkm_b`
gets zram/zsmalloc from the same build. vendor_boot, init_boot, dtbo, vbmeta, super and the
ROM are untouched (one layer at a time, AGENTS.md M6).

**Why both images:** a self-built kernel trusts only its own build-time module key. Our
`zram.ko`/`zsmalloc.ko` are signed with that key (serial checked by `scripts/k1-package.sh`).
Google's are signed with a different key (serial `11:46:BE:74:…`), so with
`MODULE_SIG_PROTECT` they would lose the protected symbols on our kernel, and ours would on
Google's. **Boot and system_dlkm always go together, including on rollback.**

**Package:** `I:\WSL\k1-test\` (`boot_k1.img`, `system_dlkm_k1.img`, `SHA256SUMS`,
`PACKAGE.txt`), built from `out/dist-r3` on 2026-12-06. Check the hashes before flashing:

```powershell
Get-FileHash I:\WSL\k1-test\boot_k1.img, I:\WSL\k1-test\system_dlkm_k1.img
```

## Preconditions (all must hold before flashing)

1. Gate 1 passes on the build being packaged (`docs/k1-gate1.md`).
2. Gate 2 (KMI ABI check) passes, or its report shows no change. **Done 2026-12-06:**
   empty diff (`docs/k1-gate1.md`, Gate 2).
3. `scripts/k1-package.sh <dist> I:/WSL/gki-flash/boot_magisk_spl.img <out>` exits 0. It proves:
   - the repack procedure (the reference image reproduced byte for byte);
   - the kernel is the only change;
   - boot SPL is 2026-09-05;
   - system_dlkm modules are signed by this kernel's key.
4. Rollback files present and their hashes recorded: `I:\WSL\gki-flash\boot_magisk_spl.img`
   and `I:\WSL\gki-flash\system_dlkm.img` (the running pair).
5. `fastboot getvar current-slot` = b, `unlocked` = yes, `snapshot-update-status` = none.

## Result: PASS (2026-12-06, owner-approved)

The tablet runs our K1 kernel with our system_dlkm on slot b.

**Before flashing.** The rollback pair was confirmed to match the device byte for byte
(`boot_b` = `boot_magisk_spl.img` `3585dc24…`, `system_dlkm_b` = `system_dlkm.img`
`eaea701c…`). Device copies are in `I:\WSL\k1-test\baseline\`.

**How it was flashed.** Fastbootd never appeared on USB after `fastboot reboot fastboot`,
and nothing had been written at that point. So:
1. `boot_b` was flashed from bootloader fastboot.
2. Booted once with Google's zram modules (they loaded; the single taint line is the
   baseline one).
3. `system_dlkm_b` was written from Android as root with `I:\WSL\k1-test\dlkm-write.sh`.
   Its safety checks:
   - single linear dm segment, exact size;
   - the expected current hash;
   - writes through a temporary mapping bounded to the extent;
   - neighbouring 1 MiB regions unchanged;
   - read-back hash.

| Check | Result |
|---|---|
| Running kernel is ours | built-in key `f3c70cc2…ae252e8f` = `dist-r3` cert SKI; `boot_b` sha256 `f064560c…` |
| `system_dlkm_b` | `b286d503…`; zram/zsmalloc load from it |
| `uname -r` | `5.15.211-android13-8-00076-gdafddb0e137a-ab16965219` |
| Modules | 284, the same names as before |
| Symbol / version / protected-symbol errors | none. The only "verification failed" line is onn.'s unsigned `qcom_apcs_ipc_mailbox`, the same as on Google's kernel |
| zram | 2 GiB swap active |
| Root | Magisk 30.7, uid 0 |
| KeyMint / storage | keystore2 and keymint-qti running, user 0 `RUNNING_UNLOCKED`, no vold/fscrypt errors |
| Display / GPU | 1280×1840 at 90 Hz, Adreno 610 GLES 3.2 |
| Audio / touch / pen | sound card present; `fts_ts` and pen input present |
| Wi-Fi / Bluetooth | scan returns 8 results, wlan0 up; BT enable succeeds |
| Kernel errors | none (`Oops`/`BUG`/`Call trace`) |

Logs: `I:\WSL\k1-test\baseline\` (`state_*.txt`, `k1_checks.txt`, `lsmod_*.names`,
`dlkm_write_*.txt`).

keystore2 logs `CANNOT_ATTEST_IDS` for Play Services (uid 10317). That is device-ID
attestation, which an unlocked device does not provide, not a kernel matter. It was not
recorded on Google's kernel, so compare it if attestation matters.

**Still for the owner to check:** the lock-screen PIN/pattern after a reboot, the camera,
and audio playback.

## Flash (as done, since fastbootd does not enumerate on this PC)

```powershell
$FB = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\fastboot.exe"
& $FB flash boot_b I:\WSL\k1-test\boot_k1.img     # from bootloader fastboot
& $FB reboot
# in Android, as root (files staged in /data/local/k1rb):
#   sh /data/local/k1rb/dlkm-write.sh /data/local/k1rb/system_dlkm_k1.img eaea701c91fec74c8175c8d1f6296b8f9e99ca9f70b65c51316f5d56306eeac1
# then reboot
```

## Checks after boot

| Check | Expect |
|---|---|
| `uname -r` | `5.15.211-android13-8-00076-gdafddb0e137a-ab16965219` (same string as Google's) |
| `lsmod \| wc -l` | 284 modules, the same set as `I:\WSL\gki-flash\lsmod_after.txt` |
| `dmesg \| grep -iE "Unknown symbol\|disagrees about version\|module verification failed\|protected symbol"` | nothing |
| `cat /proc/swaps`, `lsmod \| grep -E "zram\|zsmalloc"` | zram active |
| `su -c id` | uid=0 (the Magisk ramdisk is unchanged) |
| Lock screen PIN/pattern, then an app that uses keystore | both work (KeyMint still at boot SPL 2026-09-05) |
| `I:\WSL\gki-flash\verify.sh`, `wifi.sh`, `gpu.sh` | same results as the Google kernel |
| display, touch, Wi-Fi, Bluetooth, audio, camera | work as before |

## Rollback (restores the previous pair exactly)

Both rollback images are staged on the tablet in `/data/local/k1rb` (root-only), along
with `dlkm-write.sh`.

1. In Android, as root: `sh /data/local/k1rb/dlkm-write.sh /data/local/k1rb/system_dlkm_google.img b286d5036fc80bfa486be1a4be0553d860f728d2a28bc23c015f2aea0d6c2a13`
   (it refuses unless the partition holds the K1 image). Then `reboot bootloader`.
2. From bootloader fastboot:
   ```powershell
   & $FB flash boot_b I:\WSL\gki-flash\boot_magisk_spl.img
   & $FB reboot
   ```

If the K1 kernel ever fails to boot, do step 2 first. Google's kernel then boots with our
zram modules (Google's loaded on our kernel the same way), and step 1 runs afterwards.
Slot a is marked unbootable, so a failed boot stays on slot b, where the bootloader is
reachable with power + volume down.

Never use `rollback\boot_b_ORIGINAL_old-SPL_do-not-flash.img` or
`~/android/gki-16965219/flash/boot_magisk.img`: both carry boot SPL 2024-11-05.
