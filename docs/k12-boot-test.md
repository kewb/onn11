# K1.2 kernel: zram multi-compression

K1.1 plus zram recompression from Linux 6.2, on kernel branch `onn11-k1.2`
(android13-5.15-2026-12 base, `5.15.223-android13-8-03943-g80199ae44ab8`).

## What changed

- 17 upstream zram commits (Sergey Senozhatsky, Brian Geffon, Alexey Romanov, Uros Bizjak),
  v5.16 to v6.2: aged idle marking, huge_idle, multi-zcomp, `recomp_algorithm` and
  `recompress` sysfs knobs, size-class check. Upstream `f24ee92cbe13` is not taken:
  `zs_malloc()` keeps its 5.15 contract (0 on failure), because it is an exported KMI symbol.
- 6 later mainline fixes to that code: IDLE flag handling (`d37da422edb0`, `f85219096648`),
  threshold bound (`cb0551adf92d`), unknown `type=` rejected (`2f529e73d720`), table bounds
  read under the lock (`391f057f44a5`, applied to `recompress_store()` too), default
  algorithm set before sysfs appears (`f364cdeb3893`).
- `CONFIG_ZRAM_MULTI_COMP=y`; `zs_lookup_class_index` added to `abi_gki_aarch64_qcom`.

Each cherry-pick keeps its author; `BACKPORT:` commits say what was adapted.

## Gates

- KMI gate (`scripts/kernel-kmi-gate.sh`, base K1.1): PASS, 8704 symbols with identical
  CRC/namespace, KMI generation android13-8, same system_dlkm module set.
- Gate 2 (`kernel_aarch64_abi_dist`): one function added, `zs_lookup_class_index` in
  zsmalloc.ko; nothing removed or changed; no errors.

## Packaging

`scripts/k1-package.sh <dist> boot_k11.img <out>`. The system_dlkm partition is 356352 bytes
and the K1.2 image came out at 368640: zram.ko grew by 3 blocks. The filesystem still fits;
`scripts/avb-fit-footer.py` rebuilds the AVB footer without FEC and with the vbmeta struct
and footer sharing the last block, which makes it exactly 356352 bytes. Filesystem bytes and
hash-tree root digest are unchanged (`avbtool verify_image` passes). FEC only corrects flash
read errors; dm-verity is off on this tablet (vbmeta flags), as K1.1 already relied on.

```sh
avbtool add_hashtree_footer --image fs.img --partition_name system_dlkm \
  --hash_algorithm sha256 --salt <salt from the Kleaf image> --do_not_generate_fec
python3 scripts/avb-fit-footer.py fs.img system_dlkm_k12.img 356352
```

| Image | sha256 |
|---|---|
| boot_k12.img | dc5e63ed9b19d688c641c759bb320dde0fed261c06d39206901579127b79cb02 |
| system_dlkm_k12.img | 6b57d4f0a495e31afe92f8773b3e951e3ecb0fbbbe9be11e1de306db14579fa6 |

Flashed 2026-12-09: system_dlkm through `dlkm-write.sh` (expecting the K1.1 hash
44556fe7…), then `fastboot flash boot_b`.

## On the device

- Boots; all 284 vendor modules load, no symbol or signature errors; display, Wi-Fi up.
- zram0 lz4, secondary `zstd` (`recomp_algorithm` shows `#1: ... [zstd]`), 2 GiB swap on.
- `service.sh` marks all pages idle after boot, then every 30 minutes recompresses the pages
  nobody touched since the previous pass (from a `nice 19` task) and marks again.

One manual pass at ~4 minutes uptime (all idle, 60 s settle):

| mm_stat | before | after |
|---|---|---|
| orig_data_size | 921.1 MB | 676.8 MB |
| compr_data_size | 258.7 MB | 118.1 MB |
| mem_used_total | 285.3 MB | 141.4 MB |
| huge_pages | 5289 | 2119 |

Stored data shrank partly because apps swapped back in during the settle. Per stored MB,
RAM use fell from 0.310 to 0.209 MB, about a third less; 3170 pages that lz4 could not
compress were recompressed with zstd. The pass took 6 s at nice 19.

## Rollback to K1.1

1. As root: `sh /data/local/k11/dlkm-write.sh /data/local/k11/system_dlkm_k11.img 6b57d4f0a495e31afe92f8773b3e951e3ecb0fbbbe9be11e1de306db14579fa6`,
   then `reboot bootloader`.
2. `fastboot flash boot_b boot_k11.img`, `fastboot reboot`.
3. Optional: restore `/data/local/k11/service.sh.k11` to the Magisk module (the new one
   skips recompression on kernels without it, so this is not required).
