#!/usr/bin/env python3
"""Qualify LAMMPS Berendsen on frozen public inputs and compile the SCR exclusions."""

import argparse
import json
import math
import os
from pathlib import Path
import re
from statistics import fmean, pstdev
import subprocess
import sys

import gpumd_npt_pilot as gp
from paired_resources import cpu_resources, gpu_telemetry, gpu_topology
import lammps_inputs
from analyze_preparation import STAGES, Sample, read_thermo, volume_drift

bench = gp.bench
MATERIALS = ("carbon", "water", "copper")
METHOD = "matched-state-berendsen-v2"
REFERENCE_TAILS = (3390, 1390, 1390)
CONFIRMATION_END = 1800
SAMPLES = 40
STRIDE = 10
TERMINAL_START = sum(10 + tail for tail in REFERENCE_TAILS)
TERMINAL_LENGTH = STAGES["berendsen"]["criteria"]["terminal_drift_steps"]
TERMINAL_STRIDE = 100
HALF_SEPARATION = SAMPLES // 2 * STRIDE
OBSERVABLES = ("T_K", "P_GPa", "V_A3")
ROOT = bench.ROOT
PREP_CRITERIA = STAGES["berendsen"]["criteria"]
DRIFT_RATE = (
    PREP_CRITERIA["relative_terminal_drift_upper_bound_inclusive"]
    / PREP_CRITERIA["terminal_drift_steps"]
)


def read(path):
    return json.loads(path.read_text())


def mean_window(window):
    if not window or any(len(row) != 3 or not all(map(math.isfinite, row)) for row in window):
        raise ValueError("missing or nonfinite T, P, V sample")
    return [fmean(column) for column in zip(*window)]


