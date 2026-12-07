#!/usr/bin/env python3
"""Phase B VINTF/compat audit: compare HAL declarations, matrices and runtime services.

Inputs (all read-only copies):
  --live DIR   output of the on-device collection (vintf dm/fm/dcm/fcm, lshal-all.txt,
               service-list.txt, files/<partition vintf dirs>), see reports/vintf-audit/
  --stock-vendor DIR / --stock-odm DIR   onn. 049 vendor/etc/vintf and odm/etc/vintf
  --fcm8 FILE  optional: compatibility_matrix.8.xml, for "deprecated at level 8" info

Writes a JSON with every list, and prints a short summary.
The compatibility verdict itself comes from libvintf on the device (`vintf`), not from
this script; the matrix check here is a cross-check and covers the stock manifest, which
the device can no longer evaluate (Magisk bind-mounts a modified manifest over it).
"""
import argparse, glob, json, os, re, sys
import xml.etree.ElementTree as ET


def txt(e, tag, default=None):
    c = e.find(tag)
    return c.text.strip() if c is not None and c.text else default


# ---------- manifests ----------
def manifest_entries(path):
    """Yield dict(format, name, versions, iface, instance, transport) for each instance."""
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as ex:
        print(f"WARN: cannot parse {path}: {ex}", file=sys.stderr)
        return
    for hal in root.iter('hal'):
        fmt = hal.get('format', 'hidl')
        name = txt(hal, 'name')
        transport = txt(hal, 'transport', 'hwbinder' if fmt == 'hidl' else None)
        versions = [v.text.strip() for v in hal.findall('version') if v.text]
        if fmt == 'aidl' and not versions:
            versions = ['1']
        insts = []
        for itf in hal.findall('interface'):
            iname = txt(itf, 'name')
            for ins in itf.findall('instance'):
                insts.append((iname, ins.text.strip(), None))
        for fq in hal.findall('fqname'):
            s = fq.text.strip()
            m = re.match(r'^(?:@([\d.]+)::)?(\w+)/(.+)$', s)
            if m:
                insts.append((m.group(2), m.group(3), m.group(1)))
        for iname, inst, fqver in insts:
            vs = [fqver] if fqver else versions
            yield dict(format=fmt, name=name, iface=iname, instance=inst,
                       versions=vs, transport=transport, file=os.path.basename(path))


def key(e, with_version=True):
    if e['format'] == 'hidl':
        v = ','.join(e['versions']) if with_version else ''
        return f"{e['name']}@{v}::{e['iface']}/{e['instance']}" if with_version else \
               f"{e['name']}::{e['iface']}/{e['instance']}"
    v = f" (v{','.join(e['versions'])})" if with_version else ''
    return f"{e['name']}.{e['iface']}/{e['instance']}{v}"


def load_manifest_dir(*dirs):
    out = []
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        files = [os.path.join(d, 'manifest.xml')] + sorted(glob.glob(os.path.join(d, 'manifest', '*.xml')))
        for f in files:
            if os.path.isfile(f):
                out.extend(manifest_entries(f))
    return out


# ---------- matrices ----------
def matrix_hals(path):
    root = ET.parse(path).getroot()
    # Matrix schema 9.0 (Android 17) removed the `optional` attribute: every HAL is optional.
    schema9 = float(root.get('version', '1.0')) >= 9.0
    for hal in root.iter('hal'):
        if hal.get('exclusive-to') == 'virtual-machine':
            continue
        fmt = hal.get('format', 'hidl')
        optional = True if schema9 and hal.get('optional') is None else hal.get('optional', 'false') == 'true'
        name = txt(hal, 'name')
        vers = [v.text.strip() for v in hal.findall('version') if v.text]
        ifaces = []
        for itf in hal.findall('interface'):
            iname = txt(itf, 'name')
            for ins in itf.findall('instance'):
                ifaces.append((iname, ins.text.strip(), False))
            for rx in itf.findall('regex-instance'):
                ifaces.append((iname, rx.text.strip(), True))
        yield dict(format=fmt, name=name, optional=optional, versions=vers, ifaces=ifaces)


