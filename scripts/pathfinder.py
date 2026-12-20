"""Generate one local, single-layer route proposal on a bounded 8-way grid."""
import argparse
from decimal import Decimal
from functools import lru_cache
import heapq
import json
from pathlib import Path
import re
import sys

from placement import fields, label, require, unique_keys


# Preserve fine absolute coordinates collected from the EDA API.
U = 100_000_000
# Fixed-point path cost, including an approximation to sqrt(2) per diagonal step.
STRAIGHT, DIAGONAL = 1_000_000_000, 1_414_213_562
DIRECTIONS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))


def units(value):
    require(type(value) in (float, int, Decimal), f"expected numeric mm, got {value!r}")
    d = Decimal(str(value))
    require(d.is_finite() and abs(d) <= 100000, f"invalid mm value {value}")
    q = int(d * U)
    require(Decimal(q)/U == d, f"input exceeds 0.00000001 mm precision: {value}")
    return q


def coords(values, n):
    require(isinstance(values, list) and len(values) == n, f"expected {n} coordinates")
    return tuple(map(units, values))


def rectangle(values):
    l, t, r, b = coords(values, 4)
    require(l < r and t < b, f"invalid rectangle {values}")
    return l, t, r, b


def solve(spec):
    fields(spec, ("net", "layer", "width_mm", "clearance_mm", "step_mm", "corridor_mm",
                  "start_mm", "end_mm", "turn_penalty_mm", "obstacles"),
           ("grid_origin_mm", "edge_mm", "source_sha256", "max_expansions", "frame"))
    net, layer = label(spec["net"]), spec["layer"]
    require(net == net.strip() and net.isprintable(), "invalid net name")
    require(type(layer) is int and layer in (1, 2), "layer must be 1 or 2")
    width, gap, step, penalty = [units(spec[k]) for k in
                                 ("width_mm", "clearance_mm", "step_mm", "turn_penalty_mm")]
    edge = units(spec.get("edge_mm", spec["clearance_mm"]))
    limit = spec.get("max_expansions", 100000)
    require(type(limit) is int and limit > 0, "max_expansions must be a positive integer")
    require(min(width, step) > 0 and min(penalty, gap, edge) >= 0,
            "invalid width, step, turn penalty or spacing")
    x0, y0, x1, y1 = rectangle(spec["corridor_mm"])
    ox, oy = coords(spec.get("grid_origin_mm", [0, 0]), 2)
    start, end = coords(spec["start_mm"], 2), coords(spec["end_mm"], 2)
    require(start != end, "start and end coincide")
    for key, (x, y) in (("start", start), ("end", end)):
        require((x-ox) % step == 0 and (y-oy) % step == 0, f"{key} is off grid")
        require(x0 <= x <= x1 and y0 <= y <= y1, f"{key} outside corridor")

    out = {"tracks": [], "vias": [], "expanded": 0,
           "scope": "local single-layer candidate only, provided obstacles, DRC unverified"}
    if "frame" in spec:
        require(spec["frame"] == "eda-api-mm", "frame must be eda-api-mm when supplied")
        out["frame"] = spec["frame"]
    if "source_sha256" in spec:
        source = spec["source_sha256"]
        require(isinstance(source, str) and re.fullmatch(r"[0-9A-Fa-f]{64}", source),
                "source_sha256 must have 64 hex digits")
        out["source_sha256"] = source

    # Double units before growing/shrinking bounds to preserve half-unit radii.
    inset, expand = width + 2*edge, width + 2*gap
    boxes, ids = [], set()
    require(isinstance(spec["obstacles"], list), "obstacles must be a list")
    for obj in spec["obstacles"]:
        fields(obj, ("id", "box_mm"))
        key = label(obj["id"])
        require(key not in ids, f"duplicate obstacle {key}")
        ids.add(key)
        l, t, r, b = rectangle(obj["box_mm"])
        boxes.append((2*l-expand, 2*t-expand, 2*r+expand, 2*b+expand, key))

    @lru_cache(maxsize=65536)
    def blocked(l, t, r, b):
        # Test the entire closed span, including the full cell of a diagonal.
        # Thin obstacles between sample points and blocked corners both count.
        if min(l-x0, t-y0, x1-r, y1-b)*2 < inset:
            return "edge"
        for left, top, right, bottom, key in boxes:
            if 2*r >= left and 2*l <= right and 2*b >= top and 2*t <= bottom:
                return f"obstacle/{key}"
        return None

    for key, (x, y) in (("start", start), ("end", end)):
        blocker = blocked(x, y, x, y)
        if blocker:
            return out | {"status": "no_path", "reason": f"{key} blocked by {blocker}"}

    def estimate(x, y):
        dx, dy = abs(x - end[0]), abs(y - end[1])
        return min(dx, dy)*DIAGONAL + abs(dx-dy)*STRAIGHT

    # Incoming heading is part of the state. Otherwise a cheap approach at the
    # wrong angle could eliminate the only valid continuation through a bend.
    initial = (*start, -1)
    best = {initial: 0}
    parent = {}
    h = estimate(*start)
    queue = [(h, h, initial)]
    while queue:
        total, rem, state = heapq.heappop(queue)
        paid = total - rem
        if paid != best[state]:
            continue
        x, y, heading = state
        if (x, y) == end:
            break
        if out["expanded"] >= limit:
            return out | {"status": "search_limit", "reason": "max_expansions reached"}
        out["expanded"] += 1
        headings = (range(8) if heading < 0 else
                    (heading, (heading-1) % 8, (heading+1) % 8))
        for direction in headings:
            dx, dy = DIRECTIONS[direction]
            a, b = x + step*dx, y + step*dy
            if blocked(min(x, a), min(y, b), max(x, a), max(y, b)):
                continue
            cost = paid + step*(DIAGONAL if dx and dy else STRAIGHT)
            if heading >= 0 and direction != heading:
                cost += penalty*STRAIGHT
            nxt = (a, b, direction)
            if nxt in best and best[nxt] <= cost:
                continue
            parent[nxt], best[nxt] = state, cost
            h = estimate(a, b)
            heapq.heappush(queue, (cost+h, h, nxt))
    else:
        return out | {"status": "no_path", "reason": "no route under supplied grid and bends"}

    # Refuse a self-intersection if a loop was used to reverse the heading.
    nodes, seen = [state], set()
    while state != initial:
        previous = parent[state]
        for key in ((2*state[0], 2*state[1]),
                    (state[0]+previous[0], state[1]+previous[1])):
            if key in seen or key == (2*start[0], 2*start[1]):
                return out | {"status": "review", "reason": "route crosses itself"}
            seen.add(key)
        state = previous
        nodes.append(state)
    nodes.reverse()
    points = [[start[0]/U, start[1]/U]]
    for current, following in zip(nodes[1:], nodes[2:]):
        if current[2] != following[2]:
            points.append([current[0]/U, current[1]/U])
    points.append([end[0]/U, end[1]/U])
    turns = len(points) - 2
    out["tracks"].append({"net": net, "layer": layer, "width": width/U, "points": points})
    return out | {"status": "candidate", "turns": turns,
                  "length_mm": round((paid - penalty*turns*STRAIGHT)/(U*STRAIGHT), 6),
                  "cost_mm": round(paid/(U*STRAIGHT), 6)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        result = solve(json.loads(args.input.read_text(encoding="utf-8-sig"),
                                  parse_float=Decimal, object_pairs_hook=unique_keys))
    except (ValueError, ArithmeticError, OSError) as exc:
        print(json.dumps({"status": "invalid", "error": str(exc), "tracks": [], "vias": []}))
        return 2
    print(json.dumps(result, indent=2))
    return {"candidate": 0, "no_path": 1, "search_limit": 3, "review": 3}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
