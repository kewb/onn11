# ColorOS 17 partition sizing for onn11TabletPro

## What can be resized

Fastbootd can change logical allocations within physical `super`, subject to the liblp update-group ceiling, available extents, alignment and Virtual A/B use. Rebuilding the logical layout offline with `lpmake` is another way to express the same allocation. Neither operation creates new physical space. Preserve the target's vendor, ODM, DLKM, and hardware-specific boot chain while evaluating userspace. [AOSP fastbootd](https://source.android.com/docs/core/architecture/bootloader/fastbootd), [AOSP dynamic partitions](https://source.android.com/docs/core/ota/dynamic_partitions/implement?hl=en), [AOSP super sizing](https://source.android.com/docs/core/ota/dynamic_partitions/how_to_size_super)

The live UFS block metadata shows the following contiguous ranges in 512-byte sectors. The end sector is exclusive.

| GPT partition | Node | Start sector | End sector | Size |
| --- | --- | ---: | ---: | ---: |
| `super` | `sda6` | 69,696 | 12,652,608 | 6 GiB |
| `vbmeta_system_a` | `sda7` | 12,652,608 | 12,652,736 | 64 KiB |
| `vbmeta_system_b` | `sda8` | 12,652,736 | 12,652,864 | 64 KiB |
| `metadata` | `sda9` | 12,652,864 | 12,783,936 | 64 MiB |
| `userdata` | `sda10` | 12,783,936 | 112,181,208 | 47.40 GiB |

