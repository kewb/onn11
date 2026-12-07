# onn. 11 Tablet Pro — ColorOS 17 port and Snapdragon 685 kernel

## 0. Instructions to Codex

You are the lead Android platform, Linux kernel and device bring-up engineer for this repository. Build a reproducible, device-specific ColorOS 17 tablet port and a highly optimized, stable kernel for the onn. 11 Tablet Pro, starting from an unsupported device with no known public OEM device tree or matching kernel source.

**Start implementing the discovery and extraction infrastructure immediately.** Do not merely return another plan. Inspect the repository and development environment, preserve existing work, create the missing scripts and documentation, execute non-destructive checks when possible, and record actual results. Do not claim a build or hardware test has succeeded unless it was performed. Do not manufacture firmware, partition names, kernel source matches or hardware capabilities.

Operate autonomously on host-side code, documentation, analysis and reproducible builds. Ask the owner for physical operations, missing proprietary inputs or explicit authorization for destructive device operations only when required. No unattended device flashing, bootloader changes, wipes, repartitioning or privileged changes to the host. Prepare commands and a reviewable manifest for owner-operated tests.

### Device and target

| Item | Value / status |
| --- | --- |
| Model | onn. 11 Tablet Pro, TBGRY100146660 / 100146660 |
| Candidate codename | `onn11tabletpro` — verify from stock properties |
| SoC | Reported Qualcomm Snapdragon 685, SM6225 family; confirm board and SKU |
| CPU | Reported Kryo 265, Cortex-A73/A53 class, 4+4 cores; verify topology and OPPs |
| GPU | Reported Adreno 610; verify stock KGSL and userspace |
| RAM / storage | 4 GB / 64 GB; determine actual available RAM and storage technology |
| Stock OS | Reported Android 14; identify actual build and patch level |
| Bootloader | Owner reports unlocked; verify state without changing it |
| Target | ColorOS 17 tablet userspace, reported Android 17; verify donor SDK and build |
| OEM Android device tree | Not available to project at outset |
| OEM Linux kernel sources | Not available to project at outset |
| OEM DTB/DTBO | Extract from matching stock firmware; do not assume layout |
| Kernel version, KMI, page size | Unknown; discover before choosing a source tree |
| Host | Windows + WSL2 Ubuntu on an external SSD; inspect actual environment |

The product model and RAM/storage are fixed constraints. Treat other reported specifications as hypotheses until device or firmware evidence confirms them.

## 1. Non-negotiable engineering constraints

- Keep the bootloader unlocked. Never relock a modified system.
- Do not flash donor `boot`, `init_boot`, `vendor_boot`, `dtbo`, bootloader, modem, DSP, TrustZone, or other hardware-specific firmware onto the onn. device.
- Do not flash Xiaomi/Redmi kernels even if the SoC family matches. Their sources are references, not drop-in binaries.
- Preserve stock calibration, keys, provisioning, DRM, persistent data and device identifiers. Never distribute or overwrite them. Do not export private userdata or credentials into the project.
- No destructive command execution by agents. No `fastboot flash`, `erase`, `format`, `set_active`, `flashing lock`, `dd of=/dev/block/...`, partition deletion/resizing or EDL write without a separately reviewed, user-approved operation. Do not assume `fastboot boot`, `fastboot fetch`, A/B, fastbootd, DSU, EDL or an unsigned firehose is supported.
- Before any device write, require matching stock recovery images, checksums, a documented rollback procedure, known partition layout, confirmed battery/USB reliability, and owner acknowledgment of data-loss risk. An unlocked bootloader does not guarantee recovery.
- Preserve SELinux enforcing, encryption, thermal safeguards, watchdogs, CPU errata and appropriate kernel hardening in the production build. Do not use blanket SELinux permissive, universal allow rules, fake VINTF success, or blanket AVB disablement as a compatibility fix.
- Do not bypass proprietary DRM, activation, licensing, account security or device attestation. Clearly document features that cannot be supported.
- Preserve legitimate copyright/licensing. Do not commit or redistribute proprietary firmware/blobs without permission; publish extraction recipes, manifests, original patches and required GPL corresponding source as appropriate.
- Every significant technical decision must cite local evidence or an upstream source. Mark missing facts `UNKNOWN` instead of guessing.

