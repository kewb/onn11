#!/bin/bash
# Build OPPO SM6225 sched_assist (oplus_bsp_sched_assist.ko) out of tree against our GKI kernel.
# usage: build.sh <oppo modules checkout> <kernel src (Kleaf root)> <dist dir> <work dir>
#   oppo modules: oppo-source/android_kernel_modules_and_devicetree_oppo_sm6225, branch oppo/sm6225_b_16.0
#   dist dir:     kernel_aarch64_dist output (modules_prepare_outdir.tar.gz, kernel_aarch64_Module.symvers)
# The .ko only loads on the exact kernel release it was built against (post-fs-data.sh checks kmod/release).
set -e
OPPO=$1 K=$2 DIST=$3 W=$4
here=$(cd "$(dirname "$0")" && pwd)
rm -rf "$W"; mkdir -p "$W/kout" "$W/oplus_cpu/sched"
tar xzf "$DIST/modules_prepare_outdir.tar.gz" -C "$W/kout"
cp "$DIST/kernel_aarch64_Module.symvers" "$W/kout/Module.symvers"
S=$W/oplus_cpu/sched/sched_assist       # sources include ../kernel/oplus_cpu/... paths
cp -r "$OPPO/vendor/oplus/kernel/cpu/sched/sched_assist" "$S"
mv "$S/Makefile" "$S/Makefile.oplus"
cp "$here/Kbuild.sched_assist" "$S/Kbuild"
# generic (non-QCOM) path: the im_mali definition does not match its const prototype
sed -i "s/^bool im_mali(char \*comm)/bool im_mali(const char *comm)/" "$S/sa_common.c"
export PATH=$K/prebuilts/clang/host/linux-x86/clang-r450784e/bin:$K/prebuilts/kernel-build-tools/linux-x86/bin:$PATH
make -C "$K/common" O="$W/kout" M="$S" ARCH=arm64 LLVM=1 LLVM_IAS=1 -j"$(nproc)" modules
cat "$W/kout/include/config/kernel.release" > "$W/release"
ls -l "$S/oplus_bsp_sched_assist.ko"
