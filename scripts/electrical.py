"""Offline engineering estimates. Units live in the input keys. See references/electrical.md."""

import argparse
import json
import math
import sys
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(record, required, optional=""):
    require(isinstance(record, dict), "需要 JSON 对象")
    expected = set(required.split())
    missing = expected - record.keys()
    extra = record.keys() - expected - set(optional.split())
    require(not missing, "缺少参数 " + ", ".join(sorted(missing)))
    require(not extra, "未识别参数 " + ", ".join(sorted(extra)))


def label(item, key="name"):
    value = item[key]
    require(isinstance(value, str) and value.strip(), f"{key} 须提供非空文本")
    return value.strip()


def num(item, key, *, minimum=0, allow_equal=False):
    x = item[key]
    require(type(x) in (int, float) and math.isfinite(x), f"{key} 须为有限数值")
    require(x > minimum or (allow_equal and x == minimum), f"{key} 低于可用范围或为零")
    return float(x)


def impedance(case):
    pair = case.get("geometry") == "edge_pair"
    require(pair or case.get("geometry") == "microstrip", "仅处理 microstrip 或 edge_pair")
    fields(case, "name geometry stackup_source er h_mm t_um width_mm" + (" gap_mm" if pair else ""),
           "target_ohm")
    source = label(case, "stackup_source")
    er = num(case, "er")
    h, t, w = num(case, "h_mm"), num(case, "t_um") / 1000, num(case, "width_mm")
    require(2 <= er <= 6 and t / h <= 0.25 and 0.2 <= w / h <= 3,
            "超出本工具初筛范围，需 2≤Er≤6，T/H≤0.25，0.2≤W/H≤3")
    factor = 1.0
    if pair:
        ratio = num(case, "gap_mm") / h
        require(0.2 <= ratio <= 5, "超出本工具初筛范围，需 0.2≤S/H≤5")
        factor = 2 * (1 - 0.48 * math.exp(-0.96 * ratio))
    # TI SNLA187 fig. 5-1, rectangular exposed trace and infinite reference plane.
    coefficient = 87 / math.sqrt(er + 1.41)
    z0 = coefficient * math.log(5.98 * h / (0.8 * w + t))
    z = z0 * factor
    require(20 <= z0 <= 150 and 20 <= z <= 150, "阻抗超出经验式初筛范围 20–150 Ω")
    result = dict(stackup_source=source, geometry=case["geometry"], isolated_ohm=z0,
                  impedance_ohm=z, limitations="均匀外层微带，忽略阻焊、邻铜与过孔。需按厂家叠层及实测复核。")
    if "target_ohm" in case:
        target = num(case, "target_ohm")
        result["delta_percent"] = 100 * (z - target) / target
        # Invert the same approximation at constant edge-to-edge spacing.
        if 20 <= target <= 150 and 20 <= target / factor <= 150:
            width = (5.98 * h * math.exp(-target / (coefficient * factor)) - t) / 0.8
            if 0.2 <= width / h <= 3:
                result["candidate_width_mm"] = width
        if "candidate_width_mm" not in result:
            result["width_note"] = "目标或反算线宽超出模型初筛范围"
    return result


