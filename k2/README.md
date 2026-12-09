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

Fidelity (shared defined function names / stock ones) is reported, not gated.
Self-test: all 283 stock modules pass against K1. The creek (Redmi 15) prebuilt
modules pass for 230 of 267, so the gate does discriminate.

## Sources (pinned)

| Part | Source | Pin | Why this one |
|---|---|---|---|
| msm-kernel (in-tree vendor modules) | CLO `clo/la/kernel/msm-5.15` | `KERNEL.PLATFORM.2.0.r1-15900-kernel.0` (5.15.123, ACK `android13-5.15-2023-11_r1`) | Stock modules show 5 source facts (q6v5 `qcs605-modem-pas` alias, no `gpi_update_multi_desc_flag`, pmic-voter linked into qg/smb, no SCUBA arch, clk PLL config CRCs) that hold only for r1-15000…16500. r1-18200 (the 5.15.148 tags) gave 200/214; r1-15900 gives 213/214. |
| Techpacks (audio, display, gfx, video, camera, mmrm, securemsm, dataipa, datarmnet(-ext), wlan platform/qcacld/cmn/fw-api, bt, touch) and NXP NFC | CLO `clo/la/platform/vendor/...` | revisions from `LA.VENDOR.13.2.1.r1-09200-DIVAR.QSSI14.0` | Stock vendor strings say `LA.VENDOR.13.2.1.r1`; stock `qca_cld3_wlan` reports `2.0.9.21L`, which is qcacld `20bb9c64`, only in the 09200 manifest. |
| Richtek TCPC / PD (`tcpc_class`, `tcpc_rt1711h`, `rt_pd_manager`) | MiCode `creek-v-oss` `drivers/usb/typec/tcpc` | branch head at fetch | Not in CLO; creek is the same SoC/KMI. |
| onn./BOE drivers (`boe_backlight`, `boe_bias_driver`, `cw2218_fuel_gauge`, `sgm41513_charger`, `sgm41543d_charger`, `usb_otp`, `awinic_sar`, onn changes to `fsa4480-i2c`, `focaltech_fts`, `aw882xx_dlkm`) | none published | — | Reconstructed or ported; see MODULES.md notes. Such a module is "interface-equivalent, needs device test", never "rebuilt-identical". |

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
tools/build-msm.sh <kp>/msm-kernel <kp>/out 30      # kernel + in-tree modules
tools/build-techpacks.sh <kp>                       # all techpacks, dependency order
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

## Side findings

- CLO carries `LA.VENDOR.16.2.3.r1-*-DIVAR.0` and `LA.VENDOR.16.2.13.r1-*-DIVAR.QISI17.0`
  manifests. That contradicts the proposal's "no newer khaje vendor exists" for the
  open-source side; not followed up here.
- onn.'s msm-kernel is r1-15xxx-era vendor code with a 5.15.148 version string; the
  ODM evidently merged a newer ACK into an older Qualcomm drop.

## Swapping a module on the device (owner only)

Not done by this work. For one module at a time: keep the stock copy, replace the file
in the partition image it lives in (vendor_dlkm, or vendor_boot ramdisk for first-stage
modules: 155 modules are in both and the copies are identical), boot, check `dmesg` for
`disagrees about version`/`Unknown symbol` and the feature the module drives, then roll
back. The gate makes symbol and CRC failures unlikely but cannot prove runtime behaviour.
