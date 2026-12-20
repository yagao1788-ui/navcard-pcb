"""Read-only comparison of NavCard-style EasyEDA exports. Python 3.12, no plugins."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile
from collections import Counter, defaultdict


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def rows(path, columns, allow_empty=False):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, strict=True)
        names = reader.fieldnames or []
        require(len(names) == len(set(names)) and set(columns) <= set(names),
                f'{path.name} 表头不完整或字段重复，需 {columns}')
        items = list(reader)
    require(items or allow_empty, f'{path.name} 没有数据行')
    for i, item in enumerate(items, 2):
        require(None not in item and None not in item.values(), f'{path.name} 第 {i} 行列数异常')
    return items


def put(table, key, value):
    require(key and key.strip() == key and key not in table, f'键为空、重复或含首尾空白 {key!r}')
    table[key] = value


def index(items, field):
    result = {}
    for item in items:
        put(result, item[field], item)
    return result


def endpoints(pairs):
    pins, names = {}, set()
    for name, listing in pairs:
        require(name and name not in names and listing.split(), f'网络重复、为空或没有端点 {name!r}')
        names.add(name)
        for pin in listing.split():
            require(re.fullmatch(r"[^\s.,;]+\.[^\s.,;]+", pin), f'不支持的端点 {pin!r}')
            put(pins, pin, name)
    require(pins, '空网表')
    return pins


def parse_tel(text):
    # EasyEDA exports use a trailing comma for wrapped records, even across blank lines.
    section, pending, packages, pairs = '', '', {}, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith('$'):
            require(not pending, f'{section} 存在未结束的续行')
            section = line
            continue
        if section not in ('$PACKAGES', '$NETS'):
            continue
        if line.endswith(','):
            pending += line[:-1] + ' '
            continue
        entry, pending = (pending + line).strip(), ''
        require(entry.count(';') == 1, f'{section} 无法解析 {entry[:100]}')
        left, right = (x.strip() for x in entry.split(';'))
        if section == '$NETS':
            if left.startswith("'") or left.endswith("'"):
                require(left.startswith("'") and left.endswith("'") and len(left) > 2, '网名引号异常')
                left = left[1:-1]
            pairs.append((left, right))
        else:
            package = left.partition('!')[0].strip().strip("'")
            require(package and right.split(), f'缺少封装或位号 {entry}')
            for ref in right.split():
                put(packages, ref, package)
    require(section == '$END' and packages, '缺少 $END 或 $PACKAGES')
    return endpoints(pairs), packages


def compare(label, expected, actual, errors):
    for key in sorted(expected.keys() | actual.keys()):
        if expected.get(key) != actual.get(key):
            errors.append(f'{label} {key} 应为 {expected.get(key)!r}，读到 {actual.get(key)!r}')


def design(base):
    netfile, partfile = base / 'Nets.csv', base / 'Parts.csv'
    nets = endpoints((r['Net'], r['Endpoints']) for r in rows(netfile, ['Net', 'Endpoints']))
    parts = index(rows(partfile, ['Ref', 'Fit', 'LCSC', 'MPN_or_land', 'Footprint',
                                   'Assembly_face', 'PCB_X_rear', 'PCB_Y_rear', 'CW_rear']), 'Ref')
    for ref, part in parts.items():
        require(part['Fit'] in ('FIT', 'DNP', 'CONTACT') and part['Footprint'] and
                part['Assembly_face'] in ('FRONT', 'REAR'), f'{ref} 装配状态、封装或板面无效')
        require(part['Fit'] != 'FIT' or (part['LCSC'] and part['MPN_or_land']), f'{ref} 缺料号或型号')
    unknown = {pin.split('.')[0] for pin in nets} - parts.keys()
    require(not unknown, f'无位号记录的端点所属器件 {sorted(unknown)}')
    return nets, parts


def bom(path, parts, errors, smt):
    def refs(value):
        return [s.strip() for s in value.split(',')] if value.strip() else []

    refcol, qtycol, sku, mpn = (('Designator', 'Quantity', 'LCSC Part #', 'Comment')
                                if smt else ('实装位号', '单板净用', '立创料号', '制造商型号'))
    front, back = '正面位号（屏幕侧）', '背面位号'
    data = rows(path, [refcol, qtycol, sku, mpn] + ([] if smt else [front, back]))
    fields = [k for k in data[0] if k == 'Footprint' or k.endswith('封装')]
    require(len(fields) == 1, '需唯一的封装字段')
    fp = fields[0]
    got, expected = {}, {}
    for ref, row in parts.items():
        if row['Fit'] == 'FIT':
            expected[ref] = (row['LCSC'], row['MPN_or_land'], row['Footprint'])
    for row in data:
        names = refs(row[refcol])
        require(names and int(row[qtycol]) == len(names), f'{row[sku]} 单板数量与位号数不符')
        for ref in names:
            put(got, ref, (row[sku], row[mpn], row[fp]))
        if not smt:
            require(sorted(names) == sorted(refs(row[front]) + refs(row[back])), f'{row[sku]} 正反面分配不全或重复')
            for field, face in ((front, 'FRONT'), (back, 'REAR')):
                for ref in refs(row[field]):
                    require(parts[ref]['Assembly_face'] == face, f'{ref} 正反面不一致')
            if '同料号免装位号' in row:
                dnp = [k for k, p in parts.items() if p['Fit'] == 'DNP' and p['LCSC'] == row[sku]]
                require(sorted(dnp) == sorted(refs(row['同料号免装位号'])), f'{row[sku]} 同料号免装清单不符')
    compare(path.name, expected, got, errors)
    return len(data)


def gerber_names(layers):
    suffixes = {'BoardOutlineLayer': 'GKO', 'TopLayer': 'GTL', 'BottomLayer': 'GBL'}
    for side, letter in [('Top', 'T'), ('Bottom', 'B')]:
        for k, suffix in [('SolderMask', 'S'), ('Silkscreen', 'O'), ('PasteMask', 'P')]:
            suffixes[side + k + 'Layer'] = 'G' + letter + suffix
    suffixes.update({f'InnerLayer{i}': f'G{i}' for i in range(1, layers - 1)})
    return {f'Gerber_{name}.{ext}': name for name, ext in suffixes.items()}


def read_archive(path):
    with zipfile.ZipFile(path) as z:
        require(len(z.namelist()) == len(set(z.namelist())), '压缩包内存在重名文件')
        require(sum(x.file_size for x in z.infolist()) <= 128 * 1024**2, '解压数据超出 128 MiB 范围')
        return {name: z.read(name) for name in z.namelist()}


def check_cam(path, manifest, layers, summary):
    names = gerber_names(layers)
    drills = {'Drill_PTH_Through.DRL': b'PLATED', 'Drill_NPTH_Through.DRL': b'NON_PLATED'}
    files = read_archive(path)
    digest = sha(path)
    summary['cam'] = {'archive': path.name, 'sha256': digest, 'files': len(files)}
    expected = names.keys() | drills.keys()
    require(expected == files.keys(), f'制板包文件多出或缺失 {sorted(expected ^ files.keys())}')
    for key, layer in names.items():
        buf = files[key].strip()
        require(buf.split(b'\n', 1)[0].strip() == f'G04 Layer: {layer}*'.encode() and
                b'%MOMM*%' in buf and b'%FS' in buf and buf.endswith(b'M02*') and
                re.search(rb'Y-?\d+D0[13]\*', buf), f'{key} 层名、单位、图形或结束标记异常')
    for key, kind in drills.items():
        buf = files[key].strip()
        require(buf.split(b'\n', 1)[0].strip() == b';TYPE=' + kind and b'M48' in buf and
                b'METRIC' in buf and buf.endswith(b'M30') and b'G85' not in buf, f'{key} 格式异常或含槽孔')
        hits = len(re.findall(rb'(?m)^X-?[\d.]+Y-?[\d.]+\r?$', buf))
        field = 'plated' if kind == b'PLATED' else 'nonplated'
        summary['cam'][field] = hits
        require(hits > 0 and hits == manifest[field], f'{key} 实际 {hits} 孔，清单 {manifest[field]} 孔')
    require(sorted(files) == sorted(manifest['files']), 'CAM.json 文件列表不匹配')
    require(digest == manifest['dfm'], '制板 ZIP 的 SHA-256 与 CAM.json 的 dfm 不匹配')
    return files


def probe_check(probe, parts, pads, errors):
    require(probe['lengthUnit'] in ('mil', 'mm'), '未知飞针文件单位')
    scale = 0.0254 if probe['lengthUnit'] == 'mil' else 1.0

    def table(name, key):
        fields = probe[name]['fields']
        require(len(set(fields)) == len(fields), f'{name} 字段重复')
        return index((dict(zip(fields, line, strict=True)) for line in probe[name]['rows']), key)

    def position(key, expected, actual):
        require(all(abs(float(a) - float(b)*scale) <= 0.001 for a, b in zip(expected, actual, strict=True)),
                f'{key} 坐标不一致，预期 mm {expected}，导出值 {actual} {probe["lengthUnit"]}')

    comp = table('components', 'COMPONENT_NAME')
    require(comp.keys() == parts.keys(), f'飞针位号差异 {sorted(comp.keys() ^ parts.keys())}')
    for ref, row in comp.items():
        part = parts[ref]
        position(ref, (part['PCB_X_rear'], -float(part['PCB_Y_rear'])), (row['X_COORDINATE'], row['Y_COORDINATE']))
        require(row['LAYER'] == ('T' if part['Assembly_face'] == 'REAR' else 'B'), f'{ref} 飞针板面不同')
    pins = table('pins', 'PIN_NAME')
    require(len(pins) == len(pads) and {k.replace('_', '.', 1) for k in pins} == pads.keys(),
            '飞针焊盘编号集合不符')
    # Numbered NET_n names can also describe real multi-pad nets. Compare partitions.
    groups, expected = defaultdict(list), defaultdict(list)
    for key, row in pins.items():
        pin = key.replace('_', '.', 1)
        p = pads[pin]
        position(pin, (p['cam_x'], p['cam_y']), (row['PIN_X'], row['PIN_Y']))
        require(p['layer'] == 'G' + row['LAYER'] + 'L', f'{pin} 飞针焊盘面不同')
        groups[row['NET_NAME'] or ('isolated', pin)].append(pin)
        expected[p['net'] or ('isolated', pin)].append(pin)
    def topology(items):
        return {pin: tuple(sorted(group)) for group in items.values() for pin in group}
    compare('飞针网络端点组', topology(expected), topology(groups), errors)
    return {'components': len(comp), 'pads': len(pins), 'groups': len(groups)}


def audit(board: Path, cam: Path | None = None, export_dir: Path | None = None, layers=4):
    board = Path(board).resolve()
    v, proc = board / 'Validation', board / 'Procurement'
    summary, errors, missing = {}, [], []
    result = dict(summary=summary, errors=errors, missing=missing, historical={},
                  not_verified=['未重跑原生 DRC、铜层开短路与工厂 DFM', '未核贴片厂 CPL、吸取中心、零度与极性',
                                '未验证电气设计、实际加工、实物飞针与装配'])

    def attempt(label, fn):
        try:
            return fn()
        except FileNotFoundError as e:
            missing.append(f'{label} 缺少 {e.filename}')
        except (OSError, ValueError, TypeError, AttributeError, RuntimeError, KeyError,
                csv.Error, zipfile.BadZipFile, OverflowError) as e:
            errors.append(f'{label} {e}')
        return None

    bases = [p for p in (board / 'Import').glob('*') if p.is_dir()]
    if len(bases) != 1:
        missing.append('需要唯一的 Import/<工程名> 目录')
    spec = attempt('设计表', lambda: design(bases[0])) if len(bases) == 1 else None
    if spec:
        nets, parts = spec
        summary.update(nets=len(set(nets.values())), endpoints=len(nets), parts=len(parts),
                       assembly=dict(Counter(p['Fit'] for p in parts.values())),
                       faces=dict(Counter(p['Assembly_face'] for p in parts.values() if p['Fit'] == 'FIT')))
        for name, is_smt in [('Board-BOM.csv', False), ('SMT-parts.csv', True)]:
            summary[name] = attempt(name, lambda: bom(proc / name, parts, errors, is_smt))
        omit = attempt('免装表', lambda: index(rows(proc / 'Do-not-fit.csv', ['位号', '封装'], True), '位号'))
        if omit is not None:
            compare('免装表', {k: p['Footprint'] for k, p in parts.items() if p['Fit'] != 'FIT'},
                    {k: p['封装'] for k, p in omit.items()}, errors)

    tel = {}
    for fn in ('sch.tel', 'pcb.tel'):
        item = attempt(fn, lambda: parse_tel((v / fn).read_text(encoding='utf-8-sig')))
        if item:
            tel[fn] = item
            summary[fn] = {'endpoints': len(item[0]), 'packages': len(item[1])}
            if spec:
                compare(fn, nets, item[0], errors)
                compare(fn, {k: p['Footprint'] for k, p in parts.items()}, item[1], errors)
    if len(tel) == 2 and not spec:
        for key in (0, 1):
            compare('sch.tel 对 pcb.tel', tel['sch.tel'][key], tel['pcb.tel'][key], errors)
    pads = attempt('焊盘表', lambda: index(rows(v / 'pad-centers.csv', ['pad', 'layer', 'net', 'cam_x', 'cam_y']), 'pad'))
    if pads and spec:
        compare('焊盘网络', nets, {k: p['net'] for k, p in pads.items() if p['net']}, errors)
        summary['pads'] = len(pads)
        for pin, p in pads.items():
            part = parts.get(pin.partition('.')[0])
            if not part or p['layer'] != ('GTL' if part['Assembly_face'] == 'REAR' else 'GBL'):
                errors.append(f'{pin} 焊盘面与 Parts.csv 不符或位号未知')

    root = board.parent.parent.parent if board.parent.parent.name == '02_Hardware' else None
    standard = root / '06_Testing' / 'DFM' / (board.name + '-JLC') if root else board / 'CAM'
    manifest_path = standard / 'CAM.json'
    if cam is not None and not manifest_path.is_file():
        manifest_path = Path(cam).parent / 'CAM.json'
    manifest = attempt('CAM 清单', lambda: read_json(manifest_path))
    if not isinstance(manifest, dict) or not all(k in manifest for k in ('archive', 'source', 'dfm', 'files', 'plated', 'nonplated')):
        if manifest_path.exists():
            errors.append('CAM.json 内容不完整')
    else:
        def fabrication():
            filename = manifest['archive']
            require(re.fullmatch(r'[^<>:/\\|?*]+\.zip', filename, re.I), '制板包文件名无效')
            path = Path(cam) if cam is not None else manifest_path.parent / filename
            return check_cam(path, manifest, layers, summary)
        files = attempt('制板包', fabrication)

        def originals():
            folder = Path(export_dir) if export_dir else None
            if folder is None and root:
                for src in sorted((root / 'build' / board.name.lower()).glob('*/Review-CAM.zip')):
                    if sha(src) == manifest['source']:
                        folder = src.parent
                        break
            if folder is None:
                missing.append('缺少匹配的原始导出目录，可提供 --export-dir')
                return
            source = folder / 'Review-CAM.zip'
            require(sha(source) == manifest['source'], '原始导出哈希不符')
            raw = read_archive(source)
            if files:
                for key, data in files.items():
                    require(raw[key] == data, f'{key} 与原始导出不同')
                summary['original_files_matched'] = len(files)
            native_files = list(board.glob('*.eprj2'))
            if len(native_files) != 1:
                missing.append('需要唯一的 .eprj2 工程')
                return
            native = native_files[0]
            for f in (native, v / 'sch.tel', v / 'pcb.tel', v / 'checks.json'):
                require(sha(f) == sha(folder / f.name), f'{f.name} 与导出目录的版本不同')
            summary['native_sha256'] = sha(native)
            if spec and pads:
                summary['probe_export'] = probe_check(json.loads(raw['FlyingProbeTesting.json']), parts, pads, errors)
        attempt('原始导出', originals)

    def history():
        records = read_json(v / 'checks.json')
        require(isinstance(records, list) and records, '空历史记录')
        return {'source': 'Validation/checks.json', 'rerun': False,
                'runs': [{'pcb_state': r['pcb']['state'], 'pcb_count': r['pcb']['totalCount'],
                          'schematic': [{'rule': a['rule'], 'type': a['type'],
                                         'refs': [p['name'].partition('(')[0] for p in a['primitives']]}
                                        for a in r['sch']]} for r in records]}
    result['historical'] = attempt('历史检查', history)
    result['status'] = 'inconsistent' if errors else 'incomplete' if missing else 'consistent'
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board', type=Path)
    parser.add_argument('--cam', type=Path)
    parser.add_argument('--export-dir', type=Path)
    parser.add_argument('--layers', type=int, default=4, choices=range(2, 33))
    data = audit(**vars(parser.parse_args()))
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(data, ensure_ascii=False, indent=2))
    sys.exit({'consistent': 0, 'inconsistent': 1, 'incomplete': 2}[data['status']])
