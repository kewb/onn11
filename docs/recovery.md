# Recovery evidence and owner-operated checks

Recovery readiness is pending. The live vendor firmware fingerprint ends in `/049`. Existing local images declare `/102`. Slot-B vendor boot lacks a valid header, and slot-A has a 5.15.123 kernel paired with 5.15.148 early-boot modules. The public community folder is labeled `/027` and has a comparatively small `super.img` and patched examples. Its full restore coverage is unverified. [Community archive contents](https://sourceforge.net/projects/onn-11-pro-tablet-2024/files/Firmware-642_14_U_027/), [community incremental OTAs](https://sourceforge.net/projects/onn-11-pro-tablet-2024/files/OTA/Incremental_OTA/)

Obtain exact `049` recovery assets with provenance and checksums. Prioritize a full OTA or a verified physical/logical stock image set covering `boot`, `init_boot`, `vendor_boot`, `dtbo`, `recovery`, `vbmeta`, `vbmeta_system` and the complete dynamic partitions. Keep backups on a separate physical drive. Preserve provisioned data and calibration on the tablet.

The owner confirmed the bootloader is unlocked. To reconcile conflicting Android flags, the owner can run these read-only commands once the tablet is manually in the bootloader and the Windows host sees it. Save outputs locally and redact hardware identifiers before sharing.

```text
fastboot devices
fastboot getvar unlocked
fastboot getvar current-slot
fastboot getvar is-userspace
fastboot getvar partition-size:super
fastboot getvar partition-size:boot_b
fastboot getvar partition-size:vendor_boot_b
```

Exact restore instructions depend on verified image and slot coverage. Keep the bootloader unlocked. Temporary boot, fetch, fastbootd recovery and EDL recovery remain unverified for this tablet. No flash or restore procedure has been attempted.
