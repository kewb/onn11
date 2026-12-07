# Firmware intake and local backup

## Stock firmware

The XDA thread for model `100146660` links a community firmware dump labeled `102` and the older SourceForge files labeled `027`. Its four pages yielded no complete `049` image set. The `102` boot-chain files previously found on this PC fail the `038 → 049` payload’s expected source hashes. The Google OTA catalog listed incremental updates for `027 → 038` and `038 → 049`. Both downloaded OTA ZIPs matched the SHA-1 identifiers in the Google CDN filenames. The manifests declare source and target SHA-256 digests for each partition. Recovering the complete target requires a complete matching source image set. [XDA exact-model thread](https://xdaforums.com/t/aio-guide-onn-11-pro-tablet-2024-100146660-root-firmware-otas-gsi.4709806/), [community dump discussion](https://xdaforums.com/t/aio-guide-onn-11-pro-tablet-2024-100146660-root-firmware-otas-gsi.4709806/post-90492631), [OTA chain](https://otachecker.com/device/onn/onn11TabletPro)

The published `027` `super.img` is 251,437,056 bytes. SHA-256 validation of its logical-partition metadata confirmed a declared 6,442,450,944-byte raw super device, with system, product, vendor and DLKM extents past the download boundary in all three metadata slots. The file is truncated. The original OTA ZIPs are in `inputs/stock/`, and the stock manifest audit and geometry are under `reports/`.

Three exact-build `049` artifacts were reconstructed offline through both OTA steps. `init_boot.img` and `vbmeta.img` are in `work/stock-049-verified/`. `dtbo.img` is in `work/stock-049-dtbo/`; the raw `027` DTBO prefix was fetched by HTTP range and checked against the OTA’s source SHA-256 before the chain ran. All three resulting files match the `049` target lengths and SHA-256 hashes. The protected boot, vendor boot, and full logical images remain missing from the restore set.

## Donor package

The owner supplied `cos17.zip` (7,507,191,872 bytes), SHA-256 `b21313f54483dccce35dbfd1b5eca105d3b13dbe5df9b0f9aaed62b0c2e8fa04`. OTA metadata reports OnePlus Pad 4 `OPD2514_17.0.1.200(EX01)`, Android 17 SDK 37, and security patch `2026-11-01`. The payload is flagged partial, minor version 9. The selected partitions have no source extents or source image requirement. Seven extracted EROFS images matched both the declared target lengths and target SHA-256 values.

| Donor partitions | Bytes |
| --- | ---: |
| `system`, `system_ext`, `product` | 1,906,601,984 |
| `my_product`, `my_stock`, `my_region`, `my_manifest` | 5,007,523,840 |
| All seven extracted images | 6,914,125,824 |
| Current onn. dynamic group limit | 6,438,256,640 |

The seven images already exceed the entire group by 475,869,184 bytes without counting stock vendor/ODM/DLKM. `my_product` contains apps and framework artifacts, and `my_stock` contains apps and 64-bit libraries. Inventory their actual dependencies before choosing which contents can be merged or omitted. The donor includes an FCM level-7 framework matrix with 5.15.41 kernel entries. The running 5.15.123 kernel is above the listed patch floor. Full kernel config, HAL instances, SELinux and runtime compatibility remain to be tested. Sampled `app_process64` and `linker64` are AArch64 with 16 KiB-aligned load segments that are also congruent for 4 KiB pages. The sample does not establish compatibility of the whole donor.

Working images are in `work/cos17-userspace/`. Read-only filesystem exports are in `work/cos17-trees/`. See `reports/cos17-userspace-audit.json` for per-image and source-dependence evidence. Extraction used `ssut/payload-dumper-go` version `2.1.0`, with its published Linux amd64 release archive verified against SHA-256 `bbbb53a71955c69272afdef7bc7e83a1bb1770f453d0c21dcaf61a3ba0463c11`. [Extractor release](https://github.com/ssut/payload-dumper-go/releases/tag/2.1.0)

The user-supplied `toraidl/coloros_port` `COS17` branch was read at commit `f6eb0ef8014fc779665db401c083c2b0c08e004b`. Its current profiles target OnePlus/OPPO phones, with no `onn11TabletPro` profile. Its selective extraction and staged layout can inform local work. Its hardware-specific scripts were not run. [Pinned repository revision](https://github.com/toraidl/coloros_port/tree/f6eb0ef8014fc779665db401c083c2b0c08e004b)

## Local backup

The installed DerpFest system was backed up outside Git. The private backup contains 563 shared-storage files verified against the live tablet byte for byte, all 15 third-party APK sets with ZIP CRC validation, 9,030 readable system-tree regular files, and device metadata. The ADB shell could not read protected app data or raw `boot`, `vendor_boot`, `dtbo`, `vbmeta` or `super` block devices. The backup provides accessible data and file-level evidence. A full, independently restorable disk backup remains pending.
