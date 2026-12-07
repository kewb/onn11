# ColorOS 17 Tablet Lite compatibility

| Interface | Current evidence | Gate |
| --- | --- | --- |
| Android 16 system | DerpFest GSI is running on the tablet, owner-confirmed. | Capture hardware baselines before changing userspace. |
| Android 17 tablet donor | OnePlus announced ColorOS 17 for Pad 4. OPPO lists Pad 3 Pro and Pad 5 in its December rollout. | Obtain a full vendor-hosted OTA and verify the build, SDK, ABI and system partitions. |
| VINTF | Vendor target FCM 7. Real manifest fragments, interfaces and matrices saved. | Run `checkvintf` with donor system partitions and target vendor/ODM file trees. |
| Native userspace | Target is arm64 with 4 KB kernel pages. | Verify donor ELF load alignment, APEX/ART requirements, instruction support and linker dependencies. |
| Boot chain | Running GKI lineage identified. Exact `049` boot chain and rollback assets pending. | Establish recovery coverage before any owner-operated boot test. |
| Super capacity | 6 GiB total live super capacity with the current GSI layout. | Size and verify each donor image against exact stock partition groups. |
| Tablet UI and hardware | Display size and density established. | ColorOS UI, audio, touch, camera, suspend, networking, thermal and encryption are NOT TESTED. |

Treat OPPO Pad 3 Pro and OnePlus Pad 4 as donor candidates for offline analysis. The package names and release chronology alone cannot determine ELF, VINTF or partition fit. [OnePlus Pad 4 release thread](https://community.oneplus.com/thread/2241562814776868868), [OPPO tablet rollout](https://www.oppo.com/en/coloros17/)
