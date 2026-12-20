"""Read-only RevD6 R7 Gerber projection. See references/planes.md for scope and coordinate frames."""
import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

try:
    from shapely import LineString, Point, Polygon, union_all
    from shapely.errors import GEOSException
except ImportError:
    print('{"status":"unknown","reason":"Shapely 2 required. See references/planes.md"}')
    raise SystemExit(2)


CAM_SHA = "8e7ee81220c272fc92517c9ed2d685cdd625821ad7fb80a168584cad5e95b1ee"
ROUTES_SHA = "012516d8fc7174081a0fc95f48bacc9858ff328af4e5daa85becbf72e1e287ac"
PROJECT_SHA = "2aa26e6506ef7a44cff584ef09b79574301680336d9eb079f23d20dc220c11b1"
DEFAULT_NETS = ("SPI_CLK", "USB_DP", "USB_DM", "RF50")
VIA_ZONE = 0.56  # R7-specific attribution radius, in mm. No tolerance on plane void geometry.
LAYERS = {1: ("GTL", "G1"), 2: ("GBL", "G2")}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def cam_point(x, y, native):
    u, v = (x - 101.6, y + 76.2) if native else (70 - x, -y)
    return round(u, 5), round(v, 5)


def section(lines, name):
    a, b = f"G04 {name} Start*", f"G04 {name} End*"
    check(lines.count(a) == lines.count(b) == 1, f"{name} 数据区不唯一")
    return lines[lines.index(a) + 1:lines.index(b)]


def decode(line):
    match = re.fullmatch(r"G01X(-?\d+)Y(-?\d+)D0([123])\*", line)
    check(match is not None, f"不支持的 Gerber 指令 {line[:50]}")
    return (int(match[1]) / 1e5, int(match[2]) / 1e5), int(match[3])


def segment(width, a, b):
    return round(width, 5), *sorted((a, b))


def track_shapes(lines):
    apertures = {m[1]: float(m[2]) for t in lines
                 if (m := re.fullmatch(r"%ADD(\d+)C,([.\d]+)\*%", t))}
    edges = []
    width = previous = None
    for line in section(lines, "Track"):
        if select := re.fullmatch(r"G54D(\d+)\*", line):
            width = apertures[select[1]]
            continue
        point, code = decode(line)
        check(width and code in (1, 2), "非圆形线刷或不支持的走线")
        if code == 1:
            check(previous is not None, "缺少走线起点")
            edges.append(segment(width, previous, point))
        previous = point
    return edges


def inner_plane(lines, vias):
    # Only the poured region identifies the plane. Flashing the vias first would
    # incorrectly assign all 287 via lands to the same reference net.
    raw = section(lines, "Copper")
    check(raw[0] == "G36*" and raw[-1] == "G37*", "需要单一闭合内层铜区")
    ring = []
    for op in raw[1:-1]:
        p, code = decode(op)
        check(code == (1 if ring else 2), "内层铜区指令序列异常")
        ring.append(p)
    check(ring[0] == ring[-1], "内层铜区未闭合")
    # EasyEDA R7 uses retraced keyholes. Resolve retraced cuts to interiors.
    zone = Polygon(ring).buffer(0)
    check(zone.is_valid and not zone.is_empty and zone.geom_type == "Polygon", "不支持的内层铜区")
    return identify(zone, vias)


def identify(zone, vias):
    contacts = Counter(net for p, net in vias.items() if zone.covers(Point(p)))
    check(len(contacts) == 1, "铜面未唯一对应过孔网络")
    net, hits = next(iter(contacts.items()))
    check(net in ("GND", "3V3") and hits == list(vias.values()).count(net), "铜面覆盖的过孔不一致")
    distances = [zone.distance(Point(p)) for p, other in vias.items() if other != net]
    check(distances and min(distances) > 0.55 and max(distances) < VIA_ZONE,
          "反焊盘几何与 R7 不一致")
    return zone, dict(net=net, via_contacts=hits, clearance_radii_mm=[
        round(min(distances), 5), round(max(distances), 5)])


def read_cam(content, vias):
    check(digest(content) == CAM_SHA, "制板包与 RevD6 R7 哈希不符，停止套用专用规则")
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        def read(ext):
            name, = [n for n in z.namelist() if n.endswith(ext)]
            return z.read(name).decode("ascii").splitlines()

        drills = read("_PTH_Through.DRL")
        check(drills[0] == ";TYPE=PLATED" and "T01C0.30000" in drills, "PTH 钻表不符")
        holes = [tuple(map(float, row[1:].split("Y"))) for row in drills if row.startswith("X")]
        check(len(holes) == len(vias) == 287 and set(holes) == set(vias), "过孔与成品钻表不匹配")
        planes, tracks = {}, {}
        for ext in ("G1", "G2", "GTL", "GBL"):
            raw = read("." + ext)
            check("%FSLAX45Y45*%" in raw and "%MOMM*%" in raw, "非 R7 坐标格式")
            flash = section(raw, "Via")
            check(f"%ADD{flash[0][4:-1]}C,0.6*%" in raw, "过孔外径不符")
            check(Counter(map(decode, flash[1:])) == Counter((p, 3) for p in vias),
                  f"{ext} 过孔焊盘与钻孔不匹配")
            if ext in ("G1", "G2"):
                planes[ext] = inner_plane(raw, vias)
            else:
                tracks[ext] = track_shapes(raw)
    check([planes[k][1]["net"] for k in ("G1", "G2")] == ["GND", "3V3"], "内层顺序不符")
    return planes, tracks


def via_map(routes, native):
    return {cam_point(x, y, native): net for net, x, y in routes["vias"]}


