"""Nominal via drill edge spacing and exact XY pad-centre candidates in eda.py snapshots."""
import argparse
from bisect import insort
from decimal import Decimal, localcontext
import json
import math
from pathlib import Path
import sys


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('需要有限的毫米数值')
    return Decimal(str(value))


def output_mm(value):
    result = float(value)
    if not math.isfinite(result) or (not result and value):
        raise ValueError('超出输出数值范围')
    return result


def pad_matches(components, vias):
    """Match XY only. No assumptions about pad shape, copper layers, paste or plating."""
    locations = {}
    for via in vias:
        locations.setdefault(tuple(via['xy_mm']), []).append(via)
    hits, count, covered, missing = [], 0, 0, False
    for part in components if isinstance(components, list) else []:
        pads = part.get('pads') if isinstance(part, dict) else None
        if not isinstance(pads, list) or not pads:
            missing = True
            continue
        for pad in pads:
            if (not isinstance(pad, list) or len(pad) != 4
                    or not all(type(x) in (int, float) and math.isfinite(x) for x in pad[2:])
                    or type(pad[0]) not in (int, str) or not isinstance(pad[1], str)
                    or not isinstance(part.get('ref'), str) or not part['ref'].strip()):
                missing = True
                continue
            covered += 1
            same = locations.get(tuple(pad[2:]), [])
            count += len(same)
            for via in same[:30-len(hits)]:
                hits.append(dict(via=via, ref=part['ref'], pin=pad[0], net=pad[1]))
    return dict(pad_status=('partial' if missing else 'complete') if covered else 'unknown',
                pad_count=count if covered else None, pad_centers=hits)


def screen(data, minimum):
    if not isinstance(data, dict) or data.get('units') != 'mm':
        raise ValueError('需要明确声明 units=mm 的快照')
    raw, holes = data.get('vias'), data.get('holes')
    if not isinstance(raw, list) or not isinstance(holes, list) or len(raw) != len(holes):
        raise ValueError('vias 与 holes 须为等长列表，孔径按原始顺序与过孔一一对应')
    limit = number(minimum) if minimum is not None else None
    if limit is not None and limit < 0:
        raise ValueError('净距筛查值不能为负')
    vias, points = [], []
    for i, (via, d) in enumerate(zip(raw, holes)):
        if (not isinstance(via, list) or len(via) != 3 or not isinstance(via[0], str)
                or not via[0].strip() or number(d) <= 0):
            raise ValueError(f'过孔 {i} 的网络、坐标或孔径无效')
        points.append((number(via[1]), number(via[2]), number(d)/2, i))
        vias.append(dict(index=i, net=via[0], xy_mm=via[1:], diameter_mm=d))

    # Sweep along the larger span. Even the largest remaining radius must be able
    # to improve the closest pair or fall below the requested screening distance.
    def span(axis):
        values = [p[axis] for p in points]
        return max(values, default=0)-min(values, default=0)
    axis = 1 if span(1) > span(0) else 0
    points.sort(key=lambda p: p[axis])
    largest = max((p[2] for p in points), default=0)
    best, count, examples = None, 0, []
    for k, a in enumerate(points):
        for m in range(k+1, len(points)):
            b = points[m]
            lower = b[axis]-a[axis]-a[2]-largest
            if best and lower > best[0] and (limit is None or lower >= limit):
                break
            distance = ((a[0]-b[0])**2 + (a[1]-b[1])**2).sqrt()
            gap = distance-a[2]-b[2]
            row = (gap, *sorted((a[3], b[3])), distance)
            if best is None or row < best:
                best = row
            if limit is not None and gap < limit:
                count += 1
                insort(examples, row)
                del examples[10:]

    def pair(row):
        gap, i, j, distance = row
        return dict(a=vias[i], b=vias[j], center_mm=output_mm(distance), gap_mm=output_mm(gap))
    return dict(status='screened', reason=None, via_count=len(vias), closest=pair(best) if best else None,
                min_gap_mm=minimum, below_count=count if limit is not None else None,
                below_examples=list(map(pair, examples)), **pad_matches(data.get('components'), vias))


def audit(data, min_gap_mm=None):
    """No assumed factory limit. Zero screens strictly overlapping nominal circles."""
    try:
        with localcontext() as context:
            context.prec = 40
            return screen(data, min_gap_mm)
    except (ValueError, ArithmeticError) as exc:
        return dict(status='unknown', reason=str(exc), via_count=None, closest=None,
                    min_gap_mm=None, below_count=None, below_examples=[],
                    pad_status='unknown', pad_count=None, pad_centers=[])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--min-gap-mm', type=float)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        report = audit(json.loads(args.path.read_bytes()), args.min_gap_mm)
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
        sys.exit(int(report['status'] != 'screened'))
    except (OSError, ValueError) as error:
        parser.error(str(error))
