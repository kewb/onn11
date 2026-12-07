#!/usr/bin/env bash
# Build AOSP lpmake/lpunpack from pinned source, without sudo.
# Links against Ubuntu's AOSP runtime libraries (android-libbase, liblog, libsparse,
# libcutils 34.0.4), so the source tag must match that package version.
set -euo pipefail
TAG=platform-tools-34.0.4
ROOT=$(cd "$(dirname "$0")/.." && pwd)
S=$ROOT/tools/lptools-src
OUT=$ROOT/tools/lptools/bin
L=/usr/lib/x86_64-linux-gnu/android
for lib in libbase liblog libsparse libcutils; do
    [ -e "$L/$lib.so.0" ] || { echo "missing $L/$lib.so.0 (apt: android-${lib#lib})" >&2; exit 1; }
done
rm -rf "$S"; mkdir -p "$S" "$OUT"; cd "$S"
fetch() {  # repo name path
    mkdir -p "$2"
    curl -fsSL "https://android.googlesource.com/$1/+archive/refs/tags/$TAG/$3.tar.gz" | tar -xzmf - -C "$2"
}
fetch platform/system/core liblp fs_mgr/liblp
fetch platform/system/core libsparse libsparse
fetch platform/system/core cutils-include libcutils/include
fetch platform/system/libbase libbase-include include
fetch platform/system/logging liblog-include liblog/include
fetch platform/system/extras partition_tools partition_tools
fetch platform/external/fmtlib fmt-include include
mkdir -p shim/ext4_utils
cat > shim/ext4_utils/ext4_utils.h <<'H'
// Minimal shim: liblp/utility.cpp only needs get_block_device_size().
#pragma once
#include <stdint.h>
#include <sys/ioctl.h>
#include <linux/fs.h>
static inline uint64_t get_block_device_size(int fd) {
    uint64_t size = 0;
    return ioctl(fd, BLKGETSIZE64, &size) == 0 ? size : 0;
}
H
FLAGS="-std=c++17 -O2 -w -include cstring -DFMT_HEADER_ONLY"
INC="-Iliblp/include -Ilibsparse/include -Ilibbase-include -Iliblog-include -Icutils-include -Ishim -Ifmt-include"
mkdir -p obj
for f in builder images partition_opener property_fetcher reader utility writer super_layout_builder; do
    g++ $FLAGS -fPIC $INC -c liblp/$f.cpp -o obj/$f.o
done
ar rcs obj/liblp.a obj/*.o
LINK="obj/liblp.a -L$L -l:libbase.so.0 -l:liblog.so.0 -l:libsparse.so.0 -l:libcutils.so.0 -lcrypto -lz -Wl,-rpath,$L"
g++ $FLAGS $INC partition_tools/lpmake.cc $LINK -o "$OUT/lpmake"
g++ $FLAGS $INC partition_tools/lpunpack.cc $LINK -o "$OUT/lpunpack"
sha256sum "$OUT"/lpmake "$OUT"/lpunpack
