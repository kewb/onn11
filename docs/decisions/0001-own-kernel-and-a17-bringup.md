# Proposal: our own kernel, and one coherent Android 17 / ColorOS 17 stack

onn. 11 Tablet Pro (`onn11TabletPro`, SM6225 "khaje", Adreno 610, 3.7 GB RAM). Written 2026-12-06 from local evidence in `~/android/onn11`, `~/android/gki-*`, `~/android/{sapphire,xun}-OS2.0.*` and `I:\WSL\gki-flash`, plus the upstream sources listed at the end. Nothing here has been built or flashed. Anything not checked is marked **UNKNOWN**.

## 1. Recommendation in short

1. **Kernel: build our own kernel from Android Common Kernel source, but keep the KMI. Call this path K1.** We own the source, config, compiler flags, patches and the module signing key. Google's GKI binary is no longer shipped; it becomes only the ABI contract our build must meet. A fully non-GKI kernel (K2) depends on one test that hasn't been run: every loaded vendor `.ko` must be rebuildable from source. Source is confirmed for only part of the 284 modules (§3.4), and the onn.-specific touch, panel, charger, fuel-gauge and amplifier drivers have none found yet. K2 therefore stays a conditional track, not the plan.
2. **Vendor: no newer SM6225 vendor is known to exist.** Both Redmi vendors already downloaded are Android 13 / API 33 / FCM 7, the same as onn. 049. They also carry the same QTI HAL set, so swapping vendors gains nothing. Keep the onn. vendor and patch it reproducibly. The Redmi 15 4G (`creek`) launched on Android 15 in 2025 and still ships vendor API 33 (§4.3), so a newer binary vendor for this SoC does not exist. The real way to "update the vendor" is to **build one from source** on the creek LineageOS 23.2 template, with onn. blobs for the closed parts (§4.5c). Porting the drivers to a 6.x kernel is possible but is the last track: it needs every module's source first (§4.5a).
3. **"Not fragmented" = one reproducible image set with no Magisk.** Today the port works through a Magisk module, bind mounts, runtime props, `resetprop` and a stub jar. All of that moves into baked partitions: patched vendor, system_ext/product/my_* overlays, our own kernel, a clean `init_boot`, and vbmeta signed with our own key. §5 maps every current hack to its permanent home.

## 2. Where things stand (evidence)

| Layer | Now | Source |
|---|---|---|
| Kernel | Google GKI `5.15.211-android13-8-…-ab16965219` (2026-09_r6), byte-identical to Google's build, plus Magisk ramdisk | `gki-flash/FLASH.md`, `after.txt` |
| Boot SPL | boot `security_patch` 2026-09-05. KeyMint is bound to it, so **no boot image older than this may be flashed** | `FLASH.md` |
| KMI | android13-5.15, KMI gen 8, `MODVERSIONS`, `MODULE_SIG_PROTECT=y`, `MODULE_SIG_FORCE` off, 4 KB pages | live `config.gz` |
| Modules | 284 loaded. Vendor modules are unsigned; they load "tainted" and pass the CRC check | `lsmod_after.txt`, `baseline.txt` |
| Vendor | onn. `049`, Android 14 build on vendor API 33, VNDK 33, FCM target 7, vendor patch 2025-05-05 | `docs/device-facts.md` |
| System | ColorOS 17 (OnePlus Pad 4 donor) + `com.android.vndk.v33` added to system_ext | `docs/HANDOVER-2026-12-06.md` |
| Glue | Magisk module `onn11_cos_port`: props, `onn11compat.jar` (OPLUS AIDL stubs), sepolicy.rule, VINTF/rc overlays, 4 bind mounts, runtime sysfs writes | `port/magisk/onn11_cos_port` |
| AVB | `vbmeta_b` flags=3 (verity and verification off) | `docs/cos17-super-build.md` |

### Upstream facts that shape the plan

