"""MP15 through drills vs. front-view lands and optional mask bounding boxes."""
from collections import defaultdict
from math import sqrt
import via_screen


def need(test, reason):
    if not test:
        raise ValueError(reason)


def nm(mm):
    value = via_screen.number(mm) * 1_000_000
    need(value == int(value) and abs(value) < 10**12, '坐标超出 MP15 纳米网格')
    return int(value)


def side(layer):
    need(type(layer) is int and layer in (1, 2), '只支持 MP15 顶底面 1/2')
    return layer


def window_box(pad,field):
    try:
        a,b,c,d = map(nm, pad[field])
        if c>a and d>b:
            return a,b,c,d
    except (KeyError, TypeError, ArithmeticError, ValueError):
        pass
    return None


def lands(data, pads):
    # A component may have several lands on one pin. Consume each centre once.
    available = defaultdict(list)
    for c in data['components']:
        for pin, net, x, y in c['pads']:
            available[c['ref']+'.'+str(pin), side(c['layer']), net].append((nm(x), -nm(y)))
    need(isinstance(pads, list) and pads, '缺少焊盘铜形')
    for pad in pads:
        key, layer, net = pad['key'], side(pad['ly']), pad['net']
        need(isinstance(key, str) and key and isinstance(net, str), '无效焊盘标识')
        x, y = nm(pad['x']), nm(pad['y'])
        a, b, c, d = map(nm, pad['rect'])
        need(c > a and d > b and a+c == 2*x and b+d == 2*y, key+' 铜形与中心不符')
        group = available[key, layer, net]
        # MP15 file comparisons only: half of a 0.1 mil centre grid per axis.
        hits = [p for p in group if abs(p[0]-x) <= 1270 and abs(p[1]-y) <= 1270]
        need(len(hits) == 1, key+' 焊盘面别、网络或中心无法唯一匹配')
        group.remove(hits[0])
        w, h, shape = c-a, d-b, pad['shape']
        need(shape in ('RECT', 'OVAL') or (shape == 'ELLIPSE' and w == h),
             key+' 只支持轴对齐矩形、胶囊和圆形')
        # Represent each shape as a rectangle swept by a disk, in doubled nm.
        r = 0 if shape == 'RECT' else min(w,h)
        yield key, layer, net, x, y, w-r, h-r, r, window_box(pad,'mask')
    need(not any(available.values()), '实物模型遗漏快照焊盘')


def screen(data, model):
    need(data['units'] == 'mm' and data['frame'] == 'eda-api-mm' and
         model['origin'] == 'upper left, front view, right-down, mm', '坐标系或单位与 MP15 不符')
    pads = list(lands(data, model['pads']))
    holes = {}
    for (net, x, y), hole in zip(data['vias'], data['holes'], strict=True):
        xy = (nm(x), -nm(y))
        need(xy not in holes and nm(hole)>0, '快照孔位重复或孔径无效')
        holes[xy] = net, nm(hole)
    vias = model['vias']
    need(isinstance(vias, list) and len(vias)==len(holes), '过孔数量不一致')
    annuli, contacts, candidates = [], [], []
    masks = [(*p[:3], *p[-1]) for p in pads if p[-1]]
    # Stencil apertures may split one exposed pad into several windows.
    # Never infer their electrical net from aperture labels.
    paste, paste_hits = [], []
    items = model.get('paste')
    for item in items if isinstance(items,list) else []:
        box=window_box(item,'rect')
        if box and type(item.get('ly')) is int and item['ly'] in (1,2) and isinstance(item.get('key'),str):
            paste.append((item['key'],item['ly'],None,*box))
    windows=masks+paste
    for i, (net, x, y, land, drill) in enumerate(vias):
        u, v, w, h = map(nm, (x, y, land, drill))
        source, diameter = holes.pop((u, v), (None, None))
        need(isinstance(net, str) and net.strip() and net == source and abs(diameter-h) <= 2540,
             f'模型过孔 {i} 的孔位、网络或孔径与快照不符')
        need(w >= h > 0, f'模型过孔 {i} 的焊环或孔径无效')
        annuli.append((w-h)/2_000_000)
        for key, layer, pad_net, px, py, a, b, r, _ in pads:
            dx = 2*abs(u-px)-a
            if dx > h+r:
                continue
            dy = 2*abs(v-py)-b
            dist2 = max(0,dx)**2 + max(0,dy)**2
            if dist2 <= (h+r)**2:
                contacts.append(dict(index=i, net=net, xy_mm=[x,y], key=key,
                                     side=layer, pad_net=pad_net, center_on_land=dist2 <= r*r,
                                     relation='tangent' if dist2==(h+r)**2 else 'overlap'))
        for key, layer, pad_net, a, b, c, d in windows:
            dx = max(a-u, u-c)
            if 2*dx>h:
                continue
            dy = max(b-v, v-d)
            dist2 = 4*(max(0,dx)**2 + max(0,dy)**2)
            if dist2 <= h*h:
                # Signed centre-to-rectangle distance, less the nominal radius.
                margin = (sqrt(dist2) + 2*min(0,max(dx,dy)) - h)/2_000_000
                hit=dict(index=i, net=net, xy_mm=[x,y], key=key, side=layer, margin_mm=margin,
                         relation='tangent' if dist2==h*h else 'overlap')
                if pad_net is None:
                    paste_hits.append(hit)
                else:
                    candidates.append(dict(hit,pad_net=pad_net))
    nominal = via_screen.audit(dict(units='mm', vias=[v[:3] for v in vias],
                                    holes=[v[-1] for v in vias]))
    need(nominal['status']=='screened', nominal['reason'])
    copper = {(p['index'],p['key'],p['side']) for p in contacts}
    for hit in candidates:
        hit['mask_only'] = (hit['index'],hit['key'],hit['side']) not in copper
        hit['net_mismatch'] = hit['net'] != hit['pad_net']
    candidates.sort(key=lambda x:(not x['net_mismatch'],not x['mask_only'],x['margin_mm']))
    return dict(status='screened', reason=None, contacts=contacts,
                affected_vias=len({hit['index'] for hit in contacts}),
                overlap_vias=len({hit['index'] for hit in contacts if hit['relation']=='overlap'}),
                tangent_count=sum(hit['relation']=='tangent' for hit in contacts),
                mask_status=('complete' if len(masks)==len(pads) else 'partial') if masks else 'unknown',
                mask_rect_candidates=candidates,
                paste_status=('parsed' if len(paste)==len(items) else 'partial') if paste else 'unknown',
                paste_windows=len(paste), paste_rect_candidates=paste_hits,
                model_closest_gap_mm=(nominal['closest'] or {}).get('gap_mm'),
                min_annular_mm=min(annuli, default=None))


def audit(data, model):
    try:
        return screen(data, model)
    except (KeyError, TypeError, ArithmeticError, ValueError) as exc:
        return dict(status='unknown', reason=str(exc), affected_vias=None,
                    contacts=[], model_closest_gap_mm=None, min_annular_mm=None,
                    overlap_vias=None, tangent_count=None,
                    mask_status='unknown', mask_rect_candidates=[],
                    paste_status='unknown', paste_windows=None, paste_rect_candidates=[])
