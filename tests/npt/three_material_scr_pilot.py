#!/usr/bin/env python3
"""Run a GPUMD pilot or replay its recorded SCR seed in DMG-MD (ticket 09)."""

import argparse
import hashlib
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "public_inputs"))
from analyze_preparation import read_thermo
from analyze_preparation import MANIFEST
from three_material_scr_equilibration import equilibration
from three_material_scr_design import groups, l20_plan_c

from three_material_scr_evidence import (REFERENCE_SHA, candidate_evidence, digest, fields,
                                         observed_reference_seed, verified_scr, expected_axis, REP_ATOMS)


def reference_command(binary, job, nvt):
    if digest(binary) != REFERENCE_SHA:
        raise ValueError("seed observation requires the pinned L20 GPUMD 5.9.1 binary")
    symbol = "Ensemble_BDP" if nvt else "Ensemble_NPT_SCR"
    script = job / "observe-seed.gdb"
    script.write_text(
        "set pagination off\nset disable-randomization off\n"
        f"break *'{symbol}::initialize_rng()'+16\ncommands\nsilent\n"
        'printf "GPUMD_ENSEMBLE_SEED %u\\n", (unsigned int)$eax\n'
        "continue\nend\nrun\nquit $_exitcode\n"
    )
    return ["cuda-gdb", "--batch", "-nx", "-x", str(script), "--args", str(binary)]


def nvt_model(pilot, bundle, job, ratio):
    """Use an independent GPUMD SCR pilot to center exploratory fixed-volume runs."""
    record = json.loads((pilot / "pilot.json").read_text())
    manifest = json.loads((bundle / "manifest.json").read_text())
    trajectory = pilot / "thermo.out"
    if (record.get("stage") != "pilot" or record.get("valid") is not True
            or record.get("group") not in ("base-gpumd", "half-gpumd")
            or record.get("material") != manifest["material"]
            or record.get("binary_sha256") != REFERENCE_SHA
            or record["frozen_inputs"]["model.xyz"] != manifest["model"]["sha256"]
            or digest(trajectory) != record["thermo_sha256"]):
        raise ValueError("fixed-volume center requires a verified GPUMD SCR pilot on this snapshot")
    n, series = read_thermo(trajectory, ((record["steps"], record["stride"]),), record["dt_fs"])
    if n != manifest["model"]["atoms"]:
        raise ValueError("center trajectory atom count mismatch")
    decisions = equilibration(series)
    discard = max(d["discarded_samples"] for d in decisions.values())
    retained = series[discard:]
    center = math.fsum(s.volume_A3 for s in retained) / len(retained)
    target = ratio * center
    factor = (target / manifest["model"]["volume_A3"]) ** (1 / 3)
    with (bundle / "model.xyz").open() as src, (job / "model.xyz").open("x") as dest:
        count = int(src.readline())
        header = src.readline()
        lattice = re.search(r'Lattice="([^"]+)"', header)
        if (count != n or not lattice
                or "Properties=species:S:1:pos:R:3:mass:R:1:vel:R:3" not in header):
            raise ValueError("unexpected frozen snapshot layout")
        box = " ".join(format(float(v) * factor, ".17g") for v in lattice[1].split())
        dest.write(str(n) + "\n" + header[:lattice.start(1)] + box + header[lattice.end(1):])
        for _ in range(n):
            species, x, y, z, mass, vx, vy, vz = src.readline().split()
            xyz = " ".join(format(float(v) * factor, ".17g") for v in (x, y, z))
            dest.write(f"{species} {xyz} {mass} {vx} {vy} {vz}\n")
        if src.read().strip():
            raise ValueError("unexpected extra atoms in frozen snapshot")
    return dict(ratio=ratio, center_A3=center, target_A3=target, pilot_record_sha256=digest(pilot / "pilot.json"),
                pilot_thermo_sha256=record["thermo_sha256"], discard_samples=discard, cutoffs=decisions,
                model_sha256=digest(job / "model.xyz"))