## 2. Architecture and development tracks

Keep three independently testable tracks:

1. **Stock hardware foundation:** reconstructed Android build metadata, extracted proprietary interfaces, original DTB/DTBO and vendor modules, original kernel initially.
2. **ColorOS port:** donor system-side userspace, framework compatibility patches, tablet overlays and a dependency-aware lightweight configuration. Reuse onn. hardware-side partitions where compatible.
3. **Kernel:** reproduce a stock-compatible kernel or GKI before introducing changes. If the required source or KMI cannot be reconstructed, keep the stock kernel and implement supported runtime tuning instead.

A generated AOSP/LineageOS device tree is useful for future builds but is not a prerequisite for a binary userspace port. Do not download or build a complete AOSP tree until a concrete build requirement exists.

## 3. Repository layout

Create this structure, adapting only after inspecting the existing repository:

```text
AGENTS.md
README.md
.gitignore
config/
  device.example.json
  tools.lock.json
  optimization-profiles/
docs/
  STATUS.md
  device-facts.md
  recovery.md
  compatibility-matrix.md
  kernel-source-investigation.md
  decisions/
  test-plan.md
scripts/
  bootstrap.sh
  doctor.sh
  collect-device.sh
  inventory-firmware.py
  extract-firmware.sh
  inspect-boot.sh
  inspect-modules.py
  compare-vintf.sh
  build-port.sh
  build-kernel.sh
  verify-artifacts.py
  collect-boot-logs.sh
  benchmark.sh
  host-windows/
tests/
device/onn/onn11tabletpro/       # candidate path; confirm codename
vendor/onn/onn11tabletpro/       # extraction recipes only in Git
kernel/                         # pinned upstream sources/patches, not mystery binaries
port/
  patches/
  overlays/
  manifests/
  profiles/
inputs/stock/                   # ignored local firmware
inputs/donor/                   # ignored local firmware
work/                           # ignored extracted images, intermediate builds
out/                            # ignored generated images/manifests
reports/                        # sanitized local evidence and test results
```

Use Python 3 standard library where practical and Bash with `set -euo pipefail`. Support spaces in paths. Use explicit arguments, input validation, dry-run behavior for build orchestration, clear errors and nonzero exit status. Make operations idempotent and never overwrite original images. Keep tool versions, SHA-256 hashes, URLs and git commit IDs in manifests. Avoid piping unreviewed remote scripts into a shell. Add unit tests using synthetic fixtures; tests must never require flashing hardware.

## 4. M0 — Host setup and environment audit

Run a read-only audit first: `uname -a`, `cat /etc/os-release`, `df -hT .`, `free -h`, `nproc`, `git --version`, tool availability, project path, and WSL detection. If WSL is unavailable, report exactly what is missing; do not install or move distributions without approval.

Keep the project inside the Linux filesystem (`~/android/onn11`), not `/mnt/e/...`. An external NTFS SSD may hold WSL's `ext4.vhdx`; compilation must occur inside that virtual Linux filesystem. Windows-side example, with the actual drive letter and distro name substituted by the owner:

```powershell
wsl --version
wsl -l -v
# If supported and the owner explicitly chooses to move the existing distro:
# wsl --shutdown
# wsl --manage Ubuntu-24.04 --move E:\WSL\Ubuntu
```

Owner should shut WSL down before disconnecting the external SSD. Keep recovery backups on a separate physical drive. Budget 150–300 GB for the binary-port/kernel workflow and substantially more if full Android builds are needed.

Tooling candidate list (verify distro package names and versions): git, git-lfs, Python/venv, build-essential, Clang/LLVM/LLD, bc, bison, flex, libssl-dev, libelf-dev, cpio, lz4, zstd, rsync, zip/unzip, dtc, erofs-utils, e2fsprogs, f2fs-tools, Android platform-tools, AOSP `mkbootimg`, `unpack_bootimg`, `avbtool`, `lpdump`, `lpunpack`, `lpmake`, `simg2img`, `checkvintf`, `secilc`, payload extractor, `magiskboot`, `modinfo`, `readelf`. Obtain missing Android utilities from pinned trusted upstreams; do not assume all are available via apt. Use the kernel branch's specified toolchain for real builds, not the host Clang by default.

