#!/usr/bin/env python3
"""Qualify two-step ordinary GPUMD NPT jobs on the frozen public inputs."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import run_benchmark as bench
from paired_measurement import validate_extxyz
from paired_resources import gpu_telemetry

PUBLIC = bench.ROOT / "tests/npt/public_inputs"
sys.path.insert(0, str(PUBLIC))
from analyze_preparation import read_thermo
from prepare import FIXTURES, pressure_ensemble


def device_peaks(samples, inventory, selected):
    peaks = dict.fromkeys(inventory, 0)
    allocated = set()
    for sample in samples:
        gpus = sample["gpus"]
        if sorted(g["uuid"] for g in gpus) != sorted(inventory):
            raise ValueError("incomplete GPU inventory in telemetry")
        for gpu in gpus:
            uuid = gpu["uuid"]
            used = int(gpu["memory_used"].split()[0])
            if uuid not in selected and (used or int(gpu["utilization"].split()[0]) or gpu["processes"]):
                raise ValueError(f"unselected GPU {uuid} was active")
            peaks[uuid] = max(peaks[uuid], used)
            for process in gpu["processes"]:
                if process["pid"] != sample["engine_pid"]:
                    raise ValueError(f"foreign GPU process {process}")
                if int(process["memory"].split()[0]) > 0:
                    allocated.add(uuid)
    if allocated != set(selected):
        raise ValueError("missing selected-device GPUMD allocation evidence")
    return peaks


def check_nep(log, material):
    # Ordinary GPUMD reports the active elements, including only Cu from the 16-type file.
    elements = list(FIXTURES[material]["masses_amu"])
    counts = re.findall(r"^Use the NEP4 potential with (\d+) atom types?\.$", log, re.M)
    active = re.findall(r"^\s*type (\d+) \(([A-Za-z]+) with Z = \d+\)\.$", log, re.M)
    if counts != [str(len(elements))] or active != [(str(i), e) for i, e in enumerate(elements)]:
        raise ValueError("NEP4 active elements differ from the frozen material")
    zbl = [line.strip() for line in log.splitlines() if "ZBL" in line]
    expected = ["has the universal ZBL with inner cutoff 1 A and outer cutoff 2 A."] if material == "copper" else []
    if zbl != expected:
        raise ValueError("wrong ZBL configuration")
    return elements


def checked_digest(path, expected):
    actual = bench.sha(path)
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {path}: {actual}")
    return actual


def pilot_input(material, variant, ranks):
    fixture = FIXTURES[material]
    control = pressure_ensemble(fixture, variant)
    axis = " y" if ranks > 1 else ""
    return (
        f"potential nep.txt{axis}\ntime_step {fixture['time_step_fs']:g}\n"
        f"{control}\ndump_thermo 1\nrun 1\n"
        f"{control}\ndump_thermo 1\ndump_restart 1\nrun 1\n")


def prepare_job(bundle, directory, material, variant, ranks, binary):
    pairs = (line.split() for line in (PUBLIC / "frozen-inputs.sha256").read_text().splitlines())
    frozen = {name: digest for digest, name in pairs}
    hashes = {}
    for name in ("manifest.json", "model.xyz", "nep.txt"):
        shutil.copyfile(bundle / name, directory / name)
        hashes[name] = checked_digest(directory / name, frozen[f"{material}/{name}"])
    manifest = json.loads((directory / "manifest.json").read_text())
    for name in ("static-measurement.json", "static-verification.json"):
        path = "evidence/" + name
        hashes[path] = checked_digest(bundle / path, manifest["evidence_sha256"][path])
    measurement = json.loads((bundle / "evidence/static-measurement.json").read_text())
    verification = json.loads((bundle / "evidence/static-verification.json").read_text())
    input_identity = {"model": hashes["model.xyz"], "potential": hashes["nep.txt"]}
    if verification["numeric_status"] != "PASS" or measurement["source"] != input_identity:
        raise ValueError("static verification does not qualify this snapshot and potential")
    hashes["binary"] = bench.sha(binary)
    hashes["static_reference_binary"] = measurement["engines"]["gpumd"]["sha256"]
    (directory / "run.in").write_text(pilot_input(material, variant, ranks))
    return manifest, hashes


def check_controller(log, manifest, variant):
    method = {"scr": "SCR", "ber": "Berendsen"}[variant]
    if log.count(f"Time step for this run is {manifest['time_step_fs']:g} fs.") != 1:
        raise ValueError("wrong time step")
    segment_lines = [
        "Use NPT ensemble for this run.", f"choose the {method} method.",
        f"initial temperature is {manifest['target_K']:g} K.",
        f"final temperature is {manifest['target_K']:g} K.",
        f"tau_T is {manifest['temperature_damping_steps']:g} time_step",
        f"isotropic pressure is {manifest['target_GPa']:g} GPa.",
        f"bulk modulus is {manifest['bulk_modulus_GPa']:g} GPa.",
        f"tau_p is {manifest['pressure_damping_steps']:g} time_step.",
        "Dump thermo every 1 steps.", "Run 1 steps.", "1 steps completed.",
    ]
    segments = log.split("Time used for this run = ")
    if len(segments) != 3:
        raise ValueError("expected two run segments")
    for index, segment in enumerate(segments[:2]):
        lines = [line.strip().removesuffix(".") for line in segment.splitlines()]
        if lines.count("Dump restart every 1 steps") != index:
            raise ValueError("expected one restart at the end of the second segment")
        for expected in segment_lines:
            if lines.count(expected.removesuffix(".")) != 1:
                raise ValueError(f"segment log mismatch: {expected}")


def check_outputs(directory, manifest, ranks):
    path = directory / "thermo.out"
    atoms, samples = read_thermo(path, ((1, 1), (1, 1)), manifest["time_step_fs"])
    if atoms != manifest["model"]["atoms"]:
        raise ValueError("unexpected thermo atom count")
    validate_extxyz(directory / "restart.xyz", atoms)
    boxes = [manifest["model"]["box_lengths_A"]]
    for line in path.read_text().splitlines():
        if line and not line.startswith("#"):
            row = bench.parse_thermo(line)
            boxes.append([row[9], row[13], row[17]])
    info = {"samples": [s._asdict() for s in samples], "box_lengths_A": boxes,
            "thermo_rows": len(samples), "restart_atoms": atoms}
    if ranks > 1:
        cutoff_line, = (line for line in (directory / "nep.txt").read_text().splitlines()
                        if line.startswith("cutoff "))
        radial_cutoff = float(cutoff_line.split()[1])
        grids = [[math.floor(length / (radial_cutoff / 2)) for length in box] for box in boxes]
        if any(min(grid) < 3 or grid[1] // ranks < 10 for grid in grids):
            raise ValueError("observed box falls below the GPUMD y-partition grid limit")
        info.update(grid_xyz=grids, min_y_bins_per_gpu=min(grid[1] // ranks for grid in grids))
    return info


def run(args, directory, result):
    binary = args.binary.resolve(strict=True)
    before = bench.snapshot()
    inventory = [g["uuid"] for g in before["gpus"]]
    devices = bench.resolve_devices(args.devices.split(","), before)
    ranks = len(devices)
    if ranks not in (1, 2, 4):
        raise ValueError("select one, two or four GPUs")
    result.update(command=[str(binary)], devices=devices, initial_gpu_snapshot=before)
    if any(int(g["memory.used"]) or int(g["utilization.gpu"]) for g in before["gpus"]):
        raise ValueError("node GPUs must be idle before starting")
    manifest, hashes = prepare_job(args.inputs / args.material, directory, args.material,
                                   args.controller, ranks, binary)
    result.update(sha256=hashes, atoms=manifest["model"]["atoms"])
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=",".join(devices), CUDA_DEVICE_ORDER="PCI_BUS_ID")
    indices = {g["uuid"]: int(g["index"]) for g in before["gpus"]}

    def sample_gpu(pid):
        snapshot = gpu_telemetry(indices)
        snapshot["engine_pid"] = pid
        return snapshot

    code, _, timeout = bench.execute([str(binary)], directory, env, 900, 0.2, sample_gpu=sample_gpu)
    result.update(returncode=code, timed_out=timeout)
    log = (directory / "stdout.txt").read_text()
    if code or timeout:
        combined = log + "\\n" + (directory / "stderr.txt").read_text()
        for marker in ("A periodic direction has less than three times of the NEP cutoff.",
                       "The longest direction has less than 5 times of the NEP cutoff per GPU.",
                       "out of memory", "cudaErrorMemoryAllocation"):
            if marker in combined:
                result["structural_diagnostic"] = marker
                break
        raise ValueError(f"GPUMD exited {code}, timeout={timeout}; see stdout.txt and stderr.txt")
    bench.parse_timing(log, "gpumd", ranks, result["atoms"], 1, 1, None)
    if re.findall(r"^number of GPUs = (\d+)$", log, re.M) != [str(ranks)]:
        raise ValueError("wrong visible GPU count")
    if f"Number of atoms is {result['atoms']}." not in log:
        raise ValueError("unexpected GPUMD atom count")
    result["version"] = bench.reported_versions("gpumd", log)["GPUMD"]
    result["active_elements"] = check_nep(log, args.material)
    check_controller(log, manifest, args.controller)
    result["run_seconds"] = [float(x) for x in re.findall(r"Time used for this run = (\S+) second\.", log)]
    if not all(math.isfinite(v) and v > 0 for v in result["run_seconds"]):
        raise ValueError("invalid GPUMD timer")
    with (directory / "telemetry.jsonl").open() as stream:
        result["peak_MiB"] = device_peaks((json.loads(s) for s in stream), inventory, devices)
    result["outputs"] = check_outputs(directory, manifest, ranks)
    result["multi_gpu_nep"] = ranks > 1
    # A different build can run the pilot, but needs its own same-snapshot static comparison.
    result["status"] = "PASS" if hashes["binary"] == hashes["static_reference_binary"] else "NEEDS_STATIC_CHECK"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True, help="frozen public-input root")
    parser.add_argument("--material", choices=FIXTURES, required=True)
    parser.add_argument("--controller", choices=("scr", "ber"), required=True)
    parser.add_argument("--devices", required=True, help="comma-separated indices or GPU UUIDs")
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new job directory")
    args = parser.parse_args()
    directory = args.output.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    result = {"material": args.material, "ensemble": "npt_" + args.controller, "steps": [1, 1],
              "frozen_inputs": str(args.inputs.resolve()), "status": "INVALID"}
    try:
        run(args, directory, result)
    except (KeyError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        result["error"] = str(error)
    bench.save(directory / "result.json", result)
    print(directory.name, result["status"], result.get("error", ""), flush=True)
    return int(result["status"] != "PASS")


if __name__ == "__main__":
    sys.exit(main())