def dc(case):
    fields(case, "name current_a temp_c segments", "budget_mv")
    current = num(case, "current_a")
    temp = num(case, "temp_c", minimum=-55, allow_equal=True)
    require(temp <= 150, "铜温超出本工具范围")
    # NBS Circular 31, 100% IACS, linear change in resistance relative to 20 °C.
    rho = 1.7241e-8 * (1 + 0.00393 * (temp - 20))
    segments = case["segments"]
    require(isinstance(segments, list) and segments, "segments 应为非空数组")
    rows = []
    for index, seg in enumerate(segments):
        try:
            require(isinstance(seg, dict), "路径段应为对象")
            kind = seg.get("kind")
            area = None
            if kind == "trace":
                fields(seg, "name kind length_mm width_mm t_um")
                area = num(seg, "width_mm") * num(seg, "t_um") / 1000
            elif kind == "via":
                fields(seg, "name kind length_mm finished_mm plating_um count")
                count = seg["count"]
                require(type(count) is int and count > 0, "count 应为正整数")
                wall = num(seg, "plating_um") / 1000
                area = math.pi * wall * (num(seg, "finished_mm") + wall) * count
            elif kind == "resistance":
                fields(seg, "name kind mohm")
                r = num(seg, "mohm")
            else:
                raise ValueError("kind 仅支持 trace、via、resistance")
            if area is not None:
                # length [mm], area [mm²], rho [Ω m] -> mΩ.
                r = 1e6 * rho * num(seg, "length_mm") / area
            row = dict(name=label(seg), kind=kind, mohm=r, drop_mv=current * r, loss_mw=current**2 * r)
            if area is not None:
                row.update(area_mm2=area, density_a_mm2=current / area)
            rows.append(row)
        except ValueError as e:
            raise ValueError(f"segments[{index}] {e}") from e
    total = math.fsum(row["mohm"] for row in rows)
    copper = [row for row in rows if "area_mm2" in row]
    result = dict(segments=rows, total_mohm=total, drop_mv=current * total, loss_mw=current**2 * total,
                  largest_drop=max(rows, key=lambda row: row["drop_mv"])["name"],
                  limitations="仅覆盖输入的串联路径，过孔组按均流。需另核实回流、共享负载、温升及工艺。")
    if copper:
        result["min_copper_area"] = min(copper, key=lambda row: row["area_mm2"])["name"]
    if "budget_mv" in case:
        result["margin_mv"] = num(case, "budget_mv") - result["drop_mv"]
    return result


def transient(case):
    fields(case, "name step_a rise_ns response_us effective_uf esr_mohm loop_nh budget_mv")
    step, rise, hold = (num(case, k) for k in ("step_a", "rise_ns", "response_us"))
    cap, budget = num(case, "effective_uf"), num(case, "budget_mv")
    inductive = 1000 * num(case, "loop_nh", allow_equal=True) * step / rise
    resistive = num(case, "esr_mohm", allow_equal=True) * step
    sag = 1000 * step * hold / cap
    remaining = budget - resistive - inductive
    result = dict(capacitive_mv=sag, esr_mv=resistive, inductive_mv=inductive,
                  sum_mv=sag + resistive + inductive, margin_mv=remaining - sag,
                  target_mohm=budget / step,
                  limitations="保守叠加三项峰值，未模拟稳压环路、频率相关阻抗和谐振，须在负载端实测。")
    if remaining > 0:
        result["min_effective_uf"] = 1000 * step * hold / remaining
    else:
        result["cap_note"] = "ESR 和电感项已耗尽预算，单独增加容量在此模型中无法满足目标。"
    return result


def skew(case):
    """Two explicit routes with the same timing endpoints, not a net-length comparison."""
    fields(case, "name source paths budget_ps")
    source = label(case, "source")
    paths = case["paths"]
    require(isinstance(paths, list) and len(paths) == 2, "需要两条同一时序基准的路径")
    delays = {}
    for path in paths:
        fields(path, "name segments")
        name, segments = label(path), path["segments"]
        require(name not in delays, "路径名重复")
        require(isinstance(segments, list) and segments, "缺少路径分段")
        terms = []
        for segment in segments:
            if isinstance(segment, dict) and "delay_ps" in segment:
                fields(segment, "name delay_ps")
                value = num(segment, "delay_ps", allow_equal=True)
            else:
                fields(segment, "name length_mm ps_per_mm")
                value = num(segment, "length_mm") * num(segment, "ps_per_mm")
            terms.append(dict(name=label(segment), delay_ps=value))
        delays[name] = dict(delay_ps=math.fsum(t["delay_ps"] for t in terms), segments=terms)
    a, b = (p["delay_ps"] for p in delays.values())
    return dict(source=source, paths=delays, first_minus_second_ps=a-b, skew_ps=abs(a-b),
                margin_ps=num(case, "budget_ps", allow_equal=True)-abs(a-b),
                limitations="仅计算给定两条路径的静态传播偏斜。未验证边沿、抖动、串扰、眼图或建立保持时间。")