Windows-native ADB/Fastboot or WSL USB passthrough may be used. Detect `adb`, `adb.exe`, `fastboot`, `fastboot.exe`; allow explicit overrides. Test selected transport with `adb devices -l`. Handle Windows path conversion with `wslpath` for Windows executables where necessary. Do not attach USB or reboot the device automatically.

**Exit gate:** reproducible doctor report, tool inventory, enough free storage, tested script invocation and a documented host setup. No device modifications.

## 5. M1 — Read-only live device discovery

Implement `scripts/collect-device.sh` with an explicit device serial selector if more than one device is connected. Save timestamped outputs; tolerate unavailable/permission-denied commands and record them separately. Sanitize serials, MAC addresses, account data and similar identifiers before sharing reports. Do not request root automatically.

Collect at least:

```sh
adb devices -l
adb shell getprop
adb shell uname -a
adb shell cat /proc/version
adb shell cat /proc/cpuinfo
adb shell cat /proc/meminfo
adb shell cat /proc/swaps
adb shell cat /proc/modules
adb shell cat /proc/cmdline
adb shell cat /proc/bootconfig
adb shell getconf PAGE_SIZE
adb shell ls -l /dev/block/by-name
adb shell ls -l /dev/block/mapper
adb shell cat /proc/mounts
adb shell df -h
adb shell wm size
adb shell wm density
adb shell ls -l /sys/devices/system/cpu/cpufreq
adb shell ls -l /sys/class/devfreq
adb shell ls -l /sys/block
adb shell ls -l /sys/class/thermal
adb shell ls -l /vendor/lib/modules /vendor_dlkm/lib/modules /system_dlkm/lib/modules
adb shell ls -l /vendor/etc/vintf /odm/etc/vintf
adb shell dumpsys SurfaceFlinger
adb shell dumpsys display
adb shell service list
adb shell cat /proc/pressure/memory
```

Pull `/proc/config.gz`, vendor manifests, init rc files, fstabs, module load lists, power hints, task profiles, audio policies, input configuration and compatible read-only sysfs attributes when accessible. Record the actual boot header, Android SDK, shipping API, vendor API, VNDK, security patch, Treble status, AB/virtual AB flags, active slot, AVB state, system architecture and supported ABIs. Discover CPU capacities, cluster topology, OPP lists, governors, schedutil tunables, GPU frequency tables, storage type, zram algorithm and pressure interfaces. Do not infer them from generic SD685 specifications.

If root is independently available, optionally provide a separate owner-run read-only extraction procedure for `/sys/firmware/fdt`, pstore, protected configuration files and block images. Do not try exploits, auto-root or make assumptions about root access.

For bootloader queries provide a separate owner-operated sequence (reboot only with permission): `fastboot devices`, `fastboot getvar all`, `fastboot getvar current-slot`, `fastboot getvar is-userspace`, supported partition-size queries. Redact sensitive values. Return to stock with owner approval.

**Exit gate:** `docs/device-facts.md` contains actual observed values and explicitly identifies unresolved facts, including kernel version/KMI, page size, partition topology and stock firmware build.

## 6. M2 — Firmware acquisition, extraction and recovery foundation

Obtain the exact stock firmware/OTA for the installed model/build from lawful sources. Candidate community archive: https://sourceforge.net/projects/onn-11-pro-tablet-2024/files/ — verify availability, contents, image sizes, provenance, model and build; never assume complete or trustworthy. Request owner-supplied stock images if unavailable. Prefer matching full OTA/factory firmware over a random dump. Identify incremental payloads and do not treat their extracted outputs as complete images without the correct base.

Create a manifest containing original filename, source, model, build fingerprint, SHA-256, file size, format, extraction command/version and partition role. Verify published hashes/signatures where available. Distinguish stock full images, sparse images, raw files, compressed files, payloads and split super images by actual format, not extension.

Pipeline:

