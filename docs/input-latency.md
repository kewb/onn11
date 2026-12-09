# Display and touch latency (2026-12-09)

User report: the ColorOS port feels sluggish overall at 90 Hz. Findings on K1.2 with the port module
installed.

## Display

- The panel runs at 90 Hz: all DisplayModeDirector votes allow 90, and SurfaceFlinger drops to 60 only
  when nothing on screen changes, returning to 90 on touch (normal content-based switching).
- Vendor vsync timing: late SF -5 ms, late app +1 ms. At an 11.1 ms period SF starts each frame
  16.1 ms before it is shown and the app 32.3 ms before, about three frames from input to display.
- `debug.sf.enable_advanced_sf_phase_offset=1` (vendor) makes SurfaceFlinger take its SF offset from
  the display HAL (-4999999 ns in every set) and ignore the `high_fps_*_sf` props. The app props
  still apply, so changing only those lengthened the pipeline by 5 ms.
- Change (`system.prop`): advanced offset off; late SF +1 ms / app -4 ms (SF 10.1 ms, app 16.1 ms,
  about 6 ms shorter); early and GPU sets pinned to the vendor values (app +1 ms, SF -5 ms), because
  their app offsets otherwise default to the late value.
- Verified with `dumpsys SurfaceFlinger`: late app -4 / SF +1, early and GL app +1 / SF -5.
- 20 injected launcher swipes at about 2 min uptime: 0 new SurfaceFlinger missed frames in the second
  run (6 in the first). Launcher jank 6-10% at that uptime, app-side. No same-conditions A/B against
  the vendor timing yet.

## Touch (FocalTech FT8206, `fts_ts`, driver "FocalTech V4.1 20230424")

- Report rate while a finger moves: 6 ms between reports (167 Hz; `getevent -t`, 911 reports over
  52 swipes), almost two samples per 90 Hz frame. The rate is not the bottleneck.
- On every swipe the second report after touch-down comes 12-39 ms (about 20 ms) after the first,
  then a steady 6 ms. Seen in 51 of 52 swipes, including swipes less than 1 s apart.
- Controller registers (read through `fts_rw_reg`): 0x86=01 (monitor mode when no finger), 0x87=05
  (after 5 s), 0x88=06 (6 ms active period), 0x89=0x21 (~33 ms idle period). The first touch after a
  5 s pause can be detected up to ~33 ms late.
- Change (`service.sh`, `touch_active`): write 0x86=00 after boot and re-check every 5 s while the
  backlight is on. Verified: the register reads back 00 and holds across reboots.
- `fts_rw_reg` format: `86` selects a register for reading, `8600` writes one byte. `86 00` (5 or
  more characters) goes to the driver's multi-byte command parser and does not write 0x86.
- Do not read `fts_hw_reset`: reading it resets the touch IC.
- Not addressed: the ~20 ms gap after touch-down is likely the firmware confirming a new finger, and
  there is no driver source to change it. The maximum report rate is unknown (0x88 below 6 is
  untested; on an in-cell TDDI panel the scan is usually tied to display timing).

## Open

- Same-conditions A/B (settled, about 10 min uptime) of vendor vs new SF timing: jank, missed frames.
- Touch-to-display latency measurement (input-to-present tracing or a high-speed camera).
