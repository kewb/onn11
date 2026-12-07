#!/usr/bin/env python3
"""Index APK identities and explicit OPPO partition references in offline donor trees."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import struct
import sys
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

from firmware import write_json


MOUNT_PATH = re.compile(r'/my_(?:product|stock|region|manifest|engineering|carrier|heytap|bigball)(?=/|\b)')
ANDROID = '{http://schemas.android.com/apk/res/android}'


def length_at(data, offset, unit):
    if unit == 1:
        value = data[offset]
        mask = 128
    else:
        value = struct.unpack_from('<H', data, offset)[0]
        mask = 32768
    offset += unit
    if not value & mask:
        return value, offset
    trailing = int.from_bytes(data[offset:offset + unit], 'little')
    return ((value & (mask - 1)) << (7 if unit == 1 else 16)) | trailing, offset + unit


def string_pool(chunk, header):
    count, _, flags, strings_start, _ = struct.unpack_from('<5I', chunk, 8)
    if header + 4 * count > len(chunk) or strings_start > len(chunk):
        raise ValueError('Invalid APK string pool bounds')
    utf8 = bool(flags & 0x100)
    result = []
    for index in range(count):
        offset = strings_start + struct.unpack_from('<I', chunk, header + 4 * index)[0]
        count_units, start = length_at(chunk, offset, 1 if utf8 else 2)
        if utf8:
            count_bytes, start = length_at(chunk, start, 1)
            result.append(chunk[start:start + count_bytes].decode('utf-8', errors='replace'))
        else:
            result.append(chunk[start:start + 2 * count_units].decode('utf-16-le', errors='replace'))
    return result


def manifest_elements(data):
    if data.lstrip().startswith(b'<'):
        for element in ET.fromstring(data).iter():
            yield element.tag, {name.removeprefix(ANDROID): value for name, value in element.attrib.items()}
        return
    xml_type, offset, total = struct.unpack_from('<HHI', data)
    if xml_type != 3 or not 8 <= offset <= total <= len(data):
        raise ValueError('Invalid Android binary XML header')
    strings = []
    while offset < total:
        kind, header_size, size = struct.unpack_from('<HHI', data, offset)
        if not 8 <= header_size <= size <= total - offset:
            raise ValueError('Invalid Android binary XML chunk')
        if kind in (1, 0x0102):
            chunk = data[offset:offset + size]
            if kind == 1:
                strings = string_pool(chunk, header_size)
            if kind == 0x0102:
                _, tag, start, width, count = struct.unpack_from('<IIHHH', chunk, header_size)
                table = header_size + start
                if width < 20 or table + width * count > size:
                    raise ValueError('Invalid Android binary XML attributes')
                attributes = {}
                for index in range(count):
                    _, name, raw, _, _, value_type, value_data = struct.unpack_from('<IIIHBBI', chunk, table + index * width)
                    if raw != 0xFFFFFFFF:
                        value = strings[raw]
                    elif value_type == 3:
                        value = strings[value_data]
                    elif value_type == 0x12:
                        value = 'true' if value_data else 'false'
                    else:
                        continue
                    attributes[strings[name]] = value
                yield strings[tag], attributes
        offset += size


def describe_apk(path, relative):
    record = {'path': str(relative), 'bytes': path.stat().st_size, 'package': None, 'required_libraries': [], 'overlays': []}
    try:
        with ZipFile(path) as apk:
            manifest = apk.getinfo('AndroidManifest.xml')
            if manifest.file_size > 16 * 1024 * 1024:
                raise ValueError('APK manifest exceeds inspection limit')
            for name, attributes in manifest_elements(apk.read(manifest)):
                if name == 'manifest':
                    record['package'] = attributes.get('package')
                elif name in ('uses-library', 'uses-native-library') and attributes.get('required', 'true') != 'false':
                    record['required_libraries'].append({'type': name, 'name': attributes.get('name')})
                elif name == 'overlay' and attributes.get('targetPackage'):
                    record['overlays'].append(attributes['targetPackage'])
        if not record['package']:
            raise ValueError('APK lacks a readable package identity')
    except (OSError, ValueError, KeyError, IndexError, struct.error, BadZipFile, ET.ParseError) as error:
        record['inspection_error'] = str(error)
    return record


def inspect_tree(root):
    sections = defaultdict(int)
    packages, references = [], []
    for path in sorted(root.rglob('*')):
        relative = path.relative_to(root)
        if path.is_symlink():
            target = str(path.readlink())
            if MOUNT_PATH.search(target):
                references.append({'path': str(relative), 'symlink_target': target})
            continue
        if not path.is_file():
            continue
        _, *nested = relative.parts
        section = '/'.join(relative.parts[:2]) if nested else relative.parts[0]
        size = path.stat().st_size
        sections[section] += size
        if path.suffix == '.apk':
            packages.append(describe_apk(path, relative))
        if size <= 1024 * 1024 and 'etc' in relative.parts and path.suffix in {'.rc', '.xml', '.conf', '.prop', '.json', '.txt', '.map'}:
            for number, line in enumerate(path.read_text(errors='replace').splitlines(), 1):
                if MOUNT_PATH.search(line):
                    references.append({'path': str(relative), 'line': number, 'reference': line.strip()[:240]})
    return {'unpacked_bytes_by_top_level': dict(sections), 'apks': packages, 'mount_references': references}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        root = args.root.resolve(strict=True)
        if not root.is_dir():
            raise ValueError('Expected a directory containing extracted donor trees')
        report = inspect_tree(root)
        if args.output:
            write_json(args.output, report)
        else:
            print(json.dumps(report, indent=2))
        return 0
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