1. Extract OTA payload or archive into `work/stock/` without modifying inputs.
2. Inspect `super` metadata with `lpdump`; account for slots, groups, maximum sizes, metadata slots, alignment and snapshot/virtual AB behavior. Detect truncated files.
3. Convert Android sparse images only when detected; unpack logical images using `lpunpack` as appropriate.
4. Identify ext4/EROFS/etc. Extract read-only with format-aware tools while preserving UID/GID, modes, symlinks, capabilities, xattrs and SELinux labels. If extraction cannot preserve metadata, record the limitation and reconstruct from authoritative `fs_config`/contexts before repacking.
5. Inspect AVB metadata with `avbtool info_image` (not all images have AVB footers). Record chained descriptors, rollback index locations and signing requirements.
6. Unpack `boot`, `init_boot`, `vendor_boot`, recovery and DTBO as present. Save original header fields, ramdisk fragments, bootconfig, DTBs, compression format and hashes. Use `unpack_bootimg --help` to select version-compatible syntax.
7. Inventory `vendor`, `odm`, firmware and module partitions; do not overwrite or substitute them with donor equivalents.
8. Build `docs/recovery.md` from verified images and actual bootloader behavior. Keep private backups outside Git. Do not assume a generic EDL loader or community archive can unbrick the device.

**Exit gate:** exact-build stock restoration assets verified, recovery limitations recorded, partition map established. No device writes unless reviewed by the owner separately.

## 7. M3 — Reconstruct Android and Linux device trees

Generate a starting Android device tree from stock properties, manifests and partition contents. Candidate tools: https://github.com/sebaubuntu-python/aospdtgen and https://github.com/sebaubuntu-python/dumpyara; verify they exist, inspect compatibility and pin versions. Generated trees are scaffolds, not verified hardware support.

Construct `BoardConfig.mk`, `AndroidProducts.mk`, product/device makefiles, `Android.bp`, proprietary file manifests and extraction scripts, init/fstab fragments, overlays, vendor manifest references, SELinux policy fragments and recovery configuration where justified. Validate board platform, boot image formats, architecture, file system flags, dynamic partition geometry and kernel prebuilt wiring. AOSP device build metadata is distinct from Linux hardware DT source.

Extract compiled DTBs from stock boot/vendor_boot/DTBO or live FDT, split concatenated DTBs with header-aware parsing, and use `dtc -I dtb -O dts` for analysis. Preserve raw DTB/DTBO for initial bring-up. Decompilation cannot recreate source macros, comments or original include hierarchy. Inspect compatible strings, CPU OPPs, regulators, clocks, interrupt controllers, reserved memory, panel/touch, audio and power. Do not modify them without a targeted need and verified bindings.

Extract stock kernel configuration via `/proc/config.gz` or matching `scripts/extract-ikconfig`, when available. Kernel extraction scripts may fail on raw ARM64 Image or missing embedded configs; report this rather than synthesizing a stock configuration. Record module metadata, symbol CRCs, `vermagic`, signatures, dependencies, compression and load order.

**Exit gate:** reviewed generated Android tree, hardware DT artifacts and hashes, stock module manifest, explicitly documented unknowns.

## 8. M4 — Select and validate ColorOS donor and compatibility route

Target a genuine ColorOS 17 tablet firmware/port, not a phone ROM merely themed as a tablet. Verify actual Android SDK, build fingerprint, donor SoC, page-size assumptions, architecture, proprietary dependencies, OTA format and available space before selecting. Prefer donor userspace with the fewest required vendor-specific HALs and compatible 4 KB page support if the target uses 4 KB pages. Verify ELF segment alignment, dynamic dependencies, ART/APEX and linker namespace requirements. Do not assume newer ARM instructions can execute on A73/A53-class cores. Search existing ports as references, not as trusted flash packages; a community GSI is not automatically compatible or lawful to redistribute.

Bring-up sequence:

- If stock supports DSU and there is sufficient space, prepare an owner-operated temporary AOSP GSI test at the relevant target SDK. Verify GSI architecture and compatibility first. If DSU is absent, assess an approved fastbootd path only after M2 recovery gate. Never treat DSU support as guaranteed.
- Establish stock vendor + stock kernel compatibility with target Android userspace. Use logs, VINTF manifests and framework compatibility matrices. If Android 17 fails, identify kernel/vendor/userspace incompatibilities; an older Android GSI can serve as a diagnostic control, not a silent change of target.
- Test a verified ColorOS tablet GSI if available and compatible. Keep it separate from a full native port.
- Build a reproducible system-side port using donor `system`, `system_ext`, `product` and necessary OPlus-specific system-side components only when dependency analysis warrants them. Keep onn. `vendor`, `odm`, vendor boot, DTBO, firmware and compatible modules initially. Partition names and placement must be observed, not invented.

