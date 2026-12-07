#!/usr/bin/env python3
"""Inventory module metadata and required CRCs from local Android kernel modules."""

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from firmware import describe, write_json


MODULE = re.compile(r".+\.ko(?:\.(?:gz|xz|zst))?$")
METADATA_FIELDS = {"name", "version", "vermagic", "depends", "softdep", "license", "srcversion", "signer", "sig_key", "sig_hashalgo", "intree"}


def inspect(tool, options, path):
    if not tool:
        return {"status": "tool-missing", "output": ""}
    try:
        result = subprocess.run([tool, *options, str(path)], capture_output=True, text=True, errors="replace", timeout=25, check=False)
        return {"status": "ok" if result.returncode == 0 else "error", "output": result.stdout, "error": result.stderr.strip()}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"status": "error", "output": "", "error": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        root = args.root.resolve(strict=True)
        if not root.is_dir() and not (root.is_file() and MODULE.fullmatch(root.name)):
            raise ValueError("Provide a directory or .ko module")
        tools = {name: shutil.which(name) for name in ("modinfo", "modprobe", "readelf")}
        modules, lists = [], []
        for path in sorted(root.rglob("*")) if root.is_dir() else [root]:
            if not path.is_file() or path.is_symlink():
                continue
            relative = str(path.relative_to(root)) if path != root else path.name
            if path.name.startswith("modules.") and path.suffix != ".bin":
                lists.append({"path": relative, "entries": path.read_text(errors="replace").splitlines()})
            if not MODULE.fullmatch(path.name):
                continue
            module = {"path": relative, **describe(path)}
            result = inspect(tools["modinfo"], [], path)
            metadata = {}
            for line in result.pop("output").splitlines():
                key, _, value = line.partition(":")
                if key in METADATA_FIELDS:
                    metadata.setdefault(key, []).append(value.strip())
            module["modinfo"] = {**result, "fields": metadata}
            result = inspect(tools["modprobe"], ["--show-modversions"], path)
            crcs = {}
            for line in result.pop("output").splitlines():
                fields = line.split()
                if len(fields) == 2 and re.fullmatch(r"0x[\da-fA-F]+", fields[0]):
                    crcs[fields[1]] = fields[0]
            module["required_symbol_crcs"] = {**result, "symbols": crcs}
            if module["format"] == "elf":
                module["elf_header_and_sections"] = inspect(tools["readelf"], ["-hSW"], path)
            modules.append(module)
        report = {"schema": 1, "tools": tools, "modules": modules, "module_lists": lists}
        if args.output:
            write_json(args.output, report)
        else:
            print(json.dumps(report, indent=2))
        return 0 if modules else 2
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