def run(args):
    engine, grid, ranks, backend, mode = groups()[args.group]
    nvt = args.group.startswith("nvt-")
    if nvt != (args.center_pilot is not None):
        raise ValueError("NVT groups require a measured SCR center pilot")
    devices = args.devices.split(",")
    if len(devices) != ranks or len(set(devices)) != ranks or any(not d.startswith("GPU-") for d in devices):
        raise ValueError("one distinct NVIDIA GPU UUID per rank is required")
    if engine == "dmgmd" and args.reference_job is None:
        raise ValueError("DMG-MD requires a completed same-step GPUMD reference job")
    if engine == "gpumd" and (args.seed is not None or args.reference_job is not None):
        raise ValueError("GPUMD records its own ensemble seed")
    if args.base_steps <= 0 or args.base_stride <= 0 or args.base_steps % args.base_stride:
        raise ValueError("positive complete output intervals are required")
    scale = 1 if grid == "base" else 2
    steps, stride = args.base_steps * scale, args.base_stride * scale
    registered = MANIFEST["materials"][args.material]
    dt = registered["time_step_fs"] / scale
    job = args.output.resolve()
    registration = None
    registration_sha256 = None
    if getattr(args, "formal_registration", None) is not None:
        raw = args.formal_registration.read_bytes()
        registration = json.loads(raw)
        registration_sha256 = hashlib.sha256(raw).hexdigest()
        if registration.get("sampling_authorized") is not True:
            raise ValueError("formal sampling has not been authorized in this registration")
        plan = l20_plan_c(args.material, registration["protocol"])
        if (registration["stage"] != "formal" or args.group not in plan["groups"]
                or args.material not in registration["materials"]):
            raise ValueError("run outside registered formal SCR configurations")
        excluded = registration["pilot_seeds"]
        if not isinstance(excluded, list) or any(type(s) is not int or not 0 <= s < 2**32 for s in excluded):
            raise ValueError("formal registration requires the excluded pilot seeds")
        config = registration["materials"][args.material]
        if (args.base_steps, args.base_stride) != (config["base_steps"], config["base_stride"]):
            raise ValueError("formal run length or stride differs from registration")
    reference = None
    seed = None
    if engine == "dmgmd":
        if args.inputs is not None or args.snapshot is not None:
            raise ValueError("paired candidate inputs come from its GPUMD reference job")
        bundle = args.reference_job.resolve(strict=True)
        reference, _ = verified_scr(bundle, args.material, f"{grid}-gpumd", registration_sha256)
        seed = reference["ensemble_seed"]
        if registration is not None and seed in registration["pilot_seeds"]:
            raise ValueError("formal candidate cannot reuse an excluded pilot seed")
        if args.seed is not None and args.seed != seed:
            raise ValueError("requested seed differs from the observed GPUMD reference seed")
        if (steps, stride, dt) != (reference["steps"], reference["stride"], reference["dt_fs"]):
            raise ValueError("candidate schedule differs from its GPUMD reference")
        files = reference["frozen_inputs"].copy()
        model = bundle / "model.xyz"
        expected_atoms = reference["atoms"]
    else:
        if args.inputs is None:
            raise ValueError("GPUMD requires the frozen input bundle")
        bundle = args.inputs.resolve() / args.material
        lock = dict(reversed(line.split()) for line in
                    (HERE / "public_inputs/frozen-inputs.sha256").read_text().splitlines())
        files = {name: digest(bundle / name) for name in ("manifest.json", "model.xyz", "nep.txt")}
        if any(sha != lock[f"{args.material}/{name}"] for name, sha in files.items()):
            raise ValueError("input differs from frozen inventory")
        model = bundle / "model.xyz"
        expected_atoms = json.loads((bundle / "manifest.json").read_text())["model"]["atoms"]
        if args.snapshot is not None:
            if nvt:
                raise ValueError("a representative snapshot is supported for SCR references")
            model = args.snapshot.resolve(strict=True)
            expected_atoms = REP_ATOMS[args.material]
            with model.open() as stream:
                if int(stream.readline()) != expected_atoms or "vel:R:3" not in stream.readline():
                    raise ValueError("invalid representative snapshot atom count or velocities")
            files["model.xyz"] = digest(model)
    binary = args.binary.resolve(strict=True)
    binary_sha256 = digest(binary)
    if registration is not None and (
            files["model.xyz"] != config["model_sha256"] or files["nep.txt"] != config["potential_sha256"]
            or binary_sha256 != registration["binaries"][engine]):
        raise ValueError("formal snapshot, potential or binary differs from registration")
    job.mkdir(parents=True, exist_ok=False)
    (job / "nep.txt").symlink_to((bundle / "nep.txt").resolve())
    if nvt:
        fixed = nvt_model(args.center_pilot, bundle, job, float(args.group.split("-")[1]))
    else:
        (job / "model.xyz").symlink_to(model.resolve())
    env = {k: v for k, v in os.environ.items() if not k.startswith("DMGMD_")}
    env.update(CUDA_DEVICE_ORDER="PCI_BUS_ID", CUDA_VISIBLE_DEVICES=",".join(devices), OMP_NUM_THREADS="1")
    if engine == "gpumd":
        command = reference_command(binary, job, nvt)
    else:
        env.update(DMGMD_DOMAIN_NPT=mode, DMGMD_COMM_BACKEND=backend, DMGMD_DOMAIN_PARTITION="off",
                   DMGMD_DOMAIN_OVERLAP="off", DMGMD_ENSEMBLE_SEED=str(seed))
        command = ["mpirun", "-n", str(ranks), str(binary)]
    bulk = registered["bulk_modulus_GPa"]
    ensemble = ("nvt_bdp 300 300 80" if nvt else
                f"npt_scr 300 300 {40 * scale} 0 {bulk:g} {1000 * scale}")
    if reference is not None:
        shutil.copyfile(bundle / "run.in", job / "run.in")
    else:
        (job / "run.in").write_text(
            f"potential nep.txt\ntime_step {dt:g}\nensemble {ensemble}\ndump_thermo {stride}\nrun {steps}\n")
    stage = "formal" if registration is not None else "pilot"
    record = dict(stage=stage, material=args.material, group=args.group, engine=engine, devices=devices,
                  binary=str(binary), binary_sha256=binary_sha256, frozen_inputs=files, steps=steps,
                  stride=stride, dt_fs=dt, run_in_sha256=digest(job / "run.in"), requested_seed=seed,
                  command=command, started_utc=datetime.now(timezone.utc).isoformat(), valid=False)
    if registration is not None:
        record["registration_sha256"] = registration_sha256
    if reference is not None:
        record["reference_thermo_sha256"] = reference["thermo_sha256"]
    if nvt:
        record["fixed_volume"] = fixed
    start = time.monotonic()
    try:
        with (job / "run.log").open("w") as stream:
            proc = subprocess.run(command, cwd=job, env=env, stdout=stream, stderr=subprocess.STDOUT)
        record.update(exit_code=proc.returncode, wall_seconds=time.monotonic() - start)
        proc.check_returncode()
        log = (job / "run.log").read_text()
        if engine == "gpumd":
            seed = observed_reference_seed(log)
            times = re.findall(r"Time used for this run = (\S+) second\.", log)
            if len(times) != 1:
                raise ValueError("expected one completed reference segment")
            seconds = float(times[0])
        else:
            record["dispatch"], seconds = candidate_evidence(
                log, devices, backend, mode, steps, expected_axis(args.material, expected_atoms))
        if not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("invalid integration time")
        atoms, samples = read_thermo(job / "thermo.out", ((steps, stride),), dt)
        if atoms != expected_atoms or len(samples) != steps // stride:
            raise ValueError("incomplete trajectory")
        if nvt and any(not math.isclose(s.volume_A3, fixed["target_A3"], rel_tol=2e-9) for s in samples):
            raise ValueError("NVT trajectory did not hold the requested volume")
        if registration is not None and seed in registration["pilot_seeds"]:
            raise ValueError("formal run reused an excluded pilot seed")
        record.update(valid=True, ensemble_seed=seed, integration_seconds=seconds,
                      atoms=atoms, samples=len(samples), thermo_sha256=digest(job / "thermo.out"))
    except Exception as exc:
        record["error"] = str(exc)
        raise
    finally:
        (job / f"{stage}.json").write_text(json.dumps(record, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--material", required=True, choices=MANIFEST["materials"])
    parser.add_argument("--group", required=True, choices=groups())
    for option in ("output", "binary"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, help="frozen material bundles for GPUMD")
    parser.add_argument("--snapshot", type=Path, help="equilibrated representative SCR input for GPUMD")
    parser.add_argument("--reference-job", type=Path, help="completed matching GPUMD SCR run for DMG-MD")
    parser.add_argument("--formal-registration", type=Path, help="frozen L20-C inputs and schedule for new formal runs")
    parser.add_argument("--center-pilot", type=Path)
    parser.add_argument("--seed", type=int, help="optional assertion of the observed reference seed")
    parser.add_argument("--devices", required=True)
    parser.add_argument("--base-steps", required=True, type=int)
    parser.add_argument("--base-stride", required=True, type=int)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