Use `checkvintf` with an appropriate directory mapping and real target properties. Compare required AIDL/HIDL instances, services, HAL versions, FCM levels, vendor API and system/vendor SELinux mapping. Investigate framework/vendor compatibility instead of blindly deleting HAL declarations or editing API levels. Resolve native dependencies with `readelf` and linker diagnostics; create narrow shims only when semantics and ABI are understood. Do not replace security-critical HALs with dummy success implementations.

**Exit gate:** donor manifest, compatibility report, proposed image set, first boot approach, and explicit list of unresolved incompatibilities. No flashing from scripts.

## 9. M5 — Port implementation and bring-up

Implement versioned, auditable patch stages, with before/after hashes, reject-on-mismatch behavior and a rebuild-from-clean-input path. Keep donor binaries out of Git. Work in this order:

1. First-stage init, mounts, verified boot chain design, bootconfig and SELinux compatibility.
2. Native services, linker namespaces, APEX, ART, zygote, system_server.
3. Display/HWC/gralloc/EGL/Vulkan and touch/input; retain actual onn. hardware interfaces.
4. SystemUI, ColorOS launcher, settings and tablet layout (taskbar, split-screen, floating windows, rotation, density).
5. Wi-Fi, Bluetooth, audio routing, microphone, camera, sensors, brightness, charging, suspend/resume, USB and microSD if supported.
6. Storage encryption, credential changes, reboot, recovery and factory reset semantics, with destructive tests only on an owner-approved disposable setup.
7. Disable donor-only cellular, stylus or accessory services only if demonstrably unsupported and nonessential. Document features lost; do not fake hardware support.

Maintain enforcing SELinux by default; diagnose AVCs with narrowly scoped policy fixes. Keep encryption/KeyMint/Gatekeeper compatibility. Treat unsupported hardware-backed functions as blockers where critical. Rebuild images using verified filesystem formats and metadata, preserve logical group sizes/slot conventions and AVB structure. Verify all artifacts offline: hashes, header parameters, filesystem checks, metadata, AVB descriptors and actual image/partition fit. Produce a manifest and explicit owner-reviewed test/rollback instructions, not an auto-flasher. Do not ship stock OTA behavior that could overwrite the modified system with mismatched images.

Capture boot logs (`adb logcat -b all -v threadtime`, `getprop sys.boot_completed`, service status, dumpsys, permitted dmesg/pstore). Classify bootloader failure, kernel panic, init mount/AVB failure, zygote/system_server crash, HAL failure and SystemUI failure separately. Preserve logs and patch one cause at a time.

**Exit gate:** repeatable boot to ColorOS tablet UI on the stock kernel with critical hardware and security checks passing. If hardware test is pending, report it as pending.

## 10. M6 — Kernel source reconstruction and ABI-first build

Start the investigation in parallel with ROM development, but do not combine the first custom kernel boot with the first ColorOS boot.

### Source decision tree

- Request exact GPL corresponding source, build scripts, config, DT sources and GPL-covered driver modifications from the responsible manufacturer/distributor. Record requests and outcomes. Do not presume a public release exists.
- Determine whether the actual kernel is GKI or non-GKI from release string, build ID, source/config evidence, modules and boot layout. Separate boot/init_boot/vendor_boot partitions alone do not prove replaceability.
- For genuine GKI, select the exact Android kernel release family and KMI generation, page size, source tag/build manifest and pinned Clang toolchain using Android Common Kernel records. Do not just pick the latest Linux or Android version. Preserve OEM-required exports, symbol CRCs and module signing/loading constraints; compatible `vermagic` is necessary in many cases but insufficient.
- If non-GKI or downstream-modified, locate the closest matching Qualcomm/OEM source based on branch, build metadata and driver/symbol evidence. Redmi/SM6225 trees are research references only. Avoid copying a foreign defconfig or DTB wholesale. Audit licensing and upstream histories before importing patches.
- If there is no compatible source or essential built-in driver, stop the source-build track at a documented blocker. Continue stock kernel runtime tuning and ROM compatibility. Do not claim kernel decompilation restores the original C source.

### Baseline build