def load_input(board, native_path):
    data = (board / "routes.json").read_bytes()
    check(digest(data) == ROUTES_SHA, "路由记录与 RevD6 R7 不符")
    base = json.loads(data)
    vias = via_map(base, False)
    if not native_path:
        return base, vias, ROUTES_SHA
    raw = native_path.read_bytes()
    native = json.loads(raw)
    check(native["source_sha256"] == PROJECT_SHA and native["frame"] == "eda-api-mm" and
          native["units"] == "mm" and native["arcs"] == 0, "原生工程、坐标系或图元类型不符")
    check([15, "GND"] in native["pours"] and [16, "3V3"] in native["pours"], "原生内层不符")
    check(via_map(native, True) == vias and len(native["vias"]) == len(vias), "原生过孔网络不符")
    return native, vias, digest(raw)


def match_tracks(routes, native, tracks, nets):
    selected = defaultdict(list)
    for layer, (surface, _) in LAYERS.items():
        expected, chosen = [], defaultdict(list)
        for t in routes["tracks"]:
            check(t["layer"] in LAYERS, "不支持内层走线")
            if layer != t["layer"]:
                continue
            points = [cam_point(*p, native) for p in t["points"]]
            for a, b in zip(points, points[1:]):
                edge = segment(t["width"], a, b)
                expected.append(edge)
                if t["net"] in nets:
                    chosen[t["net"]].append(edge)
        if native:
            check(Counter(expected) == Counter(tracks[surface]), f"{surface} 原生线宽或端点与 CAM 不符")
        for net, edges in chosen.items():
            for width in {e[0] for e in edges}:
                lines = union_all([LineString([a, b]) for w, a, b in edges if w == width])
                if not native:
                    # Import polylines can be split or concatenated by the editor.
                    strokes = union_all([LineString([a, b]) for w, a, b in tracks[surface] if w == width])
                    check(lines.difference(strokes.buffer(0.00001)).length < 0.00001,
                          f"{surface} {net} 未覆盖于同宽成品线，请使用原生快照")
                selected[net, layer].append(lines)
    return selected


def project(line, zone, net, ref, vias):
    # Measure first, attribute second. Proximity never erases a plane opening.
    missing = line.difference(zone)
    length = missing.length
    result = dict(projected_mm=round(line.length, 5), missing_reference_mm=round(length, 5))
    for same, key in ((True, "own_via_mm"), (False, "other_via_mm")):
        affected = [Point(p).buffer(VIA_ZONE, 48) for p, n in vias.items()
                    if n != ref and (n == net) == same and missing.distance(Point(p)) <= VIA_ZONE]
        remainder = missing.difference(union_all(affected)) if affected else missing
        result[key] = round(max(0, missing.length - remainder.length), 5)
        missing = remainder
    result["outside_via_zones_mm"] = round(missing.length, 5)
    if missing.length > 0.00001:
        result["outside_via_zones_cam"] = missing.__geo_interface__
    return result


def compare_centers(source, native, tolerance=.0001):
    """Compare centerlines bidirectionally, independent of splits and repeated strokes."""
    def grouped(d, api):
        groups = defaultdict(list)
        for t in d["tracks"]:
            k = (t["net"], t["layer"], round(t["width"], 5))
            groups[k].append(LineString([cam_point(x,y,api) for x,y in t["points"]]))
        return {k:union_all(lines) for k,lines in groups.items()}
    old, new = grouped(source,False), grouped(native,True)
    gaps = []
    for k in sorted(old.keys() | new.keys()):
        for label, a, b in (("import",old,new),("native",new,old)):
            if k not in a:
                continue
            outside = a[k] if k not in b else a[k].difference(b[k].buffer(tolerance))
            if not outside.is_empty:
                gaps.append(dict(net=k[0],layer=k[1],width_mm=k[2],only_in=label,
                                 length_mm=round(outside.length,6)))
    return dict(tolerance_mm=tolerance,groups=len(old.keys() | new.keys()),differences=gaps)


def analyze(board, cam, native_path=None, nets=DEFAULT_NETS):
    routes, vias, route_hash = load_input(board, native_path)
    planes, tracks = read_cam(cam.read_bytes(), vias)
    chosen = match_tracks(routes, bool(native_path), tracks, nets)
    report = {}
    for net in nets:
        rows = {}
        for k, (surface, inner) in LAYERS.items():
            if not chosen[net, k]:
                continue
            zone, info = planes[inner]
            check(net != info["net"], "请选择信号网络")
            rows[surface] = dict(adjacent=inner, reference=info["net"],
                                 **project(union_all(chosen[net, k]), zone, net, info["net"], vias))
        check(rows, f"未找到外层走线 {net}")
        report[net] = rows
    comparison=compare_centers(json.loads((board/"routes.json").read_bytes()),routes) if native_path else None
    return dict(status="geometry_only", cam_sha256=CAM_SHA, routes_sha256=route_hash,centerlines=comparison,
                source="native" if native_path else "import", via_zone_mm=VIA_ZONE,
                planes={key: meta for key, (_, meta) in planes.items()}, nets=report,
                limits="仅投影到邻层参考铜区。过孔周围按距离归类，未证明回流连续、阻抗或 EMC。")


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("board", type=Path)
    arg.add_argument("--cam", type=Path, required=True)
    arg.add_argument("--native", type=Path)
    arg.add_argument("--nets", nargs="+", default=DEFAULT_NETS)
    args = arg.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        output = analyze(args.board, args.cam, args.native, args.nets)
    except (OSError, ValueError, TypeError, KeyError, IndexError, zipfile.BadZipFile, GEOSException) as e:
        print(json.dumps({"status": "unknown", "reason": str(e)}, ensure_ascii=False))
        return 2
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
