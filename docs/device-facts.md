# onn. 11 Tablet Pro device facts

Evidence collected over ADB on 2026-12-05. The richer local report is `reports/device-20261205T183103Z-25b8d2wd/device.json`. Its private directory holds the running kernel configuration, vendor metadata and `lpdump` output. The owner identified the running ROM as a DerpFest GSI and confirmed the bootloader is unlocked.

| Item | Evidence |
| --- | --- |
| Device | BOE `100146660`, codename `onn11TabletPro` |
| Platform | `ro.board.platform=bengal`, `ro.soc.model=SM6225`, hardware `qcom`. GPU reports `Adreno610v2`. |
| Current system | Owner reports DerpFest GSI. System reports Android 16, SDK 36, `BP2A.250805.005`, incremental `1762736362`, patch `2025-11-01`. The GSI advertises the onn. `049` Android 14 fingerprint. |
| Vendor | `onn/onn11TabletPro/onn11TabletPro:14/UKQ1.231121.002/049:user/release-keys`, vendor patch `2025-05-05`, vendor SDK/API and VNDK `33`, first product API `34`. |
| Running kernel | `5.15.123-android13-8-00033-g39606e3309fc-ab10974680`, ARM64, 4096-byte pages. Android clang 14.0.7 build `8508608` based on `r450784e`. |
| ABI | `arm64-v8a,armeabi-v7a,armeabi`. GKI lineage `android13-5.15`, KMI generation `8`. Exact `049` vendor DLKM ABI remains unverified. |
| CPU | `policy0` covers CPUs 0–3, capacity 433, 300–1900.8 MHz. `policy4` covers CPUs 4–7, capacity 1024, 300–2803.2 MHz. Both report the `walt` governor. Full frequency tables are in the capture. |
| Memory and storage | `MemTotal=3740524 kB`. The device exposes a Qualcomm UFS controller and `sda` model `SCA64GB`. |
| Display | Physical `1280×1840`, density 280 dpi. |
| Security state | SELinux enforcing. Owner reports unlocked. Android properties report `locked`, `flash.locked=1` and `verifiedbootstate=green`. Fastboot-side verification is pending. |
| Boot partitions | Physical slot pairs for boot, init_boot, vendor_boot, DTBO, recovery, vbmeta and vbmeta_system. Active slot `_b`. Live properties report DTB index `3` and DTBO index `3`. |
| Dynamic partitions | Super 6,442,450,944 bytes. Active group `qti_dynamic_partitions_b` max 6,438,256,640 bytes. `lpdump` reports metadata 10.2, three slots and Virtual A/B. Live logical slot B includes `odm`, `system`, `system_ext`, `system_dlkm`, `vendor` and `vendor_dlkm`. `product_b-cow` is visible while `product_b` is absent from the current mapper. Use matching stock images to confirm stock logical layout. |
| VINTF | Live vendor manifest declares target FCM level 7. The reconstruction reads two fstabs and 25 vendor VINTF descriptors covering 68 named HALs. |
| DSU, zram and kernel pressure | Current GSI returns `false` for the DSU feature probe. GPU frequency, zram and PSI reads were restricted by the shell. Presence and working stock DSU remain UNKNOWN. |
| OEM DT and boot header | Exact `049` boot images and live binary FDT were inaccessible to the default ADB shell. Local `102` hardware artifacts are detailed below. |

## Build 102 boot-chain reference

`$env:USERPROFILE\Downloads\102_boot_chain` contains local images. AVB identifies boot and slot-A vendor boot as `onn/onn11TabletPro/onn11TabletPro:14/UKQ1.231121.002/102:user/release-keys`. The slot-B boot kernel reports the same release, build timestamp and compiler as the running tablet and has an identical decompressed config SHA-256, `34262dccbf163daab69f3f9408cf9f295402ffa03d2dcef64f7553bcc5e09040`.

- `boot_b.img` has a version 4 header and 4096-byte image pages. The extracted uncompressed ARM64 `Image` is 46,819,840 bytes and hashes to `2f0561dd93ac1974cea11719e076bbf00121b6f303b35295f9184a07cda753bb`. Both saved boot kernels match the Google-certified GKI artifact byte for byte.
- `vendor_boot_a.img` has a version 4 header, a legacy LZ4 vendor ramdisk, one ramdisk table entry, 152 bytes of bootconfig and eight concatenated DTBs. The base DTB at index 3 identifies `qcom,khaje`. `vendor_boot_b.img` has no recognizable vendor boot header.
- `dtbo_a.img` and `dtbo_b.img` are byte-identical. The table contains 45 overlays, all decompiled locally with `dtc`. Overlay 3 identifies a Khaje IDP. The live properties identify index 3, and the exact live DTB/DTBO hashes remain UNKNOWN.
- The slot-A vendor ramdisk contains `fstab.default`, `fstab.emmc`, init rules and 232 modules. Their `vermagic` identifies kernel 5.15.148, and `modinfo` reported no signer fields. The module report records six module lists and 2,612 unique required symbol CRCs. Both saved boot images contain 5.15.123, so the saved slot-A boot and vendor ramdisk are an ABI mismatch.

The first `BoardConfig.mk` under `device/boe/onn11TabletPro` contains only confirmed Android architecture and board settings. The richer generated report and firmware binaries remain local under `work/`.