Use the branch's supported build system (Kleaf/Bazel or legacy `build.sh` as appropriate), toolchain and defconfig. Reproduce an unmodified compatible kernel first. Compare original and candidate kernel release, config, architecture, page size, KMI symbol sets/CRCs, module dependencies, module signatures, compression and boot image format. Use upstream ABI tools where available. Preserve required GKI modules and vendor/system DLKM load dependencies; do not patch module checks or force load incompatible modules.

Repack only the relevant boot image with original header/ramdisk layout and supported kernel compression; retain original DTB, DTBO and vendor boot initially. Compare partition size and AVB metadata. Prefer a temporary owner-run boot test if genuinely supported; otherwise require reviewed recovery-backed testing. Validate against stock userspace first, then ColorOS.

**Exit gate:** source-based baseline verified compatible by ABI checks and actual stock hardware boot. If this cannot be demonstrated, optimized kernel images must remain experimental/unvalidated or not be produced at all.

## 11. M7 — Snapdragon 685 performance engineering

Optimize for sustained responsiveness on 4 GB RAM, not maximum benchmark frequency. Implement supported runtime changes first; only apply source changes to the validated kernel baseline. Prefer upstream fixes and individually reviewable patches. Preserve security, hardware support, power management and thermal protection. Do not overclock or undervolt by default. A tuning knob is not an improvement until validated.

Create `balanced` (default), `performance` (bounded foreground responsiveness) and `battery` profiles. A tuning service must probe capabilities, check valid ranges, apply once at the appropriate boot stage, log every change, support rollback, and coordinate with Power HAL instead of repeatedly overriding it. Never write blindly to sysfs or use a persistent root loop to fight other services. Generate a profile diff from observed stock values.

| Area | Implement / investigate | Guardrails |
| --- | --- | --- |
| CPU topology | Verify big/little capacity, OPPs, cpufreq policies and scheduler domains | Do not assume CPU numbering or force all foreground tasks onto big cores |
| Scheduler | Identify WALT/PELT/EAS and vendor hooks; tune uclamp, placement, migration, wakeups and task profiles | Preserve vendor scheduler semantics, ABI and real-time audio/display deadlines |
| CPU frequency | Tune available schedutil or vendor governor rates, launch/interaction boosts and idle transitions | Short bounded boosts; respect thermal/power limits; retain battery savings |
| Compiler | Branch-supported Clang; evaluate ARMv8-A tuning and ThinLTO only if supported | No unsupported ISA extensions, global `-O3`, disabling CFI or breaking module ABI |
| Kernel hot paths | Inspect ARM64 optimized memory and crypto routines, scheduler and reclaim overhead | Preserve applicable errata, security mitigations, alignment and correctness |
| Kernel preemption | Inspect stock configuration and compare compatible alternatives where justified | No blind PREEMPT_RT or scheduler replacement |
| Reclaim | PSI, workingset, compaction, MGLRU if available or safely backportable | Do not enable nonexistent config or assume newer kernel options are portable |
| ZRAM | Start from stock; test LZ4 versus supported alternatives, 1.5–3 GiB logical capacity, swappiness experiments | Measure actual compressed memory and CPU cost; never treat zram as free RAM; no persistent flash writeback by default |
| LMKD | Tune PSI-based pressure handling for real 4 GB workload, process priorities and freezer where supported | Preserve foreground apps; avoid kill loops or extremely aggressive minfree settings |
| Storage | Identify actual eMMC/UFS; compare available `none`, `mq-deadline`, BFQ and read-ahead settings | Preserve filesystem and encryption initially; no unsafe writeback/barrier changes |
| GPU | Identify KGSL/devfreq and actual frequency/thermal tables; tune short UI boosts and idle behavior | Do not replace hardware drivers with incompatible ones or modify voltage tables |
| IRQs | Investigate interrupt distribution, affinity and workqueue placement | Respect managed IRQs, device constraints and wakeup latency |
| Power | Preserve cpuidle, suspend, thermal and charging logic; coordinate Power HAL hints | No permanent maximum clocks; never disable thermal shutdown |
| Debug overhead | Evaluate genuinely unnecessary engineering instrumentation in release configs | Keep production diagnostics, pstore if available, hardening and watchdogs |

### Source patch order

