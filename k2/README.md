# K2: rebuild every onn. vendor kernel module from source (5.15)

Goal: every vendor `.ko` that onn. 049 ships (vendor_ramdisk + vendor_dlkm, 283 unique
modules; the 2 system_dlkm modules are K1's) rebuilt from source, and each rebuilt
module able to **replace its stock binary on its own**. Per-module status:
[docs/MODULES.md](docs/MODULES.md). Nothing here has been written to the device.

## What "swappable" means (the gate)

`tools/swapgate.py` checks one rebuilt module against the full **stock** set plus
the K1 kernel, never against other rebuilt modules. Specs of the stock modules are
in `spec/` (`tools/modspec.py`). A module passes when:

- identity: same `name`; same vermagic after the first space (with MODVERSIONS the
  release part is ignored, which is why stock 5.15.148 modules load on K1 5.15.211);
  `alias` and `parm` names a superset of stock;
- exports: every symbol a stock module imports from it is exported with the CRC
  that consumer expects;
- imports: every import resolves with an equal CRC, to K1 `vmlinux.symvers` (and
  the symbol is in K1's `abi_symbollist`, as an unsigned module needs) or to a
  stock module's export.

Two weaker states are counted apart from PASS (see MODULES.md):

- **GROUP-PASS**: modules that export to each other with stock-specific CRCs (the
  Richtek TCPC stack and the SGM chargers) fail alone. `tools/groupgate.py` checks a
  closed set G as one unit: every member import resolves to K1, to another member's
  rebuilt export, or to a stock module outside G with equal CRC, and every stock module
  outside G that imports from a member gets the CRC it expects. G is swapped together
  or not at all.
- **PASS (CRC-pinned)**: the module passes only because some export CRCs are set to
  the stock value instead of computed by genksyms (`docs/crc-pins.json` lists each
  pin and why it is safe). Used once: `focaltech_fts` exports `fts_data` and
  `fts_notifier_callback_init`, whose CRCs hash `struct fts_ts_data`; its only
  importer, msm_drm, loads the `fts_data` pointer and hands it back to
  `fts_notifier_callback_init` without dereferencing it, so the layout cannot matter
  to it. The pin hides the export from genksyms (`#ifdef __GENKSYMS__`) and sets
  `__crc_<sym>` with `.set`.

Fidelity (shared defined function names / stock ones) is reported, not gated.
Self-test: all 283 stock modules pass against K1. The creek (Redmi 15) prebuilt
modules pass for 230 of 267, so the gate does discriminate.

## Sources (pinned)

| Part | Source | Pin | Why this one |
|---|---|---|---|
| msm-kernel (in-tree vendor modules) | CLO `clo/la/kernel/msm-5.15` | `KERNEL.PLATFORM.2.0.r1-15900-kernel.0` (5.15.123, ACK `android13-5.15-2023-11_r1`) | Stock modules show 5 source facts (q6v5 `qcs605-modem-pas` alias, no `gpi_update_multi_desc_flag`, pmic-voter linked into qg/smb, no SCUBA arch, clk PLL config CRCs) that hold only for r1-15000…16500. r1-18200 (the 5.15.148 tags) gave 200/214; r1-15900 gives 213/214. |
| Techpacks (audio, display, gfx, video, camera, mmrm, securemsm, dataipa, datarmnet(-ext), wlan platform/qcacld/cmn/fw-api, bt, touch) and NXP NFC | CLO `clo/la/platform/vendor/...` | revisions from `LA.VENDOR.13.2.1.r1-09200-DIVAR.QSSI14.0` | Stock vendor strings say `LA.VENDOR.13.2.1.r1`; stock `qca_cld3_wlan` reports `2.0.9.21L`, which is qcacld `20bb9c64`, only in the 09200 manifest. |
| Richtek TCPC / PD (`tcpc_class`, `tcpc_rt1711h`, `rt_pd_manager`) | MiCode `creek-v-oss` `drivers/usb/typec/tcpc` | branch head at fetch | Not in CLO; creek is the same SoC/KMI. |
| `aw882xx_dlkm`, `awinic_sar` | MotorolaMobilityLLC `motorola-kernel-modules` (`sound/soc/codecs/aw882xx_dlkm`, `drivers/misc/awinic/sarsensor`) | `df9767e77a5450c421538e323dccb1d5213aa50a` | Same Awinic driver versions as stock. aw882xx: `tools/aw882xx-stage.sh` applies `tools/aw882xx_onn_patch.py` (no MTK DSP; stock DT `rename-flag` naming `aw882xx_smartpa_<ch>` / `aw882xx-aif-<ch>` that machine_dlkm links to; controls named by sound-channel; `aw_dev_<ch>_volume`). awinic_sar: aw963xx only, stock input names. |
| `focaltech_fts` | realme `realme_C51_C53_Note50_C60_C51_N53-AndroidU-kernel-source` (FocalTech V4.1 SPI) + Vilez0 `kernel_samsung_sm-x210` (test framework, FT8203 base) + CLO touch-drivers (panel notifier glue) | realme `dc9bfd6f17e9555972307fcc605f6bd3db006a6a`, SM-X210 `5eb179df914837d048fc32bac0b1518c9e49ad6d` | `tools/fts-stage.sh`: `fts_onn_patch.py` (FT8206 id, onn GPIO/lcdid/ESD/edge-suppression hooks read from the stock binary) and `fts_mk_ft8206_test.py`. Firmware (`fw_onn_{1,2,3}.i`) is extracted from the stock `.ko` at build time by `fts_fw_extract.py` and never committed. |
| onn./BOE drivers (`boe_backlight`, `boe_bias_driver`, `cw2218_fuel_gauge`, `sgm41513_charger`, `sgm41543d_charger`, `usb_otp`, onn changes to `fsa4480-i2c`) | none published | — | Reconstructed from the stock binaries, using OnePlus mt6789, neel0210 Samsung A14, Motorola kernel-mtk, CellWise cw221X and mainline sgm41542 code as references. |

A module built from a different or reconstructed source is "interface-equivalent, needs
device test" (MODULES.md notes), never "rebuilt-identical".

Toolchain: Clang r450784e (the one in K1's manifest and in every stock module's
`.comment`).

## Kernel config

`gki_defconfig` + `vendor/bengal_GKI.config` (what `build.config.msm.bengal`, VARIANT=gki
does), then `config/onn-delta.config`. The delta holds only differences proven by the
stock set: `CONFIG_QCOM_VA_MINIDUMP` off (no stock `qcom_va_minidump.ko`, and no stock
module imports `qcom_va_md_*`).

## Build

Layout mirrors Qualcomm's (`kernel_platform/msm-kernel` next to `vendor/...`), because
dataipa's Kbuild includes `$(srctree)/../../vendor/...`.

```
git -C <kp>/msm-kernel apply $PWD/patches/*.patch    # onn changes to CLO: fsa4480, pinctrl-khaje
tools/build-msm.sh <kp>/msm-kernel <kp>/out 30      # kernel + in-tree modules
tools/build-techpacks.sh <kp>                       # all techpacks, dependency order
tools/fts-stage.sh                                  # vendor/onn/focaltech (+ firmware from the stock .ko)
tools/aw882xx-stage.sh                              # vendor/onn/aw882xx
cp -r src/onn/{misc,sgm,tcpc,awinic_sar} <kp>/vendor/onn/   # the rest, as committed
tools/build-ext.sh <kp> vendor/onn/<dir>            # each vendor/onn dir
tools/gate-tree.sh gate.json <kp>/out <kp>/vendor   # gate every stock-named .ko
tools/status.py <kp> gate.json > docs/MODULES.md
```

Build quirks that the vendor makefiles normally hide:
- qcacld: the header probes for `CFG80211_*` don't fire in an `O=` external build, so
  they are passed as `KCFLAGS`; `-DCFG80211_SINGLE_NETDEV_MULTI_LINK_SUPPORT` is needed
  for the 4-argument `cfg80211_ch_switch_notify`. The module is built as `wlan` and
  installed as `qca_cld3_wlan.ko`, as the stock one is.
- datarmnet-ext: `RMNET_CORE_INC_DIR` must be set, or `-I` swallows the next flag.
- graphics-kernel needs `KERNEL_SRC` for `drivers/devfreq/governor.h`.

## Known functional gap: msm_drm

The stock msm_drm was built from the ODM's display tree, which calls onn. panel hooks
(`bias_set_power`, `boe_update_brightness`, `fts_data`, `fts_notifier_callback_init`,
`fts_lcd_read_esd_status`, `lcd_need_reset`, `singal_wake_flags`,
`tp_reset_gpio_symbol`). CLO's display driver passes the gate but does not call them
(`tools/importgap.py`, `docs/import-gap.json`): swapping it loses panel bias, backlight
and touch/ESD coordination. The exporters (boe_*, focaltech_fts) are rebuilt and keep
those exports, so the stock msm_drm keeps working against them.

## Side findings

- CLO carries `LA.VENDOR.16.2.3.r1-*-DIVAR.0` and `LA.VENDOR.16.2.13.r1-*-DIVAR.QISI17.0`
  manifests (newer khaje vendor drops on the open-source side); noted, not followed up.
- onn.'s msm-kernel is r1-15xxx-era vendor code with a 5.15.148 version string; the
  ODM evidently merged a newer ACK into an older Qualcomm drop.

## Swapping a module on the device (owner only)

Not done by this work. For one module at a time: keep the stock copy, replace the file
in the partition image it lives in (vendor_dlkm, or vendor_boot ramdisk for first-stage
modules: 155 modules are in both and the copies are identical), boot, check `dmesg` for
`disagrees about version`/`Unknown symbol` and the feature the module drives, then roll
back. The gate makes symbol and CRC failures unlikely but cannot prove runtime behaviour.
