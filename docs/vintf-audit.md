# Phase B: VINTF / compatibility audit

**Date:** 2026-12-06.

**Device state:** ColorOS 17 `OPD2514_17.0.1.200(EX01)` (Android 17), onn. 049 vendor/odm,
our K1 kernel, `onn11_cos_port` Magisk module active.

**Status:** finished. Every item below has an action.

**Inputs and reproduction:**
- Raw data, collected read-only on the device: `reports/vintf-audit/raw/`. It is
  gitignored, and the serial number and Bluetooth address are redacted from it.
  - `vintf` (all modes), `lshal`, `service list`, `getprop`;
  - every partition's `etc/vintf`;
  - `servers.txt`: HAL instance → server PID → executable.
- Analysis:
  - `scripts/vintf-audit.py` → `reports/vintf-audit/audit.json`;
  - `scripts/v2-check-vintf-servers.py` → `reports/vintf-audit/v2-manifest-check.txt`.

## 1. Verdict: the stack is VINTF-compatible

The platform's own check (`/system/bin/vintf`, libvintf) on the running combination:

| Check | Result |
|---|---|
| Device HAL manifest ↔ framework compatibility matrix (level 7) | GOOD |
| Framework HAL manifest ↔ device compatibility matrix | GOOD |
| Runtime info (K1 kernel 5.15.211, config, sepolicy 33) ↔ framework matrix | GOOD |
| `VintfObject::checkCompatibility` | GOOD |
| Deprecation check against the device manifest | GOOD |

Facts that matter:
- **Framework matrix schema.** The Android 17 framework matrices use schema 9.0, which has
  no `optional` attribute: every HAL is optional. So compatibility here reduces to versions
  and the kernel, not HAL presence. A HAL the vendor lacks is a missing *feature*, never a
  VINTF failure.
- **Original 049 manifest.** The device result covers the Magisk-patched vendor manifest
  (§2). `vintf-audit.py` cross-checked the original 049 manifest against the same level-7
  matrix: 0 required HALs missing. The only differences are the OMX and CAS entries, which
  the matrix accepts either way.
- **Kernel.** Our K1 kernel meets the level-7 kernel requirements.
- **Fallback-proof.** Nothing in the matrices requires a version the onn. vendor lacks.
  The Android 17 framework does keep `compatibility_matrix.7.xml`; it is not just tolerated.

## 2. What the Magisk module changes in VINTF

These are bind mounts over vendor files, from `/proc/mounts`:

| File | Change | Bake action (phase C) |
|---|---|---|
| `/vendor/etc/vintf/manifest.xml` | `android.hardware.media.omx@1.0` (`IOmx`, `IOmxStore`) removed: the 32-bit OMX service can't run on a 64-bit-only system | Ship the patched manifest in the baked vendor image. V2 already drops OMX (`HAL_DROP`) |
| `/vendor/etc/vintf/manifest/android.hardware.cas@1.2-service.xml` | emptied: the CAS service crash-looped | Same: patched file in the vendor image. V2: keep CAS only if the source-built 64-bit `cas@1.2-service` runs; otherwise drop it |

## 3. Declared but not running

| Instance(s) | Why | Action |
|---|---|---|
| `vendor.qti.hardware.alarm@1.0`, `factory@1.1`, `wifi.wifilearner@1.0`; AIDL `wifi.hostapd` | `disabled` services that start on demand when a client asks | none |
| IMS: `imscmservice@2.2`, `uceservice@2.3`, `ims.callinfo@1.0`, `ims.factory@1.1/2.2` | `imsdaemon` is stopped; no modem (Wi-Fi only) | Bake: drop these declarations with the IMS blobs. V2: already dropped |
| Framework (donor `/system/etc/vintf/manifest.xml`): `vendor.oplus.hardware.commondcs`, `hummingbird`, `oplusSensor.ISensorFeature`, `osense.client` | Served on OPPO devices by OPLUS components this port does not have | No lookups seen this boot. Bake: give each a `service_contexts` dead label (`onn11_dead_service`, §5 of the decision doc), so a future `waitForService` fails at once instead of blocking. Re-check after each donor update |

## 4. Running but not declared in VINTF

| Instance | Server | Action |
|---|---|---|
| `vendor.oplus.hardware.charger.ICharger`, `performance.IPerformance`, `vendor.qti.qspmhal.IQspmhal` | `onn11compat.jar` (system process; works through the broad `sepolicy.rule`) | Bake as planned (decision doc §5): system_ext service, `onn11_compat` domain, `onn11_compat_service` type. `IUrcc` is already declared by the donor framework manifest |

## 5. Missing features (HALs the framework knows and the vendor lacks)

The level-7 framework matrix lists 472 HAL entries that the vendor does not provide
(`audit.json`, `fcm7_vs_live_device_manifest.optional_not_provided`). Almost all are for
other hardware. The ones that cost this device something were already found during
bring-up, and the VINTF data confirms them:

| HAL | Effect | Status |
|---|---|---|
| AIDL `vendor.qti.hardware.perf2.IPerf` (vendor has HIDL `perf@2.3` only) | No Dolphin frame boosts in SurfaceFlinger | Lost (`vendor.perf.dolphin.enable=false`) |
| AIDL `vendor.qti.gnss.ILocAidlGnss` | QTI izat extensions; AOSP GNSS works | Lost (`stop loc_sys_service`). V2 open item 5 re-checks it |
| OPLUS camera feature config, OPLUS audio effect | ColorOS camera app features; sound-effect toggles | Lost (no OPLUS odm) |
| Biometrics face | No face unlock | Lost (feature XML without face) |

## 6. Why target-level stays 7 (raising it is not possible)

`compatibility_matrix.8.xml` would reject 16 of the vendor's HALs:
- HIDL HALs that level 8 no longer accepts: atrace, boot 1.2, camera.provider 2.4, drm 1.3
  (wfdhdcp), gatekeeper 1.0, composer 2.4, sensors 2.1, thermal 1.0/2.0, usb 1.2,
  usb.gadget 1.1, wifi 1.6;
- older versions: allocator 4.0 (level 8 wants AIDL v2), `IPower` v3 (wants v4),
  `ISupplicant` v1 (wants v2).

The closed blobs implement exactly these versions. That confirms the rule against fake
VINTF levels: level 7 is the honest level, for 049 and for V2.

## 7. V2 vendor tree: findings

`v2-check-vintf-servers.py` maps each HAL declared by V2 to its server on the live 049
device, then checks whether V2 ships that server.

| Result | Count |
|---|---|
| Declared instances | 55 |
| Served by an executable V2 ships (blob, `source-built.txt` or `device.mk`) | 49 |
| Served by system-side processes (`mediaswcodec` APEX, cacert app); nothing to ship | 2 |
| Passthrough (mapper) | 2 |
| On-demand, server shipped | 2 |
| Declared with no server on 049 | 0 |

**Bug found: `HAL_DROP` removes declarations that kept services still register.**
On 049 these services register all of the instances below, and every one is declared
(`vintf-audit.py`: 0 HIDL instances registered without a declaration).

AOSP hwservicemanager refuses to register an instance that is not in the VINTF manifest.
This device launched on Android 13, so the check applies. So on V2 these services' calls to
`registerAsService` would most likely fail. What each service then does (log and carry on,
or abort and restart in a loop) is not known. Confirm on V2's first boot.

| Kept service | Instances it registers, dropped by `scripts/v2-gen-vendor-config.py` |
|---|---|
| `cnd` (kept for CNE/WQE) | `vendor.qti.data.factory@2.0–2.7`, `vendor.qti.hardware.data.latency@1.0`, `vendor.qti.hardware.mwqemadapter@1.0` |
| `android.hardware.bluetooth@1.0-service-qti` | `com.dsi.ant@1.0::IAnt` |
| `vendor.qti.hardware.soter@1.0-service` | `vendor.qti.hardware.soter@1.0::ISoter` |

**Fixed 2026-12-06.** Rule: a HAL is dropped only together with its server.
- `HAL_DROP` no longer drops `vendor.qti.data.factory`, `vendor.qti.hardware.data.latency`,
  `vendor.qti.hardware.mwqemadapter` or `com.dsi.ant`. It drops 13 HALs instead of 17.
- SOTER is dropped completely: a `blob-decisions.tsv` rule removes the service, its rc, the
  provisioning tool and both libraries (no fingerprint sensor). The list goes from 1191 to
  1186 entries, and the closure check from 700 to 696 ELFs, still with 0 unresolved.
- `scripts/v2-check-vintf-servers.py` is now a gate in `v2-regen.sh`:
  - it fails when a declared HAL has no shipped server, or a shipped blob registers an
    undeclared instance;
  - it warns for source-built servers.
- Negative control: on the tree before the fix, the gate failed with exactly the 12 known
  errors (cnd ×10, ANT, soter). After the fix: 0 errors, and 8 warnings, all for
  source-built servers. `tests/test_v2_check_vintf_servers.py` covers both failure kinds.

**To confirm after the first Lineage build:**
- The source-built HALs (`boot@1.2`, `drm` clearkey, `health`, `memtrack`, `wpa_supplicant`
  `ISupplicant`) install their own VINTF fragments through Soong. Check the built
  `vendor/etc/vintf` against the live server list.
- `vendor.qti.hardware.wifi.supplicant.ISupplicantVendor` (QTI supplicant extension) is
  served by the 049 `wpa_supplicant`. The Lineage source build will not provide it. Check
  that the ColorOS Wi-Fi stack does not need it.