Growing `super` into the current userdata range requires relocating both `vbmeta_system` partitions, the encryption metadata partition, and the start of `userdata`. A full partition-level backup, a tested recovery transport that can restore the original GPT and boot chain, and a reviewed userdata migration plan are still missing. The accessible ADB backup does not provide those assets. Reading the geometry did not modify it. [AOSP partition roles](https://source.android.com/docs/core/architecture/partitions)

## Measured capacity

`reports/resize-device/lpdump-all.txt` from the live DerpFest tablet exposes the `_b` layout in metadata slots 0 and 1. The geometry declares three metadata slots. Slot 2 did not appear in the live dump. `product_b` is absent from the current logical map, while a `product_b-cow` allocation remains. The current snapshot state reports `none`, yet extents labeled `cow` consume 905.10 MiB. Keep them in the current-layout budget until a recovery-backed layout rebuild validates snapshot handling. [AOSP Virtual A/B](https://source.android.com/docs/core/ota/virtual_ab)

| Quantity | MiB |
| --- | ---: |
| Current active group limit | 6,140.00 |
| Currently free physical space in super | 326.27 |
| Current onn. `vendor`, `odm`, `vendor_dlkm`, `system_dlkm` | 763.95 |
| Maximum donor bytes under the group limit | 5,376.05 |
| Maximum donor bytes retaining current COW extents | 4,473.95 |
| All 11 donor system-side images plus target hardware | 7,359.06 |
| Minimum reduction against the group limit | 1,219.06 |
| Minimum reduction retaining current COW extents | 2,121.16 |

These are capacity bounds at 4 KiB alignment, with zero additional reserve. [Super expansion](super-expansion.md) gives the same budget at liblp 1 MiB alignment (−1,228 MiB) and per-profile figures for 8–12 GiB. Production planning must account for the measured repacked filesystem sizes, AVB and alignment overhead, and rollback space. The three core donor images alone fit the bounds and exclude the OPPO components needed by the launcher overlay and other tablet functionality.

## Porting patterns from comparable devices

- The Xiaomi Pad 6 ColorOS 17 port preserves a device-specific vendor and ODM from a LineageOS-family Android 17 base. It inserts the OPPO `my_*` trees into the corresponding directories at the root of its `system` filesystem, then builds five EROFS logical images. Its pinned script targets an 8.5 GiB physical `super`, a larger limit than the onn. tablet. Pinning source inputs, preserving file labels, and verifying sparse image size are relevant here. The port's vendor generation and boot-chain assumptions are different. [Pinned port script](https://github.com/Stefan-Atanasov/pipa-cos17-port/blob/2f05621397b326c5a9547191cc62ab2f8b637bc7/maintainer/port/port.sh), [pipa architecture](https://github.com/Stefan-Atanasov/pipa-cos17-port/blob/2f05621397b326c5a9547191cc62ab2f8b637bc7/ARCHITECTURE.md)
- The supplied `toraidl/coloros_port` COS17 branch can select and reuse individual payload partitions. Its device profiles account for each base ROM's particular logical partitions and assemble an image offline. Its common port inputs include the OPPO `my_*` family. A new target needs a reviewed base, mount design and image layout. [Pinned COS17 source](https://github.com/toraidl/coloros_port/tree/f6eb0ef8014fc779665db401c083c2b0c08e004b)
- OneOS publishes a 5.82 GB compressed OnePlus Pad 4 ColorOS image for an alternate guest-oriented workflow. The compressed download size gives no usable partition-size bound, and the listed tablets for the Pad 4 donor are untested. [OneOS donor image listing](https://github.com/fahadalijaved/OneOS/blob/main/docs/download-images.md)
- LineageOS and AOSP document device-specific retrofit layouts that reuse existing physical partitions. The documentation illustrates why retrofit recipes and instructions that reclaim `product` for an AOSP GSI cannot be transferred directly to the onn. ColorOS layout. The current logical snapshot lacks a standalone `product_b` to reclaim, and the donor overlays its app and framework trees onto `/product`. [AOSP retrofit](https://source.android.com/docs/core/ota/dynamic_partitions/ab_legacy), [AOSP GSI space example](https://source.android.com/docs/core/tests/vts/gsi?hl=en), [LineageOS retrofit template](https://github.com/LineageOS/lineage_wiki/blob/main/_includes/templates/device_upgrade.md)

## Dependencies and first build shape

The extracted donor `vendor_boot` ramdisk declares early, read-only `/my_*` mounts. It also overlays apps, privileged apps, libraries, framework and permissions onto `/product`, and selected audio paths onto `/system_ext`. Keep the target hardware vendor ramdisk as the hardware baseline. A port must provide the equivalent ColorOS content paths and mount order with its own AVB and SELinux design.

The donor `system.img` already contains empty root directories for the OPPO mounts. The most directly transferable layout to evaluate is to fold selected `my_*` trees into those directories inside `system`, while preserving the existing ColorOS pathnames and the donor overlay ordering. APK manifest inspection indexed 456 packages. The tablet launcher base `com.android.launcher` is in `system_ext`. Its tablet resource overlay is in `my_product`, while PadConnect and Screenshot are in `my_stock`. The dependency inventory also captures standard and native library declarations, XML/RC path references and OPPO manifest maps. It does not trace reflective calls or runtime loads.

The removable-preload sizing experiment omits only `my_product/del-app-pre` and `my_stock/del-app` from temporary EROFS images. This measures a size change, including apps such as Google Home and YouTube Music in the former and third-party store or note apps in the latter. Some of those paths also appear in the donor's `my_manifest` block maps. Before an actual repack, establish which metadata consumes those maps or app manifests and regenerate any required records. Keep the tablet overlay, core system packages and their dependencies in the first candidate.

## Repeatable local analysis

```bash
python3 scripts/plan-super.py reports/resize-device/lpdump-all.txt \
    reports/cos17-userspace-audit.json
python3 scripts/inspect-donor-deps.py work/cos17-trees
python3 scripts/measure-erofs.py work/cos17-trees \
    --partition my_product:del-app-pre --partition my_stock:del-app \
    --output reports/resize-device/erofs-sizing-repeat.json
```

The sizing tools operate on local inputs. `plan-super.py` accepts measured image lengths for additional scenarios. The sizing experiments use LZ4HC with 4 KiB blocks and 64 KiB physical clusters. The trial images are discarded. Production images still need validated Android ownership, capabilities and labels, an appropriate AVB scheme, and a distinct `checkvintf` run against the installed vendor.

## Trial repack results

| Scenario | Required group MiB | Group headroom MiB | Physical headroom with current COW MiB |
| --- | ---: | ---: | ---: |
| Donor images as supplied | 7,359.06 | -1,219.06 | -2,121.16 |
| Repack `my_product` and `my_stock` | 7,108.77 | -968.77 | -1,870.87 |
| Repack, excluding both removable-preload directories | 6,441.82 | -301.82 | -1,203.92 |

The preload-excluded experiment recovered 917.24 MiB against the original images. It still exceeded the group limit by 301.82 MiB and the physical budget retaining current COW by 1,203.92 MiB. These values omit additional production reserve.

Seven exact duplicate APK groups account for only 505,682 unpacked bytes. Duplicate APK removal alone offers little leverage. The original EROFS inode data puts Oplus Games at 82.91 MiB, Google Velvet at 189.24 MiB and the `aging_video.mp4` asset at 40.88 MiB. These are individual compressed footprints for further investigation, rather than measured savings from a production repack. Verify service dependencies, device provisioning, and the first-boot setup flow before making any exclusion. The next layout to test offline is the pipa-style consolidated `/my_*` tree with a reviewed list of additional removals.

An offline consolidation trial placed all eight my_* trees into the matching system-root directories and verified 5,174 files and symlinks against their source identities. The fixture was discarded after verification. See reports/resize-device/fold-consolidation.json. Production mount ordering, labels, and boot behavior remain pending.