def hidl_ok(mver, rng):
    # rng "1.0" or "1.0-2"; manifest "1.2"
    try:
        maj, mi = map(int, mver.split('.'))
        rmaj, rest = rng.split('.', 1)
        lo, hi = (rest.split('-') + [rest])[:2]
        return maj == int(rmaj) and int(lo) <= mi <= int(hi)
    except ValueError:
        return False


def aidl_ok(mver, rng):
    try:
        v = int(mver)
        lo, hi = (rng.split('-') + [rng])[:2]
        return int(lo) <= v <= int(hi)
    except ValueError:
        return False


def provided(mh, entries):
    """Does the manifest provide matrix HAL mh? Returns list of matching keys."""
    hits = []
    for iname, inst, is_rx in mh['ifaces'] or [(None, None, False)]:
        for e in entries:
            if e['format'] != mh['format'] or e['name'] != mh['name']:
                continue
            if iname and e['iface'] != iname:
                continue
            if inst is not None:
                if is_rx and not re.fullmatch(inst, e['instance']):
                    continue
                if not is_rx and e['instance'] != inst:
                    continue
            if mh['versions']:
                ok = any((hidl_ok if mh['format'] == 'hidl' else aidl_ok)(mv, r)
                         for mv in e['versions'] for r in mh['versions'])
                if not ok:
                    continue
            hits.append(key(e))
    return hits


def check_matrix(matrix_path, entries):
    req_missing, opt_missing, ok = [], [], []
    names_in_matrix = set()
    for mh in matrix_hals(matrix_path):
        if mh['format'] == 'native':
            continue
        names_in_matrix.add((mh['format'], mh['name']))
        label = f"{mh['format']}:{mh['name']} {','.join(mh['versions'])} " + \
                ' '.join(f"{i}/{n}" for i, n, _ in mh['ifaces'])
        if provided(mh, entries):
            ok.append(label.strip())
        elif mh['optional']:
            opt_missing.append(label.strip())
        else:
            req_missing.append(label.strip())
    return req_missing, opt_missing, ok, names_in_matrix


# ---------- runtime ----------
def lshal_registered(path):
    """Binderized services only: lshal prints that table first, then passthrough tables."""
    reg = set()
    with open(path, errors='replace') as f:
        section = 0
        for line in f:
            if line.startswith('| All '):
                section += 1
                continue
            if section != 1:
                continue
            tok = line.split()
            if tok and '::' in tok[0] and '/' in tok[0]:
                reg.add(tok[0])
    return reg


