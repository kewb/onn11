#!/usr/bin/env python3
"""Unpack an Android archive, full payload, sparse image or super into a new workspace."""

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import zipfile

from firmware import GKI_BOOT, PARTITIONS, describe, identify, sha256, write_json


def archive_entries(archive):
    targets = {}
    for item in archive.infolist():
        path = PurePosixPath(item.filename)
        allowed = PARTITIONS.fullmatch(path.name) or GKI_BOOT.fullmatch(path.name)
        if item.filename in {"payload.bin", "payload_properties.txt", "META-INF/com/android/metadata", "META-INF/com/android/metadata.pb"} or (allowed and not item.is_dir()):
            if path.is_absolute() or ".." in path.parts or "\\" in item.filename or item.filename in targets:
                raise ValueError(f"Unsafe or duplicate archive entry: {item.filename!r}")
            targets[item.filename] = item
    return targets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--source")
    parser.add_argument("--payload-tool", default="payload-dumper-go")
    parser.add_argument("--unpack-payload", action="store_true", help="apply a manifest-checked full payload")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    commands = []

    def tool(name, *arguments, log=None, cwd=None):
        executable = shutil.which(name)
        if not executable:
            raise ValueError(f"Required tool missing: {name}")
        command = [executable, *map(str, arguments)]
        version = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=15, check=False)
        commands.append({"command": command, "version": (version.stdout or version.stderr).strip() if version.returncode == 0 else None,
                         "executable_sha256": sha256(Path(executable).resolve())})
        result = subprocess.run(command, check=True, cwd=cwd, stdout=subprocess.PIPE if log else None)
        if log:
            log.write_bytes(result.stdout)

    try:
        source = args.input.resolve(strict=True)
        destination = args.output.absolute()
        if destination.exists() or destination.is_symlink():
            raise ValueError(f"Output already exists: {destination}")
        original = describe(source, args.source)
        kind = original["format"]
        if original.get("inspection_error"):
            raise ValueError(original["inspection_error"])
        if kind not in {"zip", "android-ota-payload", "android-sparse", "android-super", "ext-filesystem", "erofs"}:
            raise ValueError(f"Unsupported extraction format: {kind}")
        if kind == "android-ota-payload" and not args.unpack_payload:
            raise ValueError("Pass --unpack-payload to explicitly extract a checked full payload")
        if args.unpack_payload and original.get("payload", {}).get("kind") != "full-candidate":
            raise ValueError("Full payload could not be established. Incremental payloads require their exact base.")
        if args.dry_run:
            print(json.dumps({"input": original, "output": str(destination), "unpack_payload": args.unpack_payload}, indent=2))
            return 0
        limitations = []
        with tempfile.TemporaryDirectory(prefix=".firmware-", dir=destination.parent) as temp:
            stage = Path(temp) / "output"
            stage.mkdir()
            payload = source
            if kind == "zip":
                with zipfile.ZipFile(source) as archive:
                    entries = archive_entries(archive)
                    if not entries:
                        raise ValueError("No Android partitions or OTA payload found in ZIP")
                    if sum(item.file_size for item in entries.values()) > shutil.disk_usage(stage).free:
                        raise ValueError("Insufficient free space for selected ZIP entries")
                    for name, item in entries.items():
                        target = stage / name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with archive.open(item) as incoming, target.open("xb") as output:
                            shutil.copyfileobj(incoming, output, 1024 * 1024)
                payload = stage / "payload.bin"
            if args.unpack_payload:
                partitions = original["payload"]["partitions"]
                if not all(partition.get("size") and partition.get("sha256") for partition in partitions):
                    raise ValueError("Payload manifest lacks partition sizes or content hashes")
                if sum(partition["size"] for partition in partitions) > shutil.disk_usage(stage).free:
                    raise ValueError("Insufficient free space for payload partitions")
                logical = stage / "partitions"
                logical.mkdir()
                tool(args.payload_tool, "-o", logical, payload)
                expected = {partition["name"] + ".img" for partition in partitions}
                if {p.name for p in logical.glob("*.img") if p.is_file() and p.stat().st_size} != expected:
                    raise ValueError("Payload output differs from manifest partition list")
                for partition in partitions:
                    image = logical / (partition["name"] + ".img")
                    if image.stat().st_size != partition["size"] or sha256(image) != partition["sha256"]:
                        raise ValueError(f"Partition size or SHA-256 mismatch: {image.name}")
            if kind in {"android-sparse", "android-super"}:
                raw = source
                if kind == "android-sparse":
                    if original["sparse"]["expanded_size"] > shutil.disk_usage(stage).free:
                        raise ValueError("Insufficient free space for sparse image")
                    raw = stage / "raw.img"
                    tool("simg2img", source, raw)
                    if raw.stat().st_size != original["sparse"]["expanded_size"]:
                        raise ValueError("Expanded size differs from sparse header")
                if identify(raw) == "android-super":
                    logical = stage / "logical"
                    logical.mkdir()
                    tool("lpdump", raw, log=stage / "lpdump.txt")
                    tool("lpunpack", raw, logical)
            if kind in {"ext-filesystem", "erofs"}:
                tree = stage / "tree"
                tree.mkdir()
                if kind == "ext-filesystem":
                    tool("debugfs", "-R", "rdump / tree", source, log=stage / "debugfs.txt", cwd=stage)
                else:
                    tool("fsck.erofs", f"--extract={tree}", source)
                if not any(tree.iterdir()):
                    raise ValueError("Filesystem tool produced an empty tree")
                limitations.append("Filesystem export is for analysis. Ownership, xattrs, SELinux labels and capabilities require independent verification before repacking.")
            files = [{"path": str(path.relative_to(stage)), **describe(path)} for path in sorted(stage.rglob("*")) if path.is_file() and not path.is_symlink()]
            write_json(stage / "manifest.json", {"schema": 1, "input": original, "commands": commands, "limitations": limitations, "files": files})
            if destination.exists() or destination.is_symlink():
                raise ValueError(f"Output already exists: {destination}")
            os.rename(stage, destination)
        print(destination / "manifest.json")
        return 0
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