1. Establish clean baseline and ABI report.
2. Apply compatible stable/security fixes within the same supported branch and KMI policy.
3. Implement verified compiler/build improvements (if not already present), then small scheduler/cpufreq changes.
4. Introduce memory reclaim and zram changes only after reviewing backport prerequisites and ABI consequences.
5. Evaluate storage and GPU-related changes with actual driver source and hardware evidence.
6. Evaluate advanced work (EEVDF backport, PGO, major scheduler changes) only in separate experimental branches; discard if vendor hooks, correctness, ABI or power regress. Do not backport a whole scheduler just for novelty.

Each patch series must include motivation, upstream origin, affected configuration, ABI result, build result, rollback and measurement results. If measurements are pending, say so. No claimed percentage improvements without data.

## 12. M8 — ColorOS 17 Tablet Lite

Retain the tablet launcher, taskbar, multitasking, split-screen, floating windows, settings, controls, input, audio and essential framework services. A working full port is the reference baseline. Identify service dependencies, permissions, shared libraries, overlays and boot-time initialization before removing optional components.

Target optional bloat, demo apps, unused donor hardware-specific apps, heavyweight optional AI services and redundant preloading only when proven dispensable. Preserve required OPlus services, accessibility, WebView, package management, media, permission controller, network stack, credential storage and security updates. Test after each removal. Do not set `ro.config.low_ram=true` by default without checking tablet feature regressions; evaluate it separately.

Tune ART using supported profile-guided compilation policies and realistic storage budgets; do not blindly compile every app with maximum optimization. Reduce blur, expensive layers and unnecessary animations only via compatible settings or narrowly targeted patches. Keep native display resolution as default. Optional reduced logical resolution or lower refresh rate must be reversible, with aspect ratio/density and physical display modes validated. Never invent display refresh rates or claim pixel workload reduction directly equals FPS gains.

**Exit gate:** feature parity for critical tablet functions, reduced measurable resident memory/pressure or jank, no recurring service crashes, stable idle/suspend and no security regressions.

## 13. M9 — Verification, benchmarking and release gates

Implement repeatable tests and record results in machine-readable JSON/CSV with kernel release, ROM build, profile, temperature, power state, brightness, refresh rate, app versions, repetitions and raw logs. Compare stock, stock tuned, ColorOS baseline and ColorOS tuned/custom kernel separately. Control ambient conditions and warm/cold state. Do not use performance measurements as an excuse to delay initial discovery or coding; collect them when a working device and test image are available.

| Test | Evidence |
| --- | --- |
| Build and reproducibility | Pinned commits/toolchain, logs, hashes, image validation, ABI checks |
| Boot | Multiple cold/warm boots, no panic, no boot-looping services, boot-to-interactive timing |
| UI responsiveness | Perfetto FrameTimeline where available, gfxinfo, median/p95/p99 frame times, jank rate |
| App launches | Repeatable cold/warm launch timings on owner-approved test apps |
| Memory pressure | PSI, available memory, zram stats, major faults, LMKD events, foreground retention during multitasking |
| Sustained CPU/GPU | Repeatable workloads, frequency residency, thermal throttling, stability over time |
| Power | Idle drain, suspend/resume reliability, battery temperature, active power where measurable |
| Storage | Read/write latency and app install performance using disposable files only |
| Hardware | Display, touch, rotation, speakers, mic, Wi-Fi, Bluetooth, camera, USB, charging, microSD if present |
| Security | SELinux enforcing, encryption and credential behavior, permission boundaries, appropriate AVB/signing, no new privileged services without need |
| Recovery | Verified restore assets and owner-approved recovery rehearsal if practicable |

Initial acceptance target: zero critical hardware regressions, no reproducible boot/panic/hang failure, no security regression, and measurable responsiveness/memory improvements without materially worse sustained thermals or idle drain. Define precise acceptance thresholds once stock measurements exist. A stable stock-kernel ColorOS port is a valid intermediate deliverable even if a source-built kernel remains blocked.

Release artifacts: original patch set, build and tool manifests, extraction recipe, device-specific installation/recovery instructions, compatibility matrix, known issues, change history, build/test logs, required open-source compliance materials and checksums. Proprietary images remain local unless redistribution is authorized. Do not present experimental or untested builds as stable.

## 14. First Codex session — execute these deliverables now

