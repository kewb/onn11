"""File signatures, streaming hashes and bounded Android image parsing."""

import hashlib
import json
from pathlib import Path
import re
import struct
import zipfile


PARTITIONS = re.compile(r"(boot|init_boot|vendor_boot|recovery|dtbo|vbmeta(?:_system|_vendor)?|super|system(?:_ext|_dlkm)?|product|vendor(?:_dlkm)?|odm(?:_dlkm)?)(?:_[ab])?(?:[._-]\d+)?(?:\.img|\.bin)?", re.I)
GKI_BOOT = re.compile(r"boot-\d+\.\d+(?:-(?:gz|lz4))?\.img")


def sha256(path):
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def format_of(data):
    headers = {
        b"ANDROID!": "android-boot", b"VNDRBOOT": "android-vendor-boot",
        b"\xd7\xb7\xab\x1e": "android-dtbo", b"\xd0\x0d\xfe\xed": "dtb",
        b"CrAU": "android-ota-payload", b"\x3a\xff\x26\xed": "android-sparse", b"AVB0": "avb-vbmeta",
        b"PK\x03\x04": "zip", b"PK\x05\x06": "zip", b"7z\xbc\xaf\x27\x1c": "7z",
        b"\x1f\x8b": "gzip", b"\x04\x22\x4d\x18": "lz4", b"\x02\x21\x4c\x18": "lz4-legacy",
        b"\x28\xb5\x2f\xfd": "zstd", b"\xfd7zXZ\x00": "xz", b"\x7fELF": "elf",
        b"070701": "cpio-newc", b"070702": "cpio-crc",
    }
    for header, kind in headers.items():
        if data.startswith(header):
            return kind
    if data[4096:4100] == b"gDla" or data[8192:8196] == b"gDla":
        return "android-super"
    if data[1024:1028] == b"\xe2\xe1\xf5\xe0":
        return "erofs"
    if data[1024:1028] == b"\x10\x20\xf5\xf2":
        return "f2fs"
    if data[1080:1082] == b"\x53\xef":
        return "ext-filesystem"
    if data[56:60] == b"ARM\x64":
        return "arm64-image"
    if data[257:262] == b"ustar":
        return "tar"
    return "unknown"


def identify(path):
    with path.open("rb") as stream:
        return format_of(stream.read(12288))


def zip_metadata(archive):
    try:
        info = archive.getinfo("META-INF/com/android/metadata")
    except KeyError:
        return {}
    if info.file_size > 1024 * 1024:
        raise ValueError("OTA metadata exceeds 1 MiB")
    return dict(line.split("=", 1) for line in archive.read(info).decode("utf-8").splitlines() if "=" in line)


def payload_fields(data):
    """Iterate wire fields from update_metadata.proto without a protobuf runtime."""
    pos = 0

    def varint():
        nonlocal pos
        value = 0
        for shift in range(0, 70, 7):
            if pos >= len(data):
                raise ValueError("truncated OTA manifest")
            byte = data[pos]
            pos += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value
        raise ValueError("invalid OTA manifest varint")

    while pos < len(data):
        key = varint()
        field, wire = divmod(key, 8)
        if wire == 0:
            yield field, varint()
            continue
        if wire not in (1, 2, 5):
            raise ValueError("unsupported OTA manifest field encoding")
        length = varint() if wire == 2 else (8 if wire == 1 else 4)
        end = pos + length
        if end > len(data):
            raise ValueError("truncated OTA manifest field")
        yield field, data[pos:end]
        pos = end


def payload_manifest(stream, size):
    header = stream.read(24)
    if len(header) != 24 or header[:4] != b"CrAU":
        raise ValueError("truncated OTA payload header")
    version, length, signatures = struct.unpack_from(">QQI", header, 4)
    if version != 2 or not 0 < length <= 64 * 1024 * 1024 or 24 + length + signatures > size:
        raise ValueError("unsupported or truncated OTA payload")
    partitions = []
    incremental = False
    minor_version = 0
    partial_update = False
    manifest = stream.read(length)
    if len(manifest) != length:
        raise ValueError("truncated OTA manifest")
    for field, value in payload_fields(manifest):
        if field == 12 and isinstance(value, int):
            minor_version = value
        if field == 16 and isinstance(value, int):
            partial_update = bool(value)
        if field == 13 and isinstance(value, bytes):
            partition = {"name": None, "old_partition_info": False}
            for key, part in payload_fields(value):
                if key == 1 and isinstance(part, bytes):
                    partition["name"] = part.decode("utf-8")
                elif key == 6:
                    partition["old_partition_info"] = True
                elif key == 7 and isinstance(part, bytes):
                    for info_field, info_value in payload_fields(part):
                        if info_field == 1 and isinstance(info_value, int):
                            partition["size"] = info_value
                        elif info_field == 2 and isinstance(info_value, bytes) and len(info_value) == 32:
                            partition["sha256"] = info_value.hex()
            name = partition["name"]
            if not name or not re.fullmatch(r"[a-zA-Z0-9_]+", name):
                raise ValueError("invalid OTA partition name")
            incremental |= partition["old_partition_info"]
            partitions.append(partition)
    if len({part["name"] for part in partitions}) != len(partitions):
        raise ValueError("duplicate OTA partition name")
    kind = "unknown"
    if partitions:
        if incremental:
            kind = "incremental"
        elif partial_update:
            kind = "partial-candidate"
        elif minor_version:
            kind = "incremental"
        else:
            kind = "full-candidate"
    return {"version": version, "minor_version": minor_version, "partial_update": partial_update,
            "partitions": partitions, "kind": kind}


def describe(path, source=None):
    kind = identify(path)
    match = PARTITIONS.fullmatch(path.name)
    role = match[1].lower() if match else "boot" if GKI_BOOT.fullmatch(path.name) else None
    record = {"filename": path.name, "size": path.stat().st_size, "sha256": sha256(path),
              "format": kind, "partition_role_candidate": role, "source": source}
    try:
        if kind == "zip":
            with zipfile.ZipFile(path) as archive:
                record["ota_metadata"] = zip_metadata(archive)
                record["members"] = [{"name": item.filename, "size": item.file_size} for item in archive.infolist() if not item.is_dir()]
                if "payload.bin" in archive.namelist():
                    with archive.open("payload.bin") as payload:
                        record["payload"] = payload_manifest(payload, archive.getinfo("payload.bin").file_size)
                    if record["ota_metadata"].get("pre-build") or record["ota_metadata"].get("pre-build-incremental"):
                        record["payload"]["kind"] = "incremental"
        if kind == "android-ota-payload":
            with path.open("rb") as stream:
                record["payload"] = payload_manifest(stream, record["size"])
        if kind == "android-sparse":
            with path.open("rb") as stream:
                header = stream.read(28)
            if len(header) != 28:
                raise ValueError("truncated sparse header")
            _, major, _, file_header, chunk_header, block, count, chunks, _ = struct.unpack("<I4H4I", header)
            if major != 1 or file_header < 28 or chunk_header < 12 or block == 0 or file_header + chunk_header * chunks > record["size"]:
                raise ValueError("invalid or truncated sparse image")
            record["sparse"] = {"expanded_size": block * count, "chunks": chunks}
    except (ValueError, zipfile.BadZipFile, NotImplementedError) as error:
        record["inspection_error"] = str(error)
    return record


def write_json(path, data):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")
