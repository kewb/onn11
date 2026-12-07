#!/usr/bin/env python3
"""Inventory local Android images and archives without extracting them."""

import argparse
import json
from pathlib import Path
import sys

from firmware import describe, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--source", help="source URL or provenance label")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        files = {}
        for original in args.inputs:
            path = original.resolve(strict=True)
            if not path.is_file() and not path.is_dir():
                raise ValueError(f"Not a regular file or directory: {path}")
            candidates = sorted(path.rglob("*")) if path.is_dir() else [path]
            for candidate in candidates:
                if not candidate.is_symlink() and candidate.is_file() and candidate.name != ".gitkeep":
                    files[candidate] = {"path": str(candidate), **describe(candidate, args.source)}
        report = {"schema": 1, "count": len(files), "files": list(files.values())}
        if args.output:
            write_json(args.output, report)
        else:
            print(json.dumps(report, indent=2))
        return 1 if any(item.get("inspection_error") for item in files.values()) else 0
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