- **android13-5.15 is supported for Android 17.** Google's compatibility matrix lists it for Android 17. Only the 5.10 lines are marked "not supported in Android 17 QPR1 or higher". The branch EOL is **2028-07-01**. The newest release branch, `android13-5.15-2026-12` (5.15.223), has no builds yet. Staying on 5.15 is therefore legitimate, not a stopgap. ([android-common](https://source.android.com/docs/core/architecture/kernel/android-common), [5.15 release builds](https://source.android.com/docs/core/architecture/kernel/gki-android13-5_15-release-builds))
- **VNDK v33 on system is supported.** VNDK is deprecated from Android 15, but Google keeps "VNDK APEXes with VNDK version 14 or lower, which are required to support existing vendor images". Shipping `com.android.vndk.v33` in system_ext is that mechanism, not a hack. ([VNDK](https://source.android.com/docs/core/architecture/vndk))
- **Vendor API 33 under an Android 17 framework is outside the usual 3-release GRF window.** It boots because the donor still ships `compatibility_matrix.7.xml` and `mapping/33.0.cil`. Google's docs don't promise this works, so a full `checkvintf` run is required (§6, phase B).

## 3. Kernel: building our own

### 3.1 Options

| | What it is | Verdict |
|---|---|---|
| K0 | Google's GKI binary (today) | Works, but we can't change anything |
| **K1** | **Our own build of ACK `android13-5.15`, KMI-compatible with gen 8** | **Recommended.** All vendor modules keep loading |
| K2 | Fully downstream / non-GKI kernel, all modules rebuilt from source, KMI free | Only if every vendor `.ko` has source (§3.4). One binary-only module forces K1 |
| K3 | Mainline Linux (postmarketOS SM6225 fork) | Rejected for ColorOS: no KGSL, no Android vendor HALs ([pmOS package](https://pkgs.postmarketos.org/package/main/postmarketos/aarch64/linux-postmarketos-qcom-sm6225)) |
| K4 | Move to android14-5.15 / android14-6.1 | Rejected: different KMI, so all 284 binary modules break |

### 3.2 K1 baseline: reproduce first, then change

1. **Pin the exact source.** Fetch `manifest_16965219.xml` from that build's artifacts on ci.android.com (`kernel_aarch64` target), then `repo init -m` against it. Don't guess tags: the earlier manifest-tag lookup returned 404 (`docs/kernel-source-investigation.md`). Use the prebuilt Clang in the manifest, not the host Clang.
2. **Build with Kleaf**, matching Google's target: `tools/bazel run //common:kernel_aarch64_dist`.
3. **Gate 1, identity.** Kernel release string, `.config` and `vmlinux.symvers` must match `~/android/gki-16965219/vmlinux.symvers`, including every CRC. Also diff `abi_symbollist`.
4. **Gate 2, ABI.** Run Kleaf's STG ABI check (`//common:kernel_aarch64_abi` / `stgdiff`) against Google's ABI representation for the branch.
5. **Our signing key.** A self-built kernel embeds a new module key. With `MODULE_SIG_PROTECT`, unsigned modules can't use protected symbols. So `system_dlkm` (zram, zsmalloc) must be rebuilt and signed in the same build, then shipped together with the kernel. Vendor modules are unsigned today and are not affected.
6. **Package.** Use the same steps as `boot_magisk_spl.img`: header v4, 96 MiB, AVB footer, `com.android.build.boot.security_patch` ≥ **2026-09-05**, onn. DTB/DTBO and vendor_boot untouched.
7. **Boot test on stock-state userspace first, one layer at a time.** Don't change the kernel and the ROM in the same boot (`AGENTS.md` M6). Rollback is `rollback/boot_b_old-kernel_spl.img`.

### 3.3 What we can optimize, and what we can't

**Fixed by the binary vendor modules (would break them silently or loudly):**
- `CONFIG_HZ=250`: compiled into module timing code.
- `CONFIG_NR_CPUS=32`: sets cpumask size.
- The preemption model (`PREEMPT=y`), `MODVERSIONS`, and any change to exported struct layout or exported function signatures.
- `CFI_CLANG` and `SHADOW_CALL_STACK`: these are ABI-affecting, and `AGENTS.md` requires keeping hardening.
- `KASAN_HW_TAGS=y` stays. It is inert on A73/A53 (no MTE), so removing it buys nothing measurable and risks layout changes.

**Changeable, roughly in order of expected value.** No gains are claimed until `bm.sh` data exists. So far the measured wins came from userspace: turning blur off took launcher frames from 18 to 9 ms.
1. **zram + zsmalloc: fully ours.** They are modules in `system_dlkm`, which we now build and sign. Candidates are backporting zram multi-compression/recompression and zsmalloc improvements, and making lz4 vs zstd per-stream tunable. RAM is the measured limit: about 1 GB in zram within 3 minutes of boot.
2. **MGLRU on from boot** (`CONFIG_LRU_GEN_ENABLED=y`), replacing the runtime write in `service.sh`. This does not touch the KMI. Also review non-exported mm reclaim fixes from later 5.15/6.1 stable releases.
3. **Compiler:** tune for A73/A53 (`-mcpu=cortex-a73.cortex-a53`-class) on vmlinux, keeping full LTO, which is already on. Verify that it doesn't change the calling convention or the CFI type hashes, and run Gate 1/2 again after the change.
4. **Debug overhead:** check `SCHED_DEBUG` and `SLUB_DEBUG` (runtime-off by default). Keep pstore/ramoops and the watchdogs.
5. **Scheduler: `sched_walt` is a vendor module, not in-kernel.** Tuning the scheduler beyond its sysfs knobs means rebuilding `sched_walt.ko` from CLO/MiCode source against our kernel. That puts it in bucket (b) below.
6. **Stable merges:** follow `android13-5.15` monthly; the 2026-12 branch, 5.15.223, is the next one.

Every patch must pass Gate 1 (symvers/CRC) and Gate 2 (STG) or it is rejected. Each patch series also records its motivation, origin, ABI result and measurements (`AGENTS.md` M7).

### 3.4 The K2 test: can every module be rebuilt?

onn. loads **284** modules. Name matches against Xiaomi SM6225 firmware show which ones exist in Xiaomi builds. **A matching name does not prove the source is published.**
- The Redmi 15 4G (`creek`) ships **266** of them (§4.3).
- The Redmi Note 13 4G (`sapphire`) ships 190 in vendor + vendor_dlkm (its vendor_boot isn't extracted).

Source confirmed so far, from MiCode `creek-v-oss` (same android13-5.15 / KMI 8 / Clang as onn.):
- **(b1) in-tree, first stage:** **80** of onn.'s modules appear in the tree's `modules.list.msm.creek` (clocks, pinctrl, RPM, GLINK/SMEM, IOMMU, UFS and others).
- **Also in the tree:** the Richtek `tcpc` / RT1711H USB-PD stack and `leds-aw2016`.
- **(b2) Qualcomm techpacks, not in that tree:** audio `*_dlkm`, `msm_drm` (display), `camera`, `msm_kgsl`, video, WLAN/CNSS, BT. Source has to come from the matching CodeLinaro (CLO) opensource vendor repos at a tag matching `Divar.LA.3.0.1`. **UNKNOWN until the tags are found.**
- **The remaining ~150 modules: UNKNOWN.** They are probably msm-kernel vendor_dlkm drivers built from the same tree. Confirm by matching each module's Kconfig/Makefile object in `creek-v-oss`.
- **(c) onn.-specific, no source found:** `focaltech_fts` (touch), `boe_backlight`, `boe_bias_driver` (panel), `cw2218_fuel_gauge`, `sgm41513_charger`, `sgm41543d_charger`, `aw882xx_dlkm` (amp), `awinic_sar`, `usb_otp`. Non-recursive listings of `creek-v-oss` `drivers/input/touchscreen`, `drivers/power/supply`, `sound/soc/codecs`, `drivers/video/backlight` and `drivers/regulator` show none of them. These drivers circulate in other vendor kernels, so "not found" means not in this tree, not nonexistent.

K2 is possible only if every bucket-(c) driver gets source, through one of three routes:
- **GPL request:** file one with BOE/Walmart for the corresponding source and record it (`AGENTS.md` M6).
- **Other trees:** search for these drivers in other ODM trees. Focaltech, Awinic, CW2218, SGM415xx and RT1711H drivers circulate in many Android kernels.
- **Rewrite:** write replacements against the onn. DT bindings.

Until then: **K1 for production, K2 as research.**

Relevant source trees for (b): [topnotchfreaks/kernel_msm-5.15](https://awesome.ecosyste.ms/projects/github.com%2Ftopnotchfreaks%2Fkernel_msm-5.15) (topaz/sapphire/xun, msm-5.15) and [MiCode `topaz-t-oss`](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/topaz-t-oss). These are reference sources only; never flash Xiaomi kernels (`AGENTS.md` §1).

## 4. Vendor: can it be updated?

### 4.1 What a "newer vendor" would require

A coherent Android 17 stack ideally pairs the Android 17 system with a vendor at vendor API 202404 or later (YYYYMM format, [API flags](https://source.android.com/docs/core/architecture/api-flags)). That vendor would have no VNDK and AIDL HALs. Building one needs Qualcomm's proprietary LA.VENDOR source for khaje, which is not public. A rebuilt vendor is therefore not possible; only binary vendors from other SM6225 devices are.

### 4.2 Checked

| Candidate | Vendor API | FCM | Kernel modules | perf / qspmhal HALs | Verdict |
|---|---|---|---|---|---|
| onn. 049 (current) | 33 | 7 | 5.15.148-era, KMI 8 | HIDL perf 2.3, HIDL qspmhal 1.0 | Keep |
| Redmi Note 13 4G `sapphire` OS2.0.213 | 33 | 7 | 5.15.94 | HIDL perf 2.3, HIDL qspmhal 1.0 | Same level; Xiaomi hardware |
| Redmi Pad SE `xun` OS2.0.209 | 33 | 7 | — | HIDL perf 2.3, HIDL qspmhal 1.0 | Same level |

Swapping in a Redmi vendor gains no API level and no missing HALs. Neither Redmi vendor has AIDL `perf2.IPerf` (needed by libdolphin) or AIDL `IQspmhal`. It would also bring Xiaomi panel, audio, charger and calibration expectations that don't match onn. hardware. **Rejected.**

### 4.3 Redmi 15 4G (`creek`): checked, closes the question

`creek` is the Redmi 15 4G / POCO M7 4G (SM6225, "khaje"). It launched in August 2025 on HyperOS 2 / Android 15 and is now on HyperOS 3 / Android 16; the latest Global build is OS3.0.305.0.WBOMIXM, 2026-09 patch ([xmfirmwareupdater](https://xmfirmwareupdater.com/hyperos/creek/), [miuirom](https://miuirom.org/phones/redmi-15)). Values below were read from the community dump of OS3.0.302.0.WBOMIXM ([XiaomiCreek/redmi_creek_dump](https://github.com/XiaomiCreek)) and from MiCode's kernel branch [`creek-v-oss`](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/creek-v-oss). Nothing was downloaded.

| | creek | onn. 049 |
|---|---|---|
| Vendor fingerprint | `Redmi/sm6225/mivendor:13/TKQ1.250214.001/OS3.0.302.0.WBOMIXM` | `onn/…:14/UKQ1.231121.002/049` |
| `ro.board.api_level` / first | **33 / 33** | 33 / 33 |
| `ro.vndk.version` | 33 | 33 |
| FCM target-level | **7** | 7 |
| perf / qspmhal | HIDL perf, HIDL qspmhal 1.0 | the same |
| Kernel | **5.15.167, `BRANCH=android13-5.15`, `KMI_GENERATION=8`, Clang r450784e**, `HZ=250`, `NR_CPUS=32`, full LTO, CFI | 5.15.211, android13-5.15, KMI 8, same Clang |
| Qualcomm base | `Divar.LA.3.0.1` (from the MiCode commit message) | UNKNOWN |

**Conclusion.** An SM6225 device launched in 2025 on Android 15 and updated to Android 16 still runs a frozen Android 13 vendor (API 33). Qualcomm does not appear to have released a newer khaje vendor, so **API 33 is the SoC's vendor ceiling for binary vendors**. A newer vendor can only come from building one ourselves (§4.5).

**But creek is the best kernel source match found** (same branch, KMI and Clang). It ships 266 of onn.'s 284 modules as binaries, and its MiCode tree is the base for the K2 source split in §3.4. The creek vendor security patch is `2026-02-01`.

### 4.4 Plan: keep onn. 049 and patch it reproducibly

These patches are applied by a script with input/output hashes, never by hand:
- seccomp: add `gettid: 1` to `atfwd@2.0.policy` and `wfdhdcphalservice.policy`, and audit the gnss/qsap/xtra policies too.
- VINTF: drop the 32-bit OMX `@1.0` and CAS `@1.2` declarations and their rc files (no 32-bit runtime).
- Keep `ro.board.api_level=33` and the FCM 7 declarations honest. Don't fake higher levels (`AGENTS.md` §1).

### 4.5 Porting drivers and vendor to a newer base

The question "can't we port the drivers and vendor to a newer base?" has three layers, with different answers.

**(a) Drivers to a newer kernel (android14-6.1 / android15-6.6 / android16-6.12): possible, but the most expensive of the three.**
- **What it takes:** forward-port about 284 modules:
  - the Qualcomm msm-kernel drivers (clocks, pinctrl, RPM, GLINK/SMEM, IOMMU, UFS, WALT, thermal)
  - the separate techpack repos: KGSL graphics, display, audio, camera, video, WLAN/CNSS
  - the onn.-specific drivers
- **Hard rule: every driver's user-facing ioctl/sysfs interface must stay identical.** The vendor's binary userspace depends on it: Adreno blobs on KGSL, audio PAL/AGM on audio-kernel, the camera provider on camera-kernel.
- **Who has done this:** Qualcomm never released a khaje BSP on 6.1. Mainline/postmarketOS has SM6225 at 6.1 but without KGSL or Android audio/camera, so it is a reference, not a base.
- **What we'd gain:** newer mm (zram recompression, mature MGLRU, maple tree) and, on 6.6+, EEVDF. Some of that can be backported into our own zram/zsmalloc on 5.15 (§3.3) for far less effort.
- **Is it needed?** No. 5.15 is supported for Android 17 until 2028-07-01.
- **Verdict:** a long-term research track. It becomes viable only once K2 (all module source) exists, because a 6.x kernel can load **no** 5.15 binaries. Creek's tree (§3.4) confirms source for part of the Qualcomm core. The techpacks and the onn. drivers are still open.

**(b) A newer *binary* vendor: not possible.** None exists for SM6225 (§4.2, §4.3).

**(c) A newer *source-built* vendor: possible. This is the real "vendor update".**
- **The method:** build `vendor.img` from source as LineageOS does: AOSP + CAF open-source HALs for sm6225, plus only the truly closed blobs extracted from onn. 049 (Adreno, camera, audio DSP libs, QSEE/KeyMint, perf).
- **What changes:**
  - The vendor is built with the Android 16/17 toolchain and has no VNDK; the VNDK libs move into vendor itself, which is what Google's VNDK deprecation intends.
  - Open-source HALs move to current AIDL versions: audio primary-hal/PAL/AGM, display/composer, media, data-ipa, power, health.
  - The OPLUS stand-in HALs (IPerformance, ICharger, IUrcc, IQspmhal, IOplusProject) can live **in the vendor as proper services**, replacing the system-side `onn11compat.jar`.
- **Template:** creek's community tree for exactly this SoC, kernel KMI and Android 16. [XiaomiCreek](https://github.com/XiaomiCreek) publishes:
  - `android_device_xiaomi_creek` (lineage-23.2), described there as "stable" with remaining issues being fixed
  - `android_vendor_xiaomi_creek`
  - `hardware_qcom-caf_sm6225_{audio_agm,audio_pal,audio_primary-hal,media,dataipa,data-ipa-cfg-mgr}`
  - `hardware_qcom_display` (`lineage-23.2-caf-sm6225`)
  - `android_device_qcom_sepolicy_vndr_sm6225`
- **What does *not* change:** the FCM target-level and HAL versions must honestly reflect what the blobs implement. The closed blobs, such as QTI KeyMint, camera provider and Adreno, keep their Android 13 interfaces. The vendor is therefore *newer and coherent*, not a "real" Android 17 vendor. Raising `target-level` beyond what the HALs satisfy is ruled out (`AGENTS.md` §1).
- **Cost:**
  - a Lineage 23.x source sync (~300 GB; the WSL disk has ~950 GB free)
  - a new `device/boe/onn11TabletPro` + `vendor/boe/…` tree
  - blob extraction from 049 (`proprietary-files.txt`)
  - SELinux vendor policy, and bring-up of every HAL
- **Risk:** this replaces a vendor that works today. Do it only after the baked stock-vendor build (phase C) is the known-good fallback.
- **Side benefit:** the same tree can produce a plain LineageOS 23 build. That is a ColorOS-independent control image for hardware bugs: if Wi-Fi or suspend fails there too, the cause is vendor or kernel, not ColorOS.

**Order of the tracks:**
1. Bake on the stock vendor (phase C).
2. Build our own K1 kernel.
3. Source-built vendor V2 on the creek template. It starts once phase C is stable.
4. K2: rebuild all modules from creek/CLO source plus the onn. drivers.
5. Only then, optionally, a 6.x kernel.

## 5. De-fragmenting: every current hack gets a permanent home

| Today (runtime / Magisk) | Permanent home |
|---|---|
| `system.prop` (density 280, dalvik heap, `ro.mediaserver.64b.enable`, `vendor.perf.dolphin.enable=false`, `persist.sys.saupwk_test`, VRR props) | `system_ext`/`product` `build.prop` in the built images |
| `onn11compat.jar` (IPerformance, IUrcc, ICharger, IQspmhal stubs) started from post-fs-data | `system_ext` priv service with its own init rc, SELinux domain `onn11_compat`, and `service_contexts` type `onn11_compat_service` |
| Broad `sepolicy.rule` (`default_android_service` find for mediaserver and others) | Removed. Narrow rules against `onn11_compat_service` |
| Services that are waited for but don't exist (`IQspmhal` AIDL, etc.) | `system_ext_service_contexts` label `onn11_dead_service` that nobody may `find`, so lookups fail at once (already designed in the handover) |
| Bind mounts: OPLUS features xml without face, rewritten `refresh_rate_config.xml`, patched seccomp policies | Patched files inside `my_stock`/`my_product` images and the vendor image |
| `service.sh` sysfs writes (MGLRU, `watermark_scale_factor`), `stop loc_sys_service`, `stop omx/cas` | Kernel config (MGLRU default on), `init.onn11.rc` in system_ext / vendor overlay, disabled services removed from rc |
| Blur defaults written once via marker file | `settings` defaults overlay in product |
| `com.android.vndk.v33` in system_ext | Stays: Google's supported mechanism for vendor ≤ 34 |
| Magisk `init_boot` with `ro.debuggable=1`, `ro.adb.secure=0` | Production: stock-style `init_boot`, user build, adb secure. A separate `-debug` variant keeps Magisk |
| `vbmeta_b` flags=3 | Re-sign vbmeta/vbmeta_system with **our own key** and turn verity back on. The device stays "orange" (unlocked), but tampering is detected again |
| Google GKI `boot` | Our K1 `boot` + our `system_dlkm`, signed with our module key |

**Result:** a single `scripts/build-release.sh` takes these inputs, each pinned by hash:
- the donor OTA
- the onn. 049 images
- the kernel manifest and patch set

It outputs `super.sparse.img`, `vendor_boot_b.img`, `init_boot_b.img`, `boot_b.img` and `vbmeta*.img`, plus a manifest. Rebuilding from clean inputs gives the same hashes. The Magisk module is then only a debug tool.

## 6. Phased roadmap

| Phase | Work | Exit gate |
|---|---|---|
| A. Kernel baseline | §3.2 steps 1–6 | Gates 1+2 pass. Own-built kernel boots the current ColorOS image with the 284 modules, zram, root and no `Unknown symbol` errors |
| B. VINTF/compat audit | `checkvintf` with donor system + onn. vendor/odm + live props; list every missing or extra HAL | Written report; every failure has an action (implement / dead-label / lost feature) |
| C. Bake | §5 table, `build-release.sh`, own AVB keys | Device boots with **no Magisk module**, SELinux enforcing, 0 "Waited one second", 0 watchdog kills, same jank/launch numbers as with the module |
| D. Hardware bring-up | Wi-Fi framework (open), suspend/resume (never seen: `suspend_stats success=0`), Bluetooth, audio routes + mic, camera, sensors, USB/OTG, charging, GNSS | Every row in `compatibility-matrix.md` tested, or recorded as lost with a reason |
| E. Security | FBE + credential change, reboot, factory reset on a disposable setup; KeyMint at SPL ≥ 2026-09-05; OTA disabled so a stock OTA can't overwrite the port | All pass |
| F. Kernel optimization | §3.3 items 1–4, one series at a time, measured with `bm.sh` | Measurable improvement vs phase C baseline, no thermal/idle regression |
| G. Source-built vendor (V2, §4.5c) | Lineage 23.x sync; onn. device/vendor tree from the creek template; CAF sm6225 HALs; 049 blobs; OPLUS stand-in HALs as vendor services | Plain Lineage 23 boots with all hardware working, then ColorOS boots on V2 with no system-side compat jar |
| H. K2 (all modules from source) | Build creek `creek-v-oss` + CLO techpacks for onn.; GPL request / source for the ~10 onn. drivers | All 284 modules rebuilt and loaded; then a 6.x port becomes a possible research branch |

Phases A and B can run in parallel. C depends on B. Kernel optimization (F) starts only after C, so a regression can be attributed to one layer.

## 7. Risks and unknowns

- **UNKNOWN:** whether Google publishes the exact `manifest_16965219.xml`. If not, use the nearest `android13-5.15-2026-09_r*` tag and accept a non-identical baseline, still gated by symvers/STG.
- **Resolved:** the Redmi 15 4G (`creek`) vendor is API 33 / FCM 7 (§4.3).
- **UNKNOWN:** whether the onn. kernel's Qualcomm base matches creek's `Divar.LA.3.0.1` closely enough for creek-built modules to replace onn. binaries 1:1. Compare `srcversion`/`scmversion` per module before swapping any.
- **UNKNOWN:** source for the bucket (b) and (c) modules (§3.4).
- **Risk:** Android 17 + vendor 33 is outside Google's usual support window. Each ColorOS update may drop `compatibility_matrix.7` or `mapping/33.0.cil`. Pin the donor build and check for both before taking a new one.
- **Risk:** SPL rollback. Every boot image we produce must keep `security_patch` ≥ 2026-09-05 or KeyMint keys and possibly user data are lost.
- **Risk (V2):** KeyMint also binds the vendor / vendor_boot patch level. A source-built vendor must declare `ro.vendor.build.security_patch` ≥ onn. 049's **2025-05-05**, and every later vendor build must not go backwards. Make this a V2 build-script check.
- **Not possible:** AIDL perf2 (Dolphin boosts), OPLUS hybridswap/nandswap, face unlock, and PD/PPS charging. PD/PPS needs a kernel driver for the SGM charger + RT1711H stack and would come with K2 or a source-available charger module.

## Sources

- [Android common kernels, lifetimes and compatibility matrix](https://source.android.com/docs/core/architecture/kernel/android-common)
- [android13-5.15 release builds](https://source.android.com/docs/core/architecture/kernel/gki-android13-5_15-release-builds)
- [VNDK deprecation](https://source.android.com/docs/core/architecture/vndk)
- [Vendor API level flags](https://source.android.com/docs/core/architecture/api-flags)
- [Stable KMI](https://source.android.com/docs/core/architecture/kernel/stable-kmi) · [Kernel modules](https://source.android.com/docs/core/architecture/kernel/modules) · [Building kernels](https://source.android.com/docs/setup/build/building-kernels)
- [topnotchfreaks/kernel_msm-5.15](https://awesome.ecosyste.ms/projects/github.com%2Ftopnotchfreaks%2Fkernel_msm-5.15) · [MiCode topaz-t-oss](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/topaz-t-oss) · [SM6225 modules mirror](https://git.mainlining.org/Nikita-Projects/android_kernel_xiaomi_sm6225-modules/wiki)
- [MiCode `creek-v-oss` kernel](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/creek-v-oss) · [XiaomiCreek org (dump, Lineage 23.2 trees, CAF sm6225 HALs)](https://github.com/XiaomiCreek) · [creek firmware list](https://xmfirmwareupdater.com/hyperos/creek/) · [miuirom Redmi 15](https://miuirom.org/phones/redmi-15)
- [Redmi 15 4G review (SD685, Android 15)](https://www.notebookcheck.net/Outstanding-battery-life-for-EUR150-Xiaomi-Redmi-15-4G-review.1212514.0.html)
