# K1 Gate 1: our build of GKI 16965219 against Google's

**Result: PASS** on `~/android/kernel/k1-16965219/out/dist-r3`, built 2026-12-06 from the
pinned `manifest_16965219.xml` with `tools/bazel run --config=release
//common:kernel_aarch64_dist` (`BUILD_NUMBER=16965219`, fully sandboxed, after `tools/bazel
clean`). Script: `scripts/k1-gate1.sh`.

| Check | Result |
|---|---|
| `vmlinux.symvers`: symbols, CRCs, namespaces | 8652 of 8652 identical |
| `abi_symbollist` symbol set | 8631 identical |
| embedded `.config` | 5560 lines identical (ignoring the build-path-only `CONFIG_UNUSED_KSYMS_WHITELIST`) |
| release string | `5.15.211-android13-8-00076-gdafddb0e137a-ab16965219`, identical |
| `.text` and CFI jump table layout | identical addresses |
| `system_dlkm` module set | zram.ko, zsmalloc.ko |
| IKHEADERS (`/sys/kernel/kheaders.tar.xz`) | 5938 entries identical, including the 2 in-tree relative symlinks. The only difference is the `CONFIG_UNUSED_KSYMS_WHITELIST` path line in `autoconf.h` |

The first build, kept as a negative control in `out/dist`, fails the release string and
IKHEADERS checks (5884 absolute symlinks), as expected.

## Why the Image is not byte-identical (by design)

The Images differ in size: Google's is 47647232 bytes and ours is 47778304.

- **Module signing key.** Each build generates its own key. The serial of this build's
  key is `16:D5:2F:68:…`. Google's modules carry `11:46:BE:74:…`. This is why `boot` and
  `system_dlkm` must always be flashed as a pair (see `docs/k1-boot-test.md`).
- **`__FILE__` strings** in WARN/BUG messages carry the builder's absolute source path.
  - Google's say `/mnt/disks/build-disk/src/android/common-android13-5.15-2026-09/common/…`.
  - Ours say `~/android/kernel/k1-16965219/src/out/bazel/…/sandbox/…/common/…` (1189
    strings).
  - The longer path accounts for the 128 KiB size difference. No code or data layout
    changes: the `.text` layout is identical.
- **The `CONFIG_UNUSED_KSYMS_WHITELIST` path** in the embedded headers.

## What it took

1. **Release-string count.** setlocalversion counts commits from the nearest annotated
   tag.
   - Google built before the `android13-5.15-2026-09_r6` release tag existed, so the count
     ran from `android13-5.15.211_r00`, 76 commits back.
   - In our checkout, `_r6` points at HEAD, so `git describe` matched it exactly and no count
     appeared.
   - The fix is to delete the local `_r6` tag (`git tag -d`; it can be fetched again).
   - **If a later fetch brings the tag back, the release string silently changes**, and
     Gate 1 catches it.
2. **Full history.** The repo checkout was shallow (61 commits). It was deepened with
   `git fetch --depth=150` so that `describe` can reach `_r00`. `--deepen` and
   `--shallow-exclude` returned HTTP 500 from googlesource.
3. **IKHEADERS.** Kleaf's linux-sandbox presents each source file as an absolute symlink.
   `gen_kheaders.sh` copies with `cpio -p`, which keeps symlinks as symlinks, so the
   archive held 5884 links into the build machine and almost no header content.
   - Patch: `kernel/k1-patches/0001-gen_kheaders-dereference-sandbox-symlinks.patch`. It
     replaces absolute links with the files they name and keeps in-tree relative links. No
     compiled code changes, and it has no KMI effect.
   - The patched file is hidden from setlocalversion's dirty check with
     `git update-index --assume-unchanged common/kernel/gen_kheaders.sh`, so the release
     string carries no `-dirty`. Committing the patch would change HEAD, and with it the
     release string.
4. **Approaches that failed** (recorded so they are not retried):
   - `--config=local`: Kleaf refuses it together with stamping.
   - `--strategy=KernelBuild=local`: the sandboxed `depmod` step could not see the module
     directory.
   - `--spawn_strategy=local`: actions collide in the shared output tree.

## Gate 2: KMI ABI check

**Result: PASS** (2026-12-06).

**Command:** `tools/bazel run --config=release //common:kernel_aarch64_abi_dist --
--dist_dir=out/abi-r5` (log: `~/android/kernel/k1-16965219/gate2.log`, exit 0).

**What it compared:**
- The generated KMI definition, `abi-generated.xml`.
- Google's baseline, `common/android/abi_gki_aarch64.xml`, unmodified at HEAD
  `dafddb0e137a`.
- `abi.prop` shows `KMI_ENFORCED=1`, and the strict-mode check
  (`kmi_symbol_list_strict_mode_checked`) ran.

**Result:** all 7 reports in `out/abi-r5/abi_diff`, `abi.report.errors` included, are 0
bytes. No KMI change.

**How it covers the packaged kernel:**
- The ABI target builds its own kernel (`kernel_aarch64_with_vmlinux`), and that build
  generates its own module key. Its Image and modules therefore differ in bytes from
  `dist-r3`, which is what is packaged.
- The two builds have identical `vmlinux.symvers` and `abi_symbollist` (sha256).
- Gate 1 also passes on `out/abi-r5`: same release string, `.text`/CFI layout, `.config`
  and IKHEADERS as Google's, exactly as for `dist-r3`.
- So the ABI result carries over to the packaged build.

## Packaging

`scripts/k1-package.sh out/dist-r3 I:/WSL/gki-flash/boot_magisk_spl.img I:/WSL/k1-test`
wrote:
- `boot_k1.img` (sha256 `f064560c…`)
- `system_dlkm_k1.img` (sha256 `b286d503…`)

The script verified that:
- the reference repack reproduces the running image byte for byte;
- the kernel is the only change;
- AVB boot SPL is 2026-09-05;
- both modules are signed by this kernel's key.
