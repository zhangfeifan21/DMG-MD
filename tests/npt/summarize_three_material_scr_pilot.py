#!/usr/bin/env python3
"""Summarize dispatch, stream identity and resource sensitivity; pilots only."""

import argparse
from collections import Counter
import json
import math
import re
from pathlib import Path
from statistics import fmean

from three_material_scr_pilot import MANIFEST, REFERENCE_SHA, candidate_evidence, digest, groups, read_thermo
from three_material_scr_equilibration import equilibration
from three_material_scr_pairs import summarize_pairs


def read_pilot(path, material, group):
    rec = json.loads((path / "pilot.json").read_text())
    trace = path / "thermo.out"
    if (rec["stage"] != "pilot" or rec["material"] != material or rec["group"] != group
            or rec["valid"] is not True or rec["exit_code"] != 0 or digest(trace) != rec["thermo_sha256"]
            or digest(path / "run.in") != rec["run_in_sha256"]
            or rec["engine"] != groups()[group][0] or len(rec["devices"]) != groups()[group][2]):
        raise ValueError(f"invalid pilot evidence in {path}")
    log = (path / "run.log").read_text()
    engine, _, _, backend, mode = groups()[group]
    if engine == "gpumd":
        seed = re.findall(r"^GPUMD_ENSEMBLE_SEED (\d+)$", log, re.M)
        seconds = re.findall(r"Time used for this run = (\S+) second\.", log)
        if (seed != [str(rec["ensemble_seed"])] or rec["binary_sha256"] != REFERENCE_SHA
                or len(seconds) != 1 or float(seconds[0]) != rec["integration_seconds"]):
            raise ValueError(f"reference seed, timing or release binary mismatch in {path}")
    else:
        domain, seconds = candidate_evidence(log, rec["devices"], backend, mode, rec["steps"])
        if (domain != rec["dispatch"] or seconds != rec["integration_seconds"]
                or rec["ensemble_seed"] != rec["requested_seed"]):
            raise ValueError(f"candidate dispatch, timing or seed mismatch in {path}")
    if group.startswith("nvt-") and digest(path / "model.xyz") != rec["fixed_volume"]["model_sha256"]:
        raise ValueError(f"fixed volume model changed in {path}")
    atoms, samples = read_thermo(trace, ((rec["steps"], rec["stride"]),), rec["dt_fs"])
    if atoms != rec["atoms"] or len(samples) != rec["samples"]:
        raise ValueError(f"incomplete pilot in {path}")
    return rec, samples


def nvt_response(boxes):
    # Use three-point OLS and the two adjacent secants in GPa / A^3.
    v = [box["volume_A3"] for box in boxes]
    p = [box["mean_pressure_GPa"] for box in boxes]
    if not v[0] < v[1] < v[2]:
        raise ValueError("fixed-volume points are not ordered")
    vm, pm = fmean(v), fmean(p)
    slope = math.fsum((x-vm)*(y-pm) for x, y in zip(v, p)) / math.fsum((x-vm)**2 for x in v)
    slopes = [slope, (p[1]-p[0])/(v[1]-v[0]), (p[2]-p[1])/(v[2]-v[1])]
    root = vm - pm / slope if slope != 0 else None
    ok = all(s < 0 for s in slopes) and root is not None and v[0] < root < v[2] and p[0] > 0 > p[2]
    bulk = -root*slope if ok else None
    return dict(slopes_GPa_per_A3=slopes, estimated_zero_pressure_volume_A3=root,
                negative_slopes_and_bracket=ok, exploratory_bulk_GPa=bulk,
                exploratory_delta_P_GPa=min(0.1, 0.0025*bulk) if ok else None)


def budget(groups_by_material, chains, physical_ps):
    """One launch per chain, rounded up to a full base timestep for matching pairs."""
    materials = {}
    for material, groups_for_material in groups_by_material.items():
        cost = {"integration_GPU_hours": 0.0, "launch_GPU_hours": 0.0, "serial_wall_hours": 0.0}
        base_dt = MANIFEST["materials"][material]["time_step_fs"]
        whole_ps = math.ceil(physical_ps * 1000 / base_dt) * base_dt / 1000
        for row in groups_for_material.values():
            seconds = chains * (whole_ps * 1000 / row["dt_fs"]) * row["seconds_per_step"]
            overhead = chains * row["launch_seconds"]
            cost["integration_GPU_hours"] += seconds * row["ranks"] / 3600
            cost["launch_GPU_hours"] += overhead * row["ranks"] / 3600
            cost["serial_wall_hours"] += (seconds + overhead) / 3600
        materials[material] = cost
    hours = sum(v["integration_GPU_hours"] + v["launch_GPU_hours"] for v in materials.values())
    return dict(chains_per_group=chains, total_chains=chains*sum(map(len, groups_by_material.values())),
                ps_per_chain=physical_ps, materials=materials, total_GPU_hours=hours,
                ideal_four_GPU_days=hours/96,
                serial_exclusive_node_days=sum(v["serial_wall_hours"] for v in materials.values())/24)


