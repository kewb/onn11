# onn. 11 Tablet Pro Android port

ColorOS 17 Tablet Lite is the target for BOE model `100146660`, device `onn11TabletPro`. This repository contains the working discovery, stock firmware extraction, device configuration reconstruction and kernel analysis tools. The connected tablet runs DerpFest Android 16 with onn. vendor build `049`. The local build `102` boot chain is documented as a reference.

## Start in WSL

```bash
cd ~/android/onn11
ADB=/mnt/c/path/to/platform-tools/adb.exe
export ADB
bash scripts/doctor.sh
bash scripts/collect-device.sh --raw    # add --serial when more than one device is present
python3 -m unittest discover -s tests -v
```

`doctor.sh` lists available tools and tests the chosen ADB transport. It installs no packages. The collector writes a sanitized `device.json` and a mode-0700 capture directory. Keep the `private/` subtree local. `--modules` also attempts to read exposed DLKM module files.

## Analyze local firmware

Put original matching stock files under `inputs/stock/` and a full ColorOS tablet OTA under `inputs/donor/`. Inputs, extracted binaries, local tools and reports are ignored by Git.

```bash
python3 scripts/inventory-firmware.py inputs/stock inputs/donor
bash scripts/extract-firmware.sh '/path/to/stock or donor.zip' work/ota --dry-run
bash scripts/extract-firmware.sh '/path/to/full OTA.zip' work/full --unpack-payload
bash scripts/inspect-boot.sh '/path/to/vendor_boot.img' --output work/vendor-boot --avbtool tools/avbtool.py
python3 scripts/inspect-ramdisk.py work/vendor-boot/vendor_ramdisk.0 --output work/ramdisk
python3 scripts/inspect-modules.py work/ramdisk/files --output reports/modules.json
```

ZIP extraction selects Android images and OTA metadata. The payload route requires `payload-dumper-go` and verifies output against target partition sizes and hashes from the payload. Incremental OTAs require their exact base and a separate reconstruction workflow. Single sparse and `super` images are handled with `simg2img`, `lpdump` and `lpunpack` where applicable. Ext-family and EROFS files can be exported for inspection with `debugfs` and `fsck.erofs`. Split super, F2FS export, payload signature verification and filesystem repacking remain pending. A successful parse or hash comparison establishes file structure and consistency. Trust and provenance require independent verification.

## Reconstruct configuration

```bash
capture=$(ls -td reports/device-*/ | head -n 1)
python3 scripts/reconstruct-device.py "${capture}device.json" work/device-snapshot
```

The generator derives a `BoardConfig.mk` scaffold and a structured report with observed slots, super geometry when available, fstab entries and VINTF HAL descriptions. `--stock-tree` accepts an extracted tree containing `vendor/` and checks its fingerprint against the device capture where both are available. See [device facts](docs/device-facts.md), [recovery evidence](docs/recovery.md) and [status](docs/STATUS.md).

See [partition sizing and port references](docs/partition-sizing.md) for the live super budget and donor packaging experiments.

## Physical super expansion

```bash
python3 scripts/audit-super-device.py --adb "$ADB" --output reports/physical-super-live-N   # read-only
python3 scripts/plan-lp-metadata.py reports/physical-super-live-2/lpdump-all.txt reports/cos17-userspace-audit.json
python3 scripts/expand-super.py plan --size-gib 10 --sector-size 4096 --primary gpt-head.bin \
    --backup gpt-tail.bin --disk-bytes 57436798976 --dry-run
```

The tools only read and write local files. See [super expansion](docs/super-expansion.md) for the findings, the offline generator, the multi-device alternative and the prerequisites before any destructive step.

## LineageOS 23.2 device tree

The V2 device tree is published as the `lineage-23.2` branch of
[android_device_boe_onn11tabletpro](https://github.com/kewb/android_device_boe_onn11tabletpro),
with its history from `device/boe/onn11TabletPro` here. A Lineage tree synced with the
`lineage-23.2` local manifest of [android_manifest](https://github.com/kewb/android_manifest)
gets it at `device/boe/onn11TabletPro`, next to `vendor/boe/onn11TabletPro` and the sm6225
dependencies. `scripts/v2-build.sh` builds such a checkout in place and copies only the
staged kernel (`device/boe/onn11TabletPro-kernel`). Without it, the script still copies
this repository's `device/boe/onn11TabletPro`. The regen and check scripts still work on
the copy here. Nothing keeps the two in step: a change made on one side has to be carried
over to the other.

That manifest declares the same XiaomiCreek projects as `onn11.xml`, which
`scripts/v2-lineage-sync.sh` installs. Use one of the two in `.repo/local_manifests`, not both.

## License

Apache License 2.0 (`LICENSE`): the scripts, tools, tests, device tree, docs and the ColorOS
port code. Exceptions:

- `k2/src`: kernel module sources, GPL-2.0 like the kernel they build against (see the file
  headers where present).
- `k2/patches` and `kernel/k1-patches`: patches to the GPL-2.0 kernel, GPL-2.0.
- Imported work keeps its original authors and license.

No firmware, images or vendor binaries are in this repository; see
[android_vendor_boe_onn11tabletpro](https://github.com/kewb/android_vendor_boe_onn11tabletpro)
for the vendor files and their terms.
