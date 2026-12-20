"""Enumerate single-footprint poses on a local grid. No EDA or file writes."""
import argparse
from collections import Counter
from decimal import Decimal
import heapq
import json
import math
from pathlib import Path
import sys


# Input resolution 0.00001 mm. Use integer distances for boundary decisions.
U = 100000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(obj, required, optional=()):
    require(isinstance(obj, dict), "expected an object")
    missing, extra = set(required) - obj.keys(), obj.keys() - set(required) - set(optional)
    require(not missing and not extra, f"missing={sorted(missing)}, unexpected={sorted(extra)}")


def label(value):
    require(isinstance(value, str) and value.strip(), "expected a nonempty identifier")
    return value


def units(value):
    require(type(value) in (float, int, Decimal), f"expected numeric mm, got {value!r}")
    d = Decimal(str(value))
    require(d.is_finite() and abs(d) <= 100000, f"invalid mm value {value}")
    q = int(d * U)
    require(Decimal(q) / U == d, f"input exceeds 0.00001 mm precision: {value}")
    return q


def coords(values, n):
    require(isinstance(values, list) and len(values) == n, f"expected {n} coordinates")
    return tuple(map(units, values))


def rotate(x, y, angle):
    return {0: (x, y), 90: (-y, x), 180: (-x, -y), 270: (y, -x)}[angle]


def solve(spec):
    fields(spec, ("board_mm", "edge_mm", "gap_mm", "window_mm", "step_mm",
                  "part", "fixed", "keepouts", "links"), ("limit",))
    width, height = coords(spec["board_mm"], 2)
    x0, y0, x1, y1 = coords(spec["window_mm"], 4)
    edge, gap, step = (units(spec[k]) for k in ("edge_mm", "gap_mm", "step_mm"))
    limit = spec.get("limit", 5)
    require(width > 0 and height > 0 and step > 0 and min(edge, gap) >= 0, "invalid board/grid")
    require(x0 <= x1 and y0 <= y1, "reversed window")
    require(type(limit) is int and limit > 0, "limit must be a positive integer")
    p = spec["part"]
    fields(p, ("ref", "side", "size_mm", "angles_deg", "pads_mm"))
    ref, side, angles = label(p["ref"]), p["side"], p["angles_deg"]
    w, h = coords(p["size_mm"], 2)
    require(side in ("top", "bottom") and min(w, h) > 0, "invalid part side or size")
    require(isinstance(angles, list) and angles and all(
        type(a) is int and a in (0, 90, 180, 270) for a in angles
    ) and len(set(angles)) == len(angles), "use unique integer right angles 0..270")
    require(isinstance(p["pads_mm"], dict), "pads_mm must be an object")
    pads = {label(k): coords(v, 2) for k, v in p["pads_mm"].items()}
    require(all(2*abs(x) <= w and 2*abs(y) <= h for x, y in pads.values()),
            "pad outside footprint envelope")

    objects, ids, links, names = [], {ref}, [], set()
    for key in ("fixed", "keepouts"):
        require(isinstance(spec[key], list), f"{key} must be a list")
        for obj in spec[key]:
            fields(obj, ("ref", "side", "box_mm"))
            tag = label(obj["ref"])
            require(tag not in ids, f"duplicate ref {tag}")
            ids.add(tag)
            left, top, right, bottom = coords(obj["box_mm"], 4)
            require(left < right and top < bottom, f"invalid box for {tag}")
            require(obj["side"] in ("top", "bottom", "both"), f"invalid side for {tag}")
            if obj["side"] in (side, "both"):
                objects.append((f"{key}/{tag}", left, top, right, bottom))
    require(isinstance(spec["links"], list), "links must be a list")
    for link in spec["links"]:
        fields(link, ("name", "point_mm"), ("pad", "min_mm", "max_mm", "weight"))
        name, pin = label(link["name"]), link.get("pad")
        require(name not in names, f"duplicate link {name}")
        names.add(name)
        if "pad" in link:
            require(label(pin) in pads, f"unknown pad {pin}")
        tx, ty = coords(link["point_mm"], 2)
        low = units(link.get("min_mm", 0))
        high = units(link["max_mm"]) if "max_mm" in link else None
        weight = link.get("weight", 1)
        require(type(weight) is int and weight >= 0, f"invalid weight for {name}")
        require(low >= 0 and (high is None or high >= low), f"invalid bounds for {name}")
        links.append((name, pin, tx, ty, low, high, weight))

    rejected = Counter()
    xs, ys = range(x0, x1 + 1, step), range(y0, y1 + 1, step)
    count = len(xs) * len(ys) * len(angles)
    # Double both extents, so an odd number of length units never rounds down.
    def check(x, y, bw, bh, offsets):
        if 2*min(x, width-x) < bw + 2*edge or 2*min(y, height-y) < bh + 2*edge:
            return "edge"
        for tag, left, top, right, bottom in objects:
            dx = 2*max(left-x, x-right) - bw
            dy = 2*max(top-y, y-bottom) - bh
            if (dx < 0 and dy < 0) or max(dx, 0)**2 + max(dy, 0)**2 < (2*gap)**2:
                return tag
        cost, distances = 0, {}
        for name, pin, tx, ty, low, high, weight in links:
            ox, oy = offsets.get(pin, (0, 0))
            ax, ay = abs(x+ox-tx), abs(y+oy-ty)
            sq = ax**2 + ay**2
            if sq < low**2:
                return f"min/{name}"
            if high is not None and sq > high**2:
                return f"max/{name}"
            cost += weight * (ax + ay)
            distances[name] = round(math.sqrt(sq)/U, 6)
        return cost, distances

    def poses():
        for a in sorted(angles):
            bw, bh = (w, h) if a % 180 == 0 else (h, w)
            offsets = {k: rotate(-u if side == "bottom" else u, v, a)
                       for k, (u, v) in pads.items()}
            for y in ys:
                for x in xs:
                    result = check(x, y, bw, bh, offsets)
                    if isinstance(result, str):
                        rejected[result] += 1
                    else:
                        cost, distances = result
                        yield cost, a, y, x, distances, offsets

    candidates = []
    for cost, a, y, x, distances, offsets in heapq.nsmallest(limit, poses()):
        candidates.append({
            "xy_mm": [x/U, y/U], "angle_deg": a, "weighted_manhattan_mm": cost/U,
            "distances_mm": distances,
            "pads_mm": {k: [(x+u)/U, (y+v)/U] for k, (u, v) in offsets.items()}
        })
    return {"status": "candidates" if candidates else "no_candidate", "part": ref,
            "side": side, "searched": count, "feasible": count - rejected.total(),
            "rejected_first": dict(rejected), "candidates": candidates,
            "scope": "one rectangular envelope, local grid only; routing and DRC unverified"}


def unique_keys(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        spec = json.loads(args.input.read_text(encoding="utf-8-sig"),
                          parse_float=Decimal, object_pairs_hook=unique_keys)
        result = solve(spec)
    except (ValueError, OSError, ArithmeticError) as exc:
        print(json.dumps({"status": "invalid", "error": str(exc)}))
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["candidates"] else 1


if __name__ == "__main__":
    sys.exit(main())
