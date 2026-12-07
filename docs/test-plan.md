# Verification plan

- Run the WSL doctor with an explicit ADB executable, `bash -n` for shell scripts, Python bytecode compilation and the synthetic unit tests. The fixtures use no live device.
- Inventory input file sizes, hashes and formats. Check exit status on corrupt and incremental firmware. Preserve the original images and compare generated content against declared hashes when available.
- For a candidate kernel, compare release, page size, configuration, module dependencies, required symbol CRCs, signature metadata and boot image structure. Validate against the existing vendor baseline before testing a custom kernel with ColorOS.
- Establish a stock or current-GSI hardware baseline. Record repeated app launches, frame-time distribution, memory pressure, suspend, temperatures, charging and radio behavior at comparable conditions. The current DerpFest results should be labeled as such.
- When a recovery-backed ColorOS boot is separately approved, evaluate the tablet UI, audio, display, storage, Wi-Fi/Bluetooth, camera, touch, power and security behavior before adding Lite removals or tuning.

## Completed checks

Two read-only ADB captures and a WSL doctor run succeeded. Ten synthetic tests passed. The extraction and inspection path validated the published Google GKI ZIP, the local boot images, eight base DTBs, 45 DTBO entries and the build `102` vendor ramdisk module inventory.