1. Read existing files and check `git status` without resetting anything. Create the project skeleton and `.gitignore` if absent. Do not overwrite existing user changes.
2. Implement `scripts/doctor.sh`: host audit, available tools, path and storage diagnostics, ADB transport detection; no package installation.
3. Implement `scripts/collect-device.sh`: read-only ADB capture with device selection, explicit missing/permission-denied reporting and private raw vs sanitized reports. If no tablet is attached, implement the script anyway and test against mocked command outputs.
4. Implement `scripts/inventory-firmware.py`: file type/magic detection, SHA-256 streaming hashes, sizes, inventory JSON, candidate partition roles, unknown-format handling. Do not extract or modify original inputs in this script.
5. Implement `scripts/inspect-boot.sh` and `scripts/inspect-modules.py` as capability-aware tools. If inputs or tooling are absent, fail gracefully and document installation/usage; do not generate fake observations. Create tests with synthetic files and mocked executables.
6. Create `docs/STATUS.md`, `docs/device-facts.md`, `docs/recovery.md`, `docs/kernel-source-investigation.md` and `docs/compatibility-matrix.md` with explicit `UNKNOWN`/`NOT TESTED` values, actual findings and the next actionable gate.
7. Run shell syntax checks and Python tests. Run doctor and inventory against whatever real files are present. Do not pretend the device is connected.
8. Present the owner with exact commands for collecting the missing real data and the required stock/donor files. Do not block host-side implementation on a missing firmware download or device connection.

After completing M0/M1 infrastructure, work through subsequent milestones autonomously wherever evidence and inputs permit. Never use the absence of an OEM tree as a reason to invent hardware configuration or skip safety gates. Never start a huge kernel/AOSP checkout until you identify the correct branch and have confirmed storage requirements.

### Owner's initial commands (inside WSL)

```bash
mkdir -p ~/android/onn11
cd ~/android/onn11
# Place this AGENTS.md at the project root before launching Codex.
# Keep the repository and build files inside WSL's Linux filesystem.
git init
codex
```

If Codex CLI is not installed, use the official Codex installation instructions or open the WSL project with an already installed Codex-enabled editor. For the first agent message use:

> Read AGENTS.md. Implement the first-session deliverables now, starting with the host audit and read-only device collector. Check the current project and connected tablet, if present. Do not perform device writes. Continue with firmware inventory and kernel/KMI discovery wherever the inputs permit. Record actual findings and blockers, and give me the exact next owner-operated commands.

Once scripts exist, run the documented doctor and collection commands. Place legally obtained stock and donor firmware under `inputs/stock/` and `inputs/donor/` respectively. The agent should discover exact filenames and formats, not require guessed names or manually renamed partitions.

## 15. Reference documentation (verify current content and pin versions where needed)

- AOSP GKI architecture: https://source.android.com/docs/core/architecture/kernel/generic-kernel-image
- Stable KMI: https://source.android.com/docs/core/architecture/kernel/stable-kmi
- GKI releases: https://source.android.com/docs/core/architecture/kernel/gki-releases
- Kernel modules: https://source.android.com/docs/core/architecture/kernel/modules
- Android Common Kernel source: https://android.googlesource.com/kernel/common/
- AOSP kernel build instructions: https://source.android.com/docs/setup/build/building-kernels
- Android partition overview: https://source.android.com/docs/core/architecture/partitions
- Dynamic partitions: https://source.android.com/docs/core/ota/dynamic_partitions/implement
- Fastbootd: https://source.android.com/docs/core/architecture/bootloader/fastbootd
- DSU: https://source.android.com/docs/core/ota/dynamic-system-updates
- VINTF: https://source.android.com/docs/core/architecture/vintf
- AVB source/docs: https://android.googlesource.com/platform/external/avb/
- LMKD: https://source.android.com/docs/core/perf/lmkd
- Perfetto: https://perfetto.dev/docs/
- WSL command reference: https://learn.microsoft.com/windows/wsl/basic-commands
- Codex: https://developers.openai.com/codex/

Community projects mentioned in this brief are leads, not verified firmware compatibility claims. Record the actual sources used in the project and their exact revisions. The stock kernel version, available donor build, and source/KMI compatibility are the major unresolved technical questions at project inception.