def pdn(case):
    """Sample a lumped one-port: a source RL branch in parallel with series RLC branches."""
    fields(case, "name source start_hz stop_hz source_mohm source_nh caps budget_mv step_a")
    source = label(case, "source")
    f0, f1 = num(case, "start_hz"), num(case, "stop_hz")
    require(f0 < f1, "扫频范围需递增")
    r, l = num(case, "source_mohm")*1e-3, num(case, "source_nh")*1e-9
    target = num(case, "budget_mv") / num(case, "step_a")
    require(isinstance(case["caps"],list) and 1 <= len(case["caps"]) <= 128, "需要 1 至 128 条电容支路")
    caps, resonances = [], {}
    for branch in case["caps"]:
        fields(branch, "name effective_uf esr_mohm loop_nh")
        ref = label(branch)
        require(ref not in resonances, "电容支路名称重复")
        c = num(branch,"effective_uf")*1e-6
        esr = num(branch,"esr_mohm")*1e-3
        esl = num(branch,"loop_nh")*1e-9
        caps.append((c, esr, esl))
        resonances[ref] = 1 / (math.tau * math.sqrt(c*esl))

    def magnitude(hz):
        w = math.tau * hz
        adm = 1/complex(r, w*l)
        for c, esr, esl in caps:
            adm += 1/complex(esr, w*esl-1/(w*c))
        value = 1000/abs(adm)
        require(math.isfinite(value) and value > 0, "频点阻抗超出数值范围")
        return value

    decades = math.log10(f1)-math.log10(f0)
    require(decades <= 15, "扫频范围过宽，请分段")
    n = max(2, math.ceil(256*decades))
    grid = {f0, f1, *(f for f in resonances.values() if f0 < f < f1)}
    grid.update(f0 * 10**(decades*i/n) for i in range(1,n))
    points = [(f,magnitude(f)) for f in sorted(grid)]
    peak_hz, peak = max(points, key=lambda p:p[1])
    peaks = [dict(hz=f, mohm=z) for i,(f,z) in enumerate(points)
             if 0<i<len(points)-1 and points[i-1][1]<z>=points[i+1][1]]
    return dict(source=source, start_hz=f0, stop_hz=f1, samples=len(points), target_mohm=target,
                max_sample_hz=peak_hz, max_sample_mohm=peak, sampled_margin_mohm=target-peak,
                local_peaks=peaks, branch_resonance_hz=resonances,
                limitations="集总单端口采样，可能漏掉窄峰。未建模稳压环路、共享安装电感、平面传播及封装耦合。")


MODELS = {"impedance": impedance, "dc": dc, "transient": transient, "skew": skew, "pdn": pdn}


def evaluate(data):
    fields(data, "", " ".join(MODELS))
    require(data, "至少提供一组估算")
    output = {"unknown_count": 0, "results": {}}
    for group, cases in data.items():
        require(isinstance(cases, list) and cases, f"{group} 应为非空数组")
        records = []
        for i, case in enumerate(cases):
            result = {"index": i}
            try:
                require(isinstance(case, dict), "估算项目须为 JSON 对象")
                require("name" in case, "缺少参数 name")
                result["name"] = label(case)
                estimates = MODELS[group](case)
                json.dumps(estimates, allow_nan=False)
                result.update(status="estimate", **estimates)
            except (ValueError, ArithmeticError) as e:
                result.update(status="unknown", reason=str(e))
                output["unknown_count"] += 1
            records.append(result)
        output["results"][group] = records
    return output


def unique_fields(items):
    record = {}
    for key, value in items:
        require(key not in record, f"重复参数 {key}")
        record[key] = value
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    path = parser.parse_args().input
    try:
        raw = sys.stdin.buffer.read() if str(path) == "-" else path.read_bytes()
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_fields)
        output = evaluate(data)
        code = 1 if output["unknown_count"] else 0
    except (OSError, ValueError) as e:
        output = {"error": str(e)}
        code = 2
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(output, indent=2, ensure_ascii=False, allow_nan=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