def service_list(path):
    names = set()
    with open(path, errors='replace') as f:
        for line in f:
            m = re.match(r'^\d+\s+([^:]+):', line)
            if m:
                names.add(m.group(1).strip())
    return names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--live', required=True)
    ap.add_argument('--stock-vendor', required=True)
    ap.add_argument('--stock-odm')
    ap.add_argument('--fcm8')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    L = a.live

    live_dm = list(manifest_entries(os.path.join(L, 'dm.xml')))
    live_fm = list(manifest_entries(os.path.join(L, 'fm.xml')))
    stock_dm = load_manifest_dir(a.stock_vendor, a.stock_odm)

    k_live = {key(e) for e in live_dm}
    k_stock = {key(e) for e in stock_dm}
    res = {}
    res['device_manifest'] = dict(
        live_instances=len(k_live), stock_instances=len(k_stock),
        removed_vs_stock=sorted(k_stock - k_live), added_vs_stock=sorted(k_live - k_stock))

    fcm = os.path.join(L, 'fcm.xml')
    for label, ents in (('live', live_dm), ('stock', stock_dm)):
        rq, op, ok, names = check_matrix(fcm, ents)
        res[f'fcm7_vs_{label}_device_manifest'] = dict(
            required_missing=rq, optional_not_provided=op, satisfied=len(ok))
    _, _, _, fcm_names = check_matrix(fcm, live_dm)
    res['device_hals_not_in_fcm'] = sorted({f"{e['format']}:{e['name']}" for e in live_dm
                                            if (e['format'], e['name']) not in fcm_names})

    rq, op, ok, _ = check_matrix(os.path.join(L, 'dcm.xml'), live_fm)
    res['dcm_vs_framework_manifest'] = dict(required_missing=rq, optional_not_provided=op,
                                           satisfied=len(ok))

    # declared vs running
    reg = lshal_registered(os.path.join(L, 'lshal-all.txt'))
    svc = service_list(os.path.join(L, 'service-list.txt'))
    def minors(v):
        # a HIDL HAL declared at @M.n also serves @M.0 .. @M.n (interface inheritance)
        maj, mi = v.split('.')
        return [f"{maj}.{i}" for i in range(int(mi) + 1)]
    declared_hidl = {f"{e['name']}@{v}::{e['iface']}/{e['instance']}"
                     for e in live_dm if e['format'] == 'hidl' and e['transport'] == 'hwbinder'
                     for v in e['versions']}
    declared_hidl_expanded = {f"{e['name']}@{m}::{e['iface']}/{e['instance']}"
                              for e in live_dm if e['format'] == 'hidl' and e['transport'] == 'hwbinder'
                              for v in e['versions'] for m in minors(v)}
    declared_aidl = {f"{e['name']}.{e['iface']}/{e['instance']}" for e in live_dm if e['format'] == 'aidl'}
    reg_dev = {r for r in reg if not r.startswith(('android.hidl.', 'android.frameworks.',
                                                    'android.system.'))}
    fw_hidl = {f"{e['name']}@{m}::{e['iface']}/{e['instance']}" for e in live_fm
               if e['format'] == 'hidl' for v in e['versions'] for m in minors(v)}
    res['runtime'] = dict(
        hidl_declared_not_registered=sorted(declared_hidl - reg),
        hidl_registered_not_declared=sorted(r for r in reg_dev - declared_hidl_expanded - fw_hidl),
        aidl_declared_not_registered=sorted(declared_aidl - svc),
        aidl_vendor_registered_not_declared=sorted(
            s for s in svc if '/' in s and s.startswith(('android.hardware.', 'vendor.'))
            and s not in declared_aidl
            and s not in {f"{e['name']}.{e['iface']}/{e['instance']}" for e in live_fm}),
    )
    # framework-side declarations that are not stock AOSP/donor (e.g. compat stand-ins)
    res['framework_manifest_vendor_oplus'] = sorted(
        key(e) for e in live_fm if e['name'].startswith(('vendor.oplus', 'vendor.qti.qspm')))

    if a.fcm8 and os.path.isfile(a.fcm8):
        rq8, op8, ok8, names8 = check_matrix(a.fcm8, live_dm)
        dep = []
        for e in live_dm:
            if not e['name'].startswith('android.hardware.'):
                continue
            mh = [m for m in matrix_hals(a.fcm8) if m['format'] == e['format'] and m['name'] == e['name']]
            if not mh:
                dep.append(f"{key(e)}  (not in matrix 8)")
            elif not any(provided(m, [e]) for m in mh):
                dep.append(f"{key(e)}  (matrix 8 wants {', '.join(sorted({v for m in mh for v in m['versions']}))})")
        res['info_if_target_level_8'] = dict(required_missing=rq8, device_hals_below_level8=sorted(set(dep)))

    with open(a.out, 'w') as f:
        json.dump(res, f, indent=1)
    dm = res['device_manifest']
    print(f"device manifest: live {dm['live_instances']} instances, stock {dm['stock_instances']}; "
          f"removed {len(dm['removed_vs_stock'])}, added {len(dm['added_vs_stock'])}")
    for label in ('live', 'stock'):
        r = res[f'fcm7_vs_{label}_device_manifest']
        print(f"FCM(7) vs {label} device manifest: required missing {len(r['required_missing'])}, "
              f"optional not provided {len(r['optional_not_provided'])}, satisfied {r['satisfied']}")
    r = res['dcm_vs_framework_manifest']
    print(f"DCM vs framework manifest: required missing {len(r['required_missing'])}")
    for k, v in res['runtime'].items():
        print(f"{k}: {len(v)}")
    if 'info_if_target_level_8' in res:
        r = res['info_if_target_level_8']
        print(f"info level 8: required missing {len(r['required_missing'])}, "
              f"device HALs below level 8 {len(r['device_hals_below_level8'])}")


if __name__ == '__main__':
    main()