def window_statistics(window, *, terminal=False):
    count = TERMINAL_LENGTH // TERMINAL_STRIDE if terminal else SAMPLES
    stride = TERMINAL_STRIDE if terminal else STRIDE
    if len(window) != count:
        raise ValueError(f"expected {count} matched-state samples")
    t, pressure, volume = mean_window(window)
    if volume <= 0:
        raise ValueError("nonpositive mean volume")
    halves = [
        fmean(row[2] for row in half) for half in (window[: count // 2], window[count // 2 :])
    ]
    change = halves[1] - halves[0]
    # Use the preparation drift-rate budget at the separation of the two centers.
    drift_cap = volume * DRIFT_RATE * (count // 2 * stride)
    sd = pstdev(row[2] for row in window) / volume
    stats = {
        "mean": [t, pressure, volume],
        "half_mean_V_A3": halves,
        "signed_change_A3": change,
        "absolute_change_cap_A3": drift_cap,
        "relative_sd_V": sd,
        "stable": abs(t - 300) < 9
        and abs(pressure) < 0.5
        and sd < PREP_CRITERIA["relative_volume_sd_upper_bound_exclusive"]
        and abs(change) <= drift_cap,
    }

    if terminal:
        series = [Sample((i + 1) * stride, *row) for i, row in enumerate(window)]
        fitted = volume_drift(series)["relative_end_to_end_drift"]
        stats["relative_fitted_drift"] = fitted
        stats["stable"] = (
            stats["stable"]
            and fitted <= PREP_CRITERIA["relative_terminal_drift_upper_bound_inclusive"]
        )
    return stats


def freeze_windows(windows):
    if len(windows) != len(REFERENCE_TAILS):
        raise ValueError("expected three separated GPUMD calibration windows")
    stats = [window_statistics(w) for w in windows]
    limits = [max(c) - min(c) for c in zip(*(v["mean"] for v in stats))]
    return {
        "method": METHOD,
        "relative_drift_rate_per_step": DRIFT_RATE,
        "half_separation_steps": HALF_SEPARATION,
        "observables": list(OBSERVABLES),
        "valid_calibration": all(v["stable"] for v in stats) and all(v > 0 for v in limits),
        "calibration_windows": stats,
        "mean_limits": limits,
        "paired_volume_change_limit_A3": 2 * limits[2],
    }


def compare_windows(limits, reference, candidate, ref_dv, cand_dv, ref_pressure, *, terminal=False):
    ref = window_statistics(reference, terminal=terminal)
    cand = window_statistics(candidate, terminal=terminal)
    delta = [abs(a - b) for a, b in zip(ref["mean"], cand["mean"])]
    offsets = [b - a for a, b in zip(ref["half_mean_V_A3"], cand["half_mean_V_A3"])]
    change_error = abs(cand["signed_change_A3"] - ref["signed_change_A3"])
    criteria = {
        "valid_calibration": limits["valid_calibration"],
        "direction": ref_dv * cand_dv > 0 and ref_dv * ref_pressure > 0,
        "platform_differences": [d <= limit for d, limit in zip(delta, limits["mean_limits"])],
        "half_volume_offsets": [abs(x) <= limits["mean_limits"][2] for x in offsets],
        "paired_volume_change": change_error <= limits["paired_volume_change_limit_A3"],
        "reference_stable": ref["stable"],
        "candidate_stable": cand["stable"],
    }
    return {
        "passed": all(
            (
                criteria["valid_calibration"],
                criteria["direction"],
                all(criteria["platform_differences"]),
                all(criteria["half_volume_offsets"]),
                criteria["paired_volume_change"],
                ref["stable"],
                cand["stable"],
            )
        ),
        "criteria": criteria,
        "reference": ref,
        "candidate": cand,
        "absolute_differences": delta,
        "signed_half_volume_offsets_A3": offsets,
        "volume_change_difference_A3": change_error,
        "first_step_delta_V_A3": [ref_dv, cand_dv],
        "gpumd_first_pressure_GPa": ref_pressure,
    }


def frozen_inputs(inputs, material):
    bundle = inputs / material
    pairs = (line.split() for line in (gp.PUBLIC / "frozen-inputs.sha256").read_text().splitlines())
    frozen = {name: digest for digest, name in pairs}
    for name in ("manifest.json", "model.xyz", "nep.txt"):
        gp.checked_digest(bundle / name, frozen[f"{material}/{name}"])
    manifest = read(bundle / "manifest.json")
    for name in ("evidence/static-measurement.json", "evidence/static-verification.json"):
        gp.checked_digest(bundle / name, manifest["evidence_sha256"][name])
    verification = read(bundle / "evidence/static-verification.json")
    measurement = read(bundle / "evidence/static-measurement.json")
    if (
        measurement["source"]
        != {"model": manifest["model"]["sha256"], "potential": manifest["potential_sha256"]}
        or verification["holdout_measurement_sha256"]
        != manifest["evidence_sha256"]["evidence/static-measurement.json"]
    ):
        raise ValueError("static qualification belongs to another snapshot or measurement")
    if verification["numeric_status"] != "PASS" or not all(
        verification["results"]["lammps"][quantity]["pass"]
        for quantity in ("energy", "force", "virial")
    ):
        raise ValueError("failed frozen single-GPU same-snapshot qualification")
    return manifest, measurement


def reference_record(directory, material, manifest, static, tail, source_sha):
    execution = read(directory / "execution.json")
    if (
        execution["rc"] != 0
        or execution["timeout"]
        or len(set(execution["devices"])) != 4
        or execution["binary_sha256"] != static["engines"]["gpumd"]["sha256"]
        or execution["potential_sha256"] != manifest["potential_sha256"]
        or execution["model_sha256"] != source_sha
    ):
        raise ValueError(f"GPUMD continuation, executable or resources mismatch in {directory}")
    gp.checked_digest(directory / "model.xyz", source_sha)
    gp.checked_digest(directory / "restart.xyz", execution["restart_sha256"])
    gp.checked_digest(directory / "nep.txt", manifest["potential_sha256"])
    if (directory / "run.in").read_text() != reference_input(material, tail):
        raise ValueError(f"incorrect input in {directory}")
    log = (directory / "stdout.txt").read_text()
    bench.parse_timing(log, "gpumd", 4, manifest["model"]["atoms"], 10, tail, None)
    gp.check_nep(log, material)
    lines = [line.strip().removesuffix(".") for line in log.splitlines()]
    expected_records = {
        "number of GPUs = 4": 1,
        f"Time step for this run is {manifest['time_step_fs']:g} fs": 1,
        "choose the Berendsen method": 2,
        f"initial temperature is {manifest['target_K']:g} K": 2,
        f"final temperature is {manifest['target_K']:g} K": 2,
        f"isotropic pressure is {manifest['target_GPa']:g} GPa": 2,
        f"bulk modulus is {manifest['bulk_modulus_GPa']:g} GPa": 2,
        f"tau_T is {manifest['temperature_damping_steps']:g} time_step": 2,
        f"tau_p is {manifest['pressure_damping_steps']:g} time_step": 2,
    }
    for expected, count in expected_records.items():
        if lines.count(expected) != count:
            raise ValueError(f"wrong GPUMD setting in {directory}: {expected}")
    if "Initialized velocities with data in model.xyz." not in log:
        raise ValueError("GPUMD did not retain the saved velocities")
    atoms, samples = read_thermo(
        directory / "thermo.out", ((10, 1), (tail, STRIDE)), manifest["time_step_fs"]
    )
    if atoms != manifest["model"]["atoms"]:
        raise ValueError("incorrect atom count")
    return samples


def reference_input(material, tail):
    fixture = gp.FIXTURES[material]
    ctrl = gp.pressure_ensemble(fixture, "ber")
    return (
        f"potential nep.txt y\ntime_step {fixture['time_step_fs']}\n{ctrl}\n"
        f"dump_thermo 1\nrun 10\n{ctrl}\ndump_thermo {STRIDE}\ndump_restart {tail}\nrun {tail}\n"
    )


def run_reference(args):
    dest = args.output.resolve()
    dest.mkdir(parents=True, exist_ok=False)
    binary = args.binary.resolve(strict=True)
    for mat in MATERIALS:
        manifest, static = frozen_inputs(args.inputs, mat)
        identity = gp.checked_digest(binary, static["engines"]["gpumd"]["sha256"])
        bundle = (args.inputs / mat).resolve()
        source = bundle / "model.xyz"
        source_sha = manifest["model"]["sha256"]
        for idx, tail in enumerate(REFERENCE_TAILS, 1):
            d = dest / f"{mat}-cal{idx}"
            source, source_sha = reference_stage(
                d, bundle, mat, manifest, static, binary, identity, source, source_sha, tail
            )


def reference_stage(d, bundle, mat, manifest, static, binary, identity, source, source_sha, tail):
    d.mkdir()
    (d / "model.xyz").symlink_to(source)
    (d / "nep.txt").symlink_to(bundle / "nep.txt")
    (d / "run.in").write_text(reference_input(mat, tail))
    snap = bench.snapshot()
    if any(int(g["utilization.gpu"]) or int(g["memory.used"]) > 2 for g in snap["gpus"]):
        raise ValueError("GPU already in use before GPUMD reference")
    uuids = bench.resolve_devices(["0", "1", "2", "3"], snap)
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=",".join(uuids), CUDA_DEVICE_ORDER="PCI_BUS_ID")
    rc, wall, timeout = bench.execute([str(binary)], d, env, 1800, 3)
    source = d / "restart.xyz"
    record = dict(
        rc=rc,
        wall_s=wall,
        timeout=timeout,
        devices=uuids,
        binary_sha256=identity,
        model_sha256=source_sha,
        potential_sha256=manifest["potential_sha256"],
        restart_sha256=bench.sha(source) if source.is_file() else None,
    )
    bench.save(d / "execution.json", record)
    reference_record(d, mat, manifest, static, tail, source_sha)
    return source, record["restart_sha256"]


def calibration_record(reference, mat, manifest, static):
    source_sha = manifest["model"]["sha256"]
    windows, hashes, ranges = [], {}, []
    end_step = 0
    for idx, tail in enumerate(REFERENCE_TAILS, 1):
        job = reference / f"{mat}-cal{idx}"
        samples = reference_record(job, mat, manifest, static, tail, source_sha)
        end_step += 10 + tail
        ranges.append([end_step - (SAMPLES - 1) * STRIDE, end_step, STRIDE])
        windows.append([row[1:] for row in samples[-SAMPLES:]])
        hashes[job.name] = {
            name: bench.sha(job / name) for name in ("execution.json", "thermo.out", "run.in")
        }
        source_sha = read(job / "execution.json")["restart_sha256"]
    return {
        **freeze_windows(windows),
        "source_sha256": hashes,
        "global_calibration_steps": ranges,
        "model_sha256": manifest["model"]["sha256"],
    }


def freeze(args):
    result = {}
    for mat in MATERIALS:
        manifest, static = frozen_inputs(args.inputs, mat)
        result[mat] = calibration_record(args.reference, mat, manifest, static)
    with args.output.open("x") as out:
        json.dump(result, out, indent=2)
        out.write("\n")


def next_data_line(stream):
    for line in stream:
        if line.strip():
            return line.strip()
    raise ValueError("truncated LAMMPS data file")


def check_data(model, data, manifest, species):
    """Stream the converted file in ID order. Preserve every mass, coordinate and velocity."""
    n = manifest["model"]["atoms"]
    with data.open() as lmp, model.open() as xyz:
        next_data_line(lmp)
        if (
            next_data_line(lmp) != f"{n} atoms"
            or next_data_line(lmp) != f"{len(species)} atom types"
        ):
            raise ValueError("wrong LAMMPS atom or type count")
        for axis, length in zip("xyz", manifest["model"]["box_lengths_A"]):
            lo, hi, a, b = next_data_line(lmp).split()
            if float(lo) != 0 or float(hi) != length or [a, b] != [axis + "lo", axis + "hi"]:
                raise ValueError("converted cell differs from frozen orthogonal box")
        if next_data_line(lmp) != "Masses":
            raise ValueError("missing LAMMPS masses")
        for i, element in enumerate(species, 1):
            index, mass, _, name = next_data_line(lmp).split()
            if int(index) != i or name != element or float(mass) != manifest["masses_amu"][element]:
                raise ValueError("type or mass mismatch")
        for section in ("Atoms # atomic", "Velocities"):
            if next_data_line(lmp) != section:
                raise ValueError(f"missing LAMMPS {section}")
            xyz.seek(0)
            if int(xyz.readline()) != n or not xyz.readline().rstrip().endswith(
                "species:S:1:pos:R:3:mass:R:1:vel:R:3"
            ):
                raise ValueError("unexpected frozen XYZ columns")
            for gid in range(1, n + 1):
                atom = xyz.readline().split()
                line = next_data_line(lmp).split()
                if len(atom) != 8 or not line or int(line[0]) != gid:
                    raise ValueError(f"source ID mismatch at {gid}")
                if section == "Velocities":
                    expected = [float(v) * 1000 for v in atom[5:8]]
                    actual = list(map(float, line[1:]))
                else:
                    element = atom[0]
                    if (
                        int(line[1]) != species.index(element) + 1
                        or float(atom[4]) != manifest["masses_amu"][element]
                    ):
                        raise ValueError(f"atom {gid} changed type or mass")
                    expected = list(map(float, atom[1:4]))
                    actual = list(map(float, line[2:]))
                if actual != expected:
                    raise ValueError(f"{section} mismatch for ID {gid}")
        if lmp.read().strip() or xyz.read().strip():
            raise ValueError("extra atom records")


def prepare(args):
    args.output.mkdir(parents=True, exist_ok=False)
    binary = args.binary.resolve(strict=True)
    report = subprocess.check_output([str(binary), "-h"], cwd=args.output, text=True)
    (args.output / "lammps-help.txt").write_text(report)
    styles = report.split("* Fix styles", 1)[1].split("\n* ", 1)[0].split()
    required = {"nve/kk", "temp/berendsen/kk", "press/berendsen", "npt/kk", "press/langevin"}
    if (
        not required <= set(styles)
        or "press/berendsen/kk" in styles
        or any("scr" in s.lower() for s in styles)
        or "matpl/nep/kk" not in report.split()
        or "KOKKOS package precision: double" not in report
        or "KOKKOS package API: CUDA" not in report
    ):
        raise ValueError("unexpected installed LAMMPS styles or KOKKOS backend")
    for mat in MATERIALS:
        bundle = (args.inputs / mat).resolve()
        manifest, static = frozen_inputs(args.inputs, mat)
        binary_sha = gp.checked_digest(binary, static["engines"]["lammps"]["sha256"])
        replay = bundle / "replay/lammps"
        data = replay / "data.lmp"
        species = lammps_inputs.lammps_elements(
            (replay / "nep.txt").read_text(), list(manifest["masses_amu"])
        )
        check_data(bundle / "model.xyz", data, manifest, species)
        conv = read(replay / "conversion.json")
        gp.checked_digest(replay / "nep.txt", conv["lammps_sha256"])
        if (
            conv != static["lammps_conversion"]
            or conv["transform"] is not None
            or conv["source_sha256"] != manifest["potential_sha256"]
        ):
            raise ValueError("MatPL conversion differs from qualified static measurement")
        record = dict(
            binary_sha256=binary_sha,
            model_sha256=manifest["model"]["sha256"],
            data_sha256=bench.sha(data),
            conversion=conv,
            static_sha256=manifest["evidence_sha256"]["evidence/static-verification.json"],
            help_sha256=bench.sha(args.output / "lammps-help.txt"),
        )
        bench.save(args.output / f"{mat}.json", record)


def job_script(manifest, potential, conversion, ranks, full, end_step=CONFIRMATION_END):
    dt = manifest["time_step_fs"]
    bulk = manifest["bulk_modulus_GPa"] * 10000
    fixes = [
        "fix thermostat all temp/berendsen/kk 300 300 %.12g" % (40 * dt / 1000),
        "fix barostat all press/berendsen iso 0 0 %.12g modulus %.12g" % (1000 * dt / 1000, bulk),
        "compute_modify thermo_temp extra/dof 0",
        "compute_modify thermostat_temp extra/dof 0",
        "compute_modify barostat_temp extra/dof 0",
        "thermo_modify format float %.17g",
        "info fixes",
    ]
    # Separate short diagnostic. The first adjacent interval measures marker overhead.
    if not full:
        mark = "all print 1 '$(step) $(cpu:%.16g)' file {}.dat screen no"
        fixes[1:1] = [
            "fix timer_control " + mark.format("control"),
            "fix timer_start " + mark.format("before"),
        ]
        fixes.insert(4, "fix timer_stop " + mark.format("after"))
    if any(any(counts) for counts in conversion["initial_face_counts"].values()):
        raise ValueError("this frozen material needs explicit initial-face IDs")
    script = lammps_inputs.input_file(
        potential,
        dt,
        end_step - 10 if full else 3,
        warmup=10 if full else 2,
        active_species=list(manifest["masses_amu"]),
        geometry="gpumd_5_9_1",
        y_ranks=ranks,
        integration_fixes=tuple(fixes),
        thermo_fields="step atoms temp press vol ke",
        thermo_intervals=(1, 10 if full else 1),
    )
    return "echo screen\n" + script


def read_lammps_thermo(log, atoms, full, end_step=CONFIRMATION_END):
    segments = re.findall(
        r"^\s*Step\s+Atoms\s+Temp\s+Press\s+Volume\s+KinEng\s*\n(.*?)^Loop time of",
        log,
        re.M | re.S,
    )
    if len(segments) != 2:
        raise ValueError("expected two LAMMPS thermo sections")
    schedules = [range(11), range(10, end_step + 1, STRIDE)] if full else [range(3), range(2, 6)]
    result = {}
    for segment, steps in zip(segments, schedules):
        observed = []
        for line in segment.splitlines():
            fields = line.split()
            if not fields or not fields[0].isdigit():
                continue
            if len(fields) != 6 or int(fields[1]) != atoms:
                raise ValueError("unexpected LAMMPS thermo record")
            step = int(fields[0])
            t, p, v, ke = map(float, fields[2:])
            if not all(map(math.isfinite, (t, p, v))) or t <= 0 or v <= 0:
                raise ValueError("nonphysical LAMMPS thermo value")
            # metal units in this LAMMPS release: eV, K, 3N active degrees of freedom.
            if not math.isclose(2 * ke, 3 * atoms * 8.617343e-5 * t, rel_tol=1e-12):
                raise ValueError(
                    "temperature and kinetic energy do not reproduce 3N degrees of freedom"
                )
            observed.append(step)
            # The run boundary is printed twice around the second setup.
            if step not in result:
                result[step] = (t, p / 10000, v)
        if observed != list(steps):
            raise ValueError(
                f"incomplete LAMMPS thermo schedule: {observed[:3]} ... {observed[-3:]}"
            )
    return result


def timers(directory):
    def samples(name):
        rows = [
            line.split()
            for line in (directory / (name + ".dat")).read_text().splitlines()
            if line and not line.startswith("#")
        ]
        # Omit setup values and the step repeated on entry to the second run.
        values = [(int(k), float(v)) for k, v in rows]
        if not set(range(1, 6)) <= {k for k, _ in values}:
            raise ValueError(f"incomplete {name} wall-clock observations")
        return [next(v for k, v in values if k == i) for i in range(1, 6)]

    control, before, after = (samples(name) for name in ("control", "before", "after"))
    cost = [z - a for a, z in zip(before, after)]
    marker = [a - c for c, a in zip(control, before)]
    if not all(math.isfinite(x) and x >= 0 for x in cost + marker) or not any(cost):
        raise ValueError("invalid rank-0 host barostat clock observations")
    return {
        "rank0_bracket_s": cost,
        "adjacent_marker_s": marker,
        "mean_bracket_s": fmean(cost),
        "mean_adjacent_marker_s": fmean(marker),
    }


def verify_ranks(directory, log, cpu, uuids):
    bindings = [
        bench.fields(line) for line in log.splitlines() if line.startswith("LAMMPS_GPU_BIND ")
    ]
    pid_by_uuid = {}
    if len(bindings) != len(uuids) or {int(b["rank"]) for b in bindings} != set(range(len(uuids))):
        raise ValueError("wrong MPI rank count")
    for b in bindings:
        rank = int(b["rank"])
        (core,) = cpu["by_gpu"][rank]
        if (
            b["cuda_uuid"] != uuids[rank]
            or int(b["local_rank"]) != rank
            or set(map(int, b["cpus"].split(","))) != set(core["cpus"])
            or b["numa"] != str(core["numa"])
        ):
            raise ValueError(f"rank placement differs from the CPU/GPU plan: {b}")
        pid_by_uuid[b["cuda_uuid"]] = int(b["pid"])
    if len(pid_by_uuid) != len(uuids) or len(set(pid_by_uuid.values())) != len(uuids):
        raise ValueError("duplicate or missing MPI rank/GPU identity")
    seen = set()
    with (directory / "telemetry.jsonl").open() as stream:
        for line in stream:
            for gpu in json.loads(line)["gpus"]:
                for p in gpu["processes"]:
                    if pid_by_uuid.get(gpu["uuid"]) != p["pid"]:
                        raise ValueError(f"unexpected live GPU process {p}")
                    if int(p["memory"].split()[0]) > 0:
                        seen.add(gpu["uuid"])
    if seen != set(uuids):
        raise ValueError("missing live MatPL GPU allocation for a rank")
    return bindings


def candidate(args, terminal_reference=None):
    d = args.output.resolve()
    d.mkdir(parents=True, exist_ok=False)
    result = dict(status="INVALID", material=args.material, ranks=args.ranks, full=args.full)
    try:
        run_lammps(args, d, result, terminal_reference)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        result["error"] = str(error)
    bench.save(d / "result.json", result)
    if result["status"] == "INVALID":
        raise ValueError(result["error"])


def run_lammps(args, d, result, terminal_reference=None):
    mat, ranks, full = args.material, args.ranks, args.full
    end_step = (
        TERMINAL_START + TERMINAL_LENGTH if terminal_reference is not None else CONFIRMATION_END
    )
    if full and ranks != 4:
        raise ValueError("the registered full physical pilot uses P4")
    limits = read(args.freeze)[mat]
    if limits.get("method") != METHOD:
        raise ValueError("expected a matched-state GPUMD registration")
    result["freeze_sha256"] = bench.sha(args.freeze)
    manifest, static = frozen_inputs(args.inputs, mat)
    prep = read(args.prepared / f"{mat}.json")
    if (
        limits["model_sha256"] != manifest["model"]["sha256"]
        or prep["model_sha256"] != limits["model_sha256"]
    ):
        raise ValueError("frozen registration and prepared inputs disagree")
    binary = args.binary.resolve(strict=True)
    result["binary_sha256"] = gp.checked_digest(binary, static["engines"]["lammps"]["sha256"])
    replay = (args.inputs / mat / "replay/lammps").resolve()
    for name in ("data.lmp", "nep.txt"):
        (d / name).symlink_to(replay / name)
    result["data_sha256"] = gp.checked_digest(d / "data.lmp", prep["data_sha256"])
    result["source_model_sha256"] = manifest["model"]["sha256"]
    result["potential"] = prep["conversion"]
    gp.checked_digest(d / "nep.txt", result["potential"]["lammps_sha256"])
    (d / "in.lmp").write_text(
        job_script(
            manifest, (d / "nep.txt").read_text(), result["potential"], ranks, full, end_step
        )
    )
    before = bench.snapshot()
    if any(int(g["memory.used"]) or int(g["utilization.gpu"]) for g in before["gpus"]):
        raise ValueError("GPU already in use before LAMMPS pilot")
    indices = list(range(ranks))
    uuids = bench.resolve_devices(list(map(str, indices)), before)
    gpu_map = {g["uuid"]: int(g["index"]) for g in before["gpus"]}
    topology = gpu_topology()
    cpu = cpu_resources(indices, ranks, topology)
    masks = [",".join(map(str, cpu["by_gpu"][i][0]["cpus"])) for i in indices]
    cmd = [
        "mpirun",
        "--bind-to",
        "none",
        "-n",
        str(ranks),
        sys.executable,
        str(ROOT / "tests/lammps_reference/launch_rank.py"),
        "--binary",
        str(binary),
        "--rank-cpus",
        ";".join(masks),
    ]
    env = dict(os.environ, LAMMPS_RANK_GPU_UUIDS=",".join(uuids), OMP_NUM_THREADS="1")
    result.update(devices=uuids, command=cmd, cores=cpu["by_gpu"], atoms=manifest["model"]["atoms"])
    rc, wall, timeout = bench.execute(
        cmd, d, env, 7200, 2 if full else 0.35, sample_gpu=lambda pid: gpu_telemetry(gpu_map)
    )
    result.update(returncode=rc, wall_s=wall, timed_out=timeout)
    if rc or timeout:
        raise ValueError("LAMMPS failed; see stdout.txt and stderr.txt")
    audit_outputs(d, mat, manifest, static, limits, args.reference, result, terminal_reference)


def audit_outputs(d, mat, manifest, static, limits, reference_dir, result, terminal_reference=None):
    end_step = (
        TERMINAL_START + TERMINAL_LENGTH if terminal_reference is not None else CONFIRMATION_END
    )
    ranks, full, uuids = result["ranks"], result["full"], result["devices"]
    cpu = {"by_gpu": {int(i): cores for i, cores in result["cores"].items()}}
    log = (d / "stdout.txt").read_text()
    atoms = manifest["model"]["atoms"]
    bench.parse_timing(
        log,
        "lammps",
        ranks,
        atoms,
        10 if full else 2,
        end_step - 10 if full else 3,
        None,
        uuids,
    )
    lammps_inputs.verify_geometry(log, "gpumd_5_9_1")
    result["loop_times_s"] = [float(v) for v in re.findall(r"Loop time of (\S+) on", log)]
    result["bindings"] = verify_ranks(d, log, cpu, uuids)
    result["versions"] = bench.reported_versions("lammps", log)
    for name, style in (
        ("integration", "nve/kk"),
        ("thermostat", "temp/berendsen/kk"),
        ("barostat", "press/berendsen"),
    ):
        if not re.search(
            r"^Fix\[\s*\d+\]:\s+" + name + r",\s+style = " + style + r",\s+group = all$", log, re.M
        ):
            raise ValueError(f"missing live {name} style {style}")
    elements = lammps_inputs.lammps_elements(
        (d / "nep.txt").read_text(), list(manifest["masses_amu"])
    )
    pair = "pair_coeff * * " + " ".join(elements)
    if pair not in log.splitlines() or f"1 by {ranks} by 1 MPI processor grid" not in log:
        raise ValueError("wrong element map or MPI grid")
    rows = read_lammps_thermo(log, atoms, full, end_step)
    if full:
        samples = reference_record(
            reference_dir / f"{mat}-cal1",
            mat,
            manifest,
            static,
            REFERENCE_TAILS[0],
            manifest["model"]["sha256"],
        )
        steps = range(CONFIRMATION_END - (SAMPLES - 1) * STRIDE, CONFIRMATION_END + 1, STRIDE)
        reference = [sample[1:] for sample in samples if sample.step in steps]
        if terminal_reference is not None:
            last = reference_dir / f"{mat}-cal{len(REFERENCE_TAILS)}"
            gp.checked_digest(
                last / "execution.json", limits["source_sha256"][last.name]["execution.json"]
            )
            extended = reference_record(
                terminal_reference,
                mat,
                manifest,
                static,
                TERMINAL_LENGTH - 10,
                read(last / "execution.json")["restart_sha256"],
            )
            reference = [sample[1:] for sample in extended if sample.step % TERMINAL_STRIDE == 0]
            steps = range(TERMINAL_START + TERMINAL_STRIDE, end_step + 1, TERMINAL_STRIDE)
        start_volume = manifest["model"]["volume_A3"]
        result["physical"] = compare_windows(
            limits,
            reference,
            [rows[i] for i in steps],
            samples[0].volume_A3 - start_volume,
            rows[1][2] - start_volume,
            samples[0].pressure_GPa,
            terminal=terminal_reference is not None,
        )
    else:
        result["host_barostat"] = timers(d)
    result["status"] = "VALID_RUN"


def paired_timing_status(comparison):
    """An unqualified GPUMD reference leaves the LAMMPS decision open."""
    criteria = comparison["criteria"]
    if not criteria["valid_calibration"]:
        return "INCONCLUSIVE", "GPUMD calibration did not qualify the comparison window."
    if not criteria["reference_stable"]:
        return "INCONCLUSIVE", "The GPUMD confirmation window failed the absolute plateau screen."
    if comparison["passed"]:
        return "ELIGIBLE_FOR_PAIRED_TIMING", "Physical pilot passed."
    return "NOT_APPLICABLE", "The reference qualified and the registered P4 comparison failed."


def terminal_status(short, long):
    criteria = short["criteria"]
    if not (
        criteria["valid_calibration"]
        and criteria["direction"]
        and all(criteria["platform_differences"])
        and all(criteria["half_volume_offsets"])
        and criteria["paired_volume_change"]
    ):
        return "INCONCLUSIVE", "The short comparison had an unresolved paired discrepancy."
    status, reason = paired_timing_status(long)
    if long["passed"]:
        reason = "Short paired checks and the 5000-step terminal confirmation passed."
    return status, reason


def run_terminal(args):
    """Take one disjoint 5000-step confirmation for an unstable short reference."""
    root = args.output.resolve()
    root.mkdir(exist_ok=True, parents=True)
    for mat in MATERIALS:
        manifest, static = frozen_inputs(args.inputs, mat)
        limits = calibration_record(args.reference, mat, manifest, static)
        if limits != read(args.freeze)[mat]:
            raise ValueError("terminal check requires the original matched-state limits")
        samples = reference_record(
            args.reference / f"{mat}-cal1",
            mat,
            manifest,
            static,
            REFERENCE_TAILS[0],
            manifest["model"]["sha256"],
        )
        short = [
            s[1:]
            for s in samples
            if CONFIRMATION_END - SAMPLES * STRIDE < s.step <= CONFIRMATION_END
        ]
        if not limits["valid_calibration"] or window_statistics(short)["stable"]:
            continue
        last = args.reference / f"{mat}-cal{len(REFERENCE_TAILS)}"
        source_sha = read(last / "execution.json")["restart_sha256"]
        binary = args.gpumd_bin.resolve(strict=True)
        identity = gp.checked_digest(binary, static["engines"]["gpumd"]["sha256"])
        gp_dir = root / f"{mat}-reference"
        if (gp_dir / "execution.json").is_file():
            reference_record(gp_dir, mat, manifest, static, TERMINAL_LENGTH - 10, source_sha)
        else:
            reference_stage(
                gp_dir,
                (args.inputs / mat).resolve(),
                mat,
                manifest,
                static,
                binary,
                identity,
                (last / "restart.xyz").resolve(),
                source_sha,
                TERMINAL_LENGTH - 10,
            )
        job = argparse.Namespace(**vars(args))
        job.material, job.ranks, job.full, job.output = mat, 4, True, root / f"{mat}-p4"
        if (job.output / "result.json").is_file():
            prep = read(args.prepared / f"{mat}.json")
            replay_job(args, job.output, mat, 4, True, manifest, static, limits, prep, gp_dir)
        else:
            candidate(job, terminal_reference=gp_dir)


def replay_job(
    args, directory, mat, ranks, full, manifest, static, limits, prep, terminal_reference=None
):
    end_step = (
        TERMINAL_START + TERMINAL_LENGTH if terminal_reference is not None else CONFIRMATION_END
    )
    result = read(directory / "result.json")
    if (
        result["material"] != mat
        or result["ranks"] != ranks
        or result["full"] != full
        or result["freeze_sha256"] != bench.sha(args.freeze)
        or result["status"] != "VALID_RUN"
        or result["binary_sha256"] != static["engines"]["lammps"]["sha256"]
        or result["potential"] != prep["conversion"]
        or result["data_sha256"] != prep["data_sha256"]
        or result["source_model_sha256"] != manifest["model"]["sha256"]
        or result["returncode"] != 0
        or result["timed_out"]
    ):
        raise ValueError(f"invalid or misplaced job: {directory}")
    expected = job_script(
        manifest, (directory / "nep.txt").read_text(), prep["conversion"], ranks, full, end_step
    )
    if (directory / "in.lmp").read_text() != expected:
        raise ValueError(f"job input differs from frozen controls: {directory}")
    gp.checked_digest(directory / "nep.txt", prep["conversion"]["lammps_sha256"])
    gp.checked_digest(directory / "data.lmp", prep["data_sha256"])
    prior = dict(result)
    audit_outputs(
        directory, mat, manifest, static, limits, args.reference, result, terminal_reference
    )
    if prior != result:
        raise ValueError(f"raw evidence disagrees with job record: {directory}")
    return result


def summarize(args):
    """Re-evaluate the raw stdout, GPU processes, thermostat series and timer stamps."""
    digest = bench.sha(args.freeze)
    limits = read(args.freeze)
    cells = []
    physical = {}
    for mat in MATERIALS:
        manifest, static = frozen_inputs(args.inputs, mat)
        prep = read(args.prepared / f"{mat}.json")
        gp.checked_digest(args.prepared / "lammps-help.txt", prep["help_sha256"])
        if calibration_record(args.reference, mat, manifest, static) != limits[mat]:
            raise ValueError("GPUMD calibration differs from frozen limits")
        jobs = {}
        for name in ("p1", "p2", "p4", "p4-physical"):
            directory = args.jobs / f"{mat}-{name}"
            result = replay_job(
                args,
                directory,
                mat,
                int(name[1]),
                name.endswith("-physical"),
                manifest,
                static,
                limits[mat],
                prep,
            )
            jobs[name] = result
        comparison = jobs["p4-physical"]["physical"]
        physical[mat] = {
            "evidence": f"{mat}-p4-physical",
            "gpumd_reference": f"{mat}-cal1",
            "confirmation_steps": [1410, CONFIRMATION_END, STRIDE],
            "gpumd_binary_sha256": static["engines"]["gpumd"]["sha256"],
            "static_verification_sha256": prep["static_sha256"],
            "data_sha256": prep["data_sha256"],
            "limits": limits[mat],
            "comparison": comparison,
        }
        status, reason = paired_timing_status(comparison)
        terminal_evidence = None
        final_comparison = comparison
        if (
            args.terminal
            and comparison["criteria"]["valid_calibration"]
            and not comparison["criteria"]["reference_stable"]
        ):
            path = args.terminal / f"{mat}-p4"
            gp_dir = args.terminal / f"{mat}-reference"
            ext = replay_job(args, path, mat, 4, True, manifest, static, limits[mat], prep, gp_dir)
            terminal_evidence = os.path.relpath(path, args.output.parent)
            physical[mat]["terminal_confirmation"] = {
                "evidence": terminal_evidence,
                "gpumd_reference": os.path.relpath(gp_dir, args.output.parent),
                "confirmation_steps": [
                    TERMINAL_START + TERMINAL_STRIDE,
                    TERMINAL_START + TERMINAL_LENGTH,
                    TERMINAL_STRIDE,
                ],
                "comparison": ext["physical"],
            }
            final_comparison = ext["physical"]
            status, reason = terminal_status(comparison, final_comparison)
        physical[mat]["final_status"] = status
        for ranks in (1, 2, 4):
            job = jobs[f"p{ranks}"]
            cells.append(
                {
                    "material": mat,
                    "ensemble": "SCR",
                    "ranks": ranks,
                    "status": "NOT_APPLICABLE",
                    "reason": "No SCR in this LAMMPS build; npt/kk is Nose-Hoover, press/langevin is Langevin.",
                    "help_sha256": prep["help_sha256"],
                    "binary_sha256": prep["binary_sha256"],
                    "exit_code": None,
                    "ratio": None,
                }
            )
            cells.append(
                {
                    "material": mat,
                    "ensemble": "Berendsen",
                    "ranks": ranks,
                    "status": status,
                    "reason": reason,
                    "physical_evidence": f"{mat}-p4-physical",
                    "terminal_evidence": terminal_evidence,
                    "criteria": final_comparison["criteria"],
                    "short_window_criteria": comparison["criteria"] if terminal_evidence else None,
                    "binding_evidence": f"{mat}-p{ranks}",
                    "rank_bindings": job["bindings"],
                    "host_barostat": job["host_barostat"],
                    "exit_code": job["returncode"],
                    "ratio": None,
                    "versions": job["versions"],
                    "binary_sha256": job["binary_sha256"],
                    "snapshot_sha256": job["source_model_sha256"],
                    "potential": job["potential"],
                    "dt_fs": manifest["time_step_fs"],
                    "atoms": job["atoms"],
                }
            )
    roots = {
        name: os.path.relpath(getattr(args, name), args.output.parent)
        for name in ("inputs", "reference", "prepared", "jobs", "freeze")
    }
    if args.terminal:
        roots["terminal"] = os.path.relpath(args.terminal, args.output.parent)
    overlay_dir = ROOT / "third_party/lammps-matpl-overlay"
    overlay = read(overlay_dir / "manifest.json")
    bench.save(
        args.output,
        {
            "method": METHOD,
            "registration_sha256": digest,
            "evidence_paths": roots,
            "reference_overlay": {
                "lammps_commit": overlay["lammps_commit"],
                "matpl_commit": overlay["matpl_commit"],
                "geometry_patch_sha256": bench.sha(overlay_dir / "gpumd-5.9.1-geometry.patch"),
            },
            "physical": physical,
            "cells": cells,
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name, func in (
        ("reference", run_reference),
        ("prepare", prepare),
        ("freeze", freeze),
        ("candidate", candidate),
        ("summarize", summarize),
        ("terminal", run_terminal),
    ):
        cmd = sub.add_parser(name)
        cmd.set_defaults(func=func)
        cmd.add_argument("--inputs", type=Path, required=True)
        cmd.add_argument("--output", type=Path, required=True)
        if name in ("reference", "prepare", "candidate", "terminal"):
            cmd.add_argument("--binary", type=Path, required=True)
        if name in ("freeze", "candidate", "summarize", "terminal"):
            cmd.add_argument("--reference", type=Path, required=True)
        if name == "candidate":
            cmd.add_argument("--material", choices=MATERIALS, required=True)
            cmd.add_argument("--ranks", type=int, choices=(1, 2, 4), required=True)
            cmd.add_argument("--full", action="store_true")
        if name == "terminal":
            cmd.add_argument("--gpumd-bin", type=Path, required=True)
        if name == "summarize":
            cmd.add_argument("--terminal", type=Path)
            cmd.add_argument("--jobs", type=Path, required=True)
        if name in ("candidate", "summarize", "terminal"):
            cmd.add_argument("--prepared", type=Path, required=True)
            cmd.add_argument("--freeze", type=Path, required=True)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
