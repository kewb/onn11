#!/usr/bin/env python3
"""V2 VINTF gate: every declared HAL has a shipped server, every shipped blob server's
instances are declared. Rule behind it: a HAL is dropped only together with its server.

Ground truth is the running 049 vendor: --servers is a list of
"<hidl|aidl> <instance> <pid> <executable>" lines collected on the device with lshal and
dumpsys --pid (reports/vintf-audit/raw/servers.txt, docs/vintf-audit.md).

V2 declarations = the generated configs/vintf/manifest.xml + the 049 manifest fragments that
proprietary-files.txt ships. "Shipped" = in proprietary-files.txt (blob), in source-built.txt,
or in a PRODUCT_PACKAGES of device.mk / lineage_*.mk.

Errors (exit 1):
  - a declared instance whose 049 server lives on /vendor or /odm and is not shipped;
  - a shipped *blob* server that registers an instance V2 does not declare
    (hwservicemanager refuses undeclared registrations).
Warnings only:
  - source-built servers registering undeclared instances: their Soong modules install their
    own VINTF fragments; verify against the built vendor/etc/vintf after the first build.
"""
import argparse, glob, importlib.util, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('vintf_audit', os.path.join(HERE, 'vintf-audit.py'))
va = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(va)


def product_packages(*mkfiles):
    pk = set()
    for f in mkfiles:
        if not os.path.isfile(f):
            continue
        text = re.sub(r'\\\n', ' ', open(f).read())          # join continuation lines
        for m in re.finditer(r'^\s*PRODUCT_PACKAGES\s*\+?:?=\s*(.*)$', text, re.M):
            pk |= {t for t in m.group(1).split() if not t.startswith('#')}
    return pk


def minors(v):
    a, b = v.split('.')
    return [f'{a}.{i}' for i in range(int(b) + 1)]


def instance_keys(e):
    if e['format'] == 'hidl':
        return {f"{e['name']}@{m}::{e['iface']}/{e['instance']}" for v in e['versions'] for m in minors(v)}
    return {f"{e['name']}.{e['iface']}/{e['instance']}"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tree', required=True, help='device/boe/onn11TabletPro')
    ap.add_argument('--stock', required=True, help='extracted 049 trees (with vendor/)')
    ap.add_argument('--servers', required=True)
    ap.add_argument('--report')
    a = ap.parse_args()
    T, ST = a.tree, a.stock

    listed = set()
    for l in open(f'{T}/proprietary-files.txt'):
        l = l.strip()
        if l and not l.startswith('#'):
            listed.add(l.lstrip('-').split(';')[0].split(':')[0])
    src = {l.strip() for l in open(f'{T}/source-built.txt') if l.strip() and not l.startswith('#')}
    pkgs = product_packages(f'{T}/device.mk', *glob.glob(f'{T}/lineage_*.mk'))

    def norm(exe):
        return exe.lstrip('/').replace('system/vendor/', 'vendor/')

    def kind(exe):
        p = norm(exe)
        if p in listed:
            return 'blob'
        if os.path.basename(p) in src or os.path.basename(p) in pkgs:
            return 'source'
        return None

    srv = {}
    for l in open(a.servers):
        t = l.split()
        if len(t) == 4:
            srv[t[1]] = t[3]

    ondemand = {}            # interfaces of disabled/on-demand services in shipped rc files
    for p in listed:
        if not p.endswith('.rc') or not os.path.exists(f'{ST}/{p}'):
            continue
        exe = None
        for line in open(f'{ST}/{p}', errors='replace'):
            m = re.match(r'\s*service\s+\S+\s+(\S+)', line)
            if m:
                exe = m.group(1)
                continue
            m = re.match(r'\s*interface\s+(aidl\s+)?(\S+)\s+(\S+)', line)
            if m and exe:
                ondemand[m.group(2) if m.group(1) else f'{m.group(2)}/{m.group(3)}'] = exe

    ents = list(va.manifest_entries(f'{T}/configs/vintf/manifest.xml'))
    for f in glob.glob(f'{ST}/vendor/etc/vintf/manifest/*.xml'):
        if f'vendor/etc/vintf/manifest/{os.path.basename(f)}' in listed:
            ents += list(va.manifest_entries(f))

    errors, warnings, out = [], [], []
    seen, declared = set(), set()
    counts = dict(served=0, on_demand=0, system_side=0, passthrough=0)
    for e in ents:
        keys = instance_keys(e)
        declared |= keys
        k = va.key(e)
        if k in seen:
            continue
        seen.add(k)
        if e['format'] == 'hidl' and e['transport'] == 'passthrough':
            counts['passthrough'] += 1
            continue
        exe = next((srv[c] for c in keys if c in srv), None)
        if exe:
            if kind(exe):
                counts['served'] += 1
            elif not exe.startswith(('/vendor', '/odm')):
                counts['system_side'] += 1
            else:
                errors.append(f'declared, server not shipped: {k} <- {exe}')
            continue
        exe = next((ondemand[c] for c in keys if c in ondemand), None)
        if exe and kind(exe):
            counts['on_demand'] += 1
        else:
            errors.append(f'declared, no server on 049 and none shipped: {k}')

    for inst, exe in sorted(srv.items()):
        if inst.startswith('android.hidl.base@') or inst in declared:
            continue
        if not exe.startswith(('/vendor', '/odm')):
            continue
        kd = kind(exe)
        if kd == 'blob':
            errors.append(f'shipped blob server registers undeclared instance: {inst} <- {exe}')
        elif kd == 'source':
            warnings.append(f'source-built server, instance declared by its own fragment?: {inst} <- {exe}')

    out.append(f"V2 declared instances: {len(seen)}  served by shipped executable: {counts['served']}  "
               f"on-demand: {counts['on_demand']}  system-side: {counts['system_side']}  "
               f"passthrough: {counts['passthrough']}")
    out += [f'ERROR: {x}' for x in errors] + [f'warn: {x}' for x in warnings]
    out.append(f'{len(errors)} errors, {len(warnings)} warnings')
    text = '\n'.join(out)
    print(text)
    if a.report:
        open(a.report, 'w').write(text + '\n')
    sys.exit(1 if errors else 0)


if __name__ == '__main__':
    main()