def summarize(survey, reference):
    seen = set()
    binaries = {}
    results = {}
    consumed = Counter()
    for material in MANIFEST["materials"]:
        rows, boxes = {}, []
        for group in groups():
            fixed = group.startswith("nvt-")
            path = (reference if fixed else survey) / material / group
            rec, samples = read_pilot(path, material, group)
            if rec["ensemble_seed"] in seen:
                raise ValueError(f"repeated ensemble seed in {path}")
            seen.add(rec["ensemble_seed"])
            sha = binaries.setdefault(rec["engine"], rec["binary_sha256"])
            if sha != rec["binary_sha256"]:
                raise ValueError(f"mixed binaries in {path}")
            cards = len(rec["devices"])
            physical_ps = rec["steps"] * rec["dt_fs"] / 1000
            unit = 8 * cards * rec["integration_seconds"] / 3600 / physical_ps
            rows[group] = dict(steps=rec["steps"], dt_fs=rec["dt_fs"], ranks=cards,
                               seconds_per_step=rec["integration_seconds"]/rec["steps"],
                               launch_seconds=rec["wall_seconds"]-rec["integration_seconds"],
                               eight_chain_GPU_hours_per_ps=unit, seed=rec["ensemble_seed"])
            consumed[material] += cards * rec["wall_seconds"] / 3600
            if fixed:
                # The second half is only a transient diagnostic. No formal discard is frozen.
                tail = samples[len(samples)//2:]
                boxes.append(dict(volume_A3=rec["fixed_volume"]["target_A3"],
                                  mean_temperature_K=fmean(s.temperature_K for s in tail),
                                  mean_pressure_GPa=fmean(s.pressure_GPa for s in tail),
                                  center_record_sha256=rec["fixed_volume"]["pilot_record_sha256"]))
        center_path = reference / material / "base-gpumd"
        center, samples = read_pilot(center_path, material, "base-gpumd")
        if (center["ensemble_seed"] in seen or center["binary_sha256"] != binaries["gpumd"]
                or any(b["center_record_sha256"] != digest(center_path / "pilot.json") for b in boxes)):
            raise ValueError(f"repeated or mismatched reference pilot in {center_path}")
        seen.add(center["ensemble_seed"])
        consumed[material] += center["wall_seconds"]/3600
        results[material] = dict(groups=rows, exploratory_nvt_boxes=boxes, nvt_response=nvt_response(boxes),
                                 center_observables=equilibration(samples),
                                 eight_chain_GPU_hours_per_ps=sum(x["eight_chain_GPU_hours_per_ps"] for x in rows.values()))
    matrix = {m: row["groups"] for m, row in results.items()}
    budgets = [budget(matrix, chains, ps) for chains, ps in ((2, 3), (4, 6), (8, 12), (8, 30), (8, 60))]
    return dict(stage="pilot", formal_chains=0, planning_scenarios=budgets, observed_distinct_seeds=len(seen), binaries=binaries,
                measured_job_wall_GPU_hours=consumed, materials=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", nargs=2, type=Path, metavar=("GPUMD", "DMGMD"), action="append")
    parser.add_argument("--discard-frames", type=int, default=0)
    parser.add_argument("--block-frames", type=int, help="paired pilot bootstrap block length")
    parser.add_argument("--survey", type=Path, help="archived resource survey")
    parser.add_argument("--reference", type=Path, help="archived reference resource survey")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.pair and not (args.survey or args.reference):
        result = summarize_pairs(args.pair, args.discard_frames, args.block_frames)
    elif args.survey and args.reference and not (args.pair or args.discard_frames or args.block_frames is not None):
        result = summarize(args.survey, args.reference)
    else:
        parser.error("use --pair GPUMD DMGMD for comparisons or --survey and --reference for historical costs")
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
