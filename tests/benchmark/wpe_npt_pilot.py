#!/usr/bin/env python3
"""Run and replay single-GPU WPE pilots on the three frozen GPUMD inputs."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

import gpumd_npt_pilot as gp
import run_benchmark as bench
from paired_resources import gpu_telemetry
from static_observables import verify_log, wpe_library


def read(path):
    return json.loads(path.read_text())


def static_evidence(bundle):
    lines = (gp.PUBLIC / "frozen-inputs.sha256").read_text().splitlines()
    frozen = {name: digest for digest, name in (line.split() for line in lines)}
    digest = gp.checked_digest(bundle / "manifest.json", frozen[f"{bundle.name}/manifest.json"])
    manifest = read(bundle / "manifest.json")
    evidence = manifest["evidence_sha256"]
    records = {}
    for name in ("static-verification", "static-measurement", "static-calibration", "wpe-diagnosis"):
        relative = f"evidence/{name}.json"
        gp.checked_digest(bundle / relative, evidence[relative])
        records[name] = read(bundle / relative)
    measurement = records["static-measurement"]
    verification = records["static-verification"]
    diagnosis = records["wpe-diagnosis"]
    engine = measurement["engines"]["wpe"]
    if (verification["holdout_measurement_sha256"] != evidence["evidence/static-measurement.json"]
            or verification["calibration_sha256"] != evidence["evidence/static-calibration.json"]
            or records["static-calibration"]["wpe_diagnosis"]["sha256"] != evidence["evidence/wpe-diagnosis.json"]):
        raise ValueError("WPE verification refers to a different calibration or holdout")
    if (manifest["material"] != bundle.name or measurement["trial"] != "holdout"
            or measurement["source"] != {"model": manifest["model"]["sha256"],
                                         "potential": manifest["potential_sha256"]}
            or verification["numeric_status"] != "PASS"
            or not all(verification["results"]["wpe"][q]["pass"] for q in ("energy", "force", "virial"))
            or diagnosis["release_qualification_status"] != "PASS"
            or diagnosis["sha256"]["wpe"] != engine["sha256"]
            or diagnosis["sha256"]["wpe_library"] != engine["library"]["sha256"]):
        raise ValueError("WPE calibration and holdout do not qualify this engine and input")
    identity = {"host_revision": diagnosis["host_revision"], "binary_sha256": engine["sha256"],
                "library_sha256": engine["library"]["sha256"]}
    return manifest, digest, identity


def mapped_libraries(pid):
    try:
        maps = Path(f"/proc/{pid}/maps").read_text()
    except (FileNotFoundError, ProcessLookupError):
        return []
    paths = set()
    for line in maps.splitlines():
        fields = line.split(maxsplit=5)
        if len(fields) == 6 and Path(fields[-1]).name.startswith("libwisevolve_potential.so"):
            paths.add(fields[-1])
    return sorted(paths)


def run_job(args):
    directory = args.output.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    bundle = args.inputs / args.material
    execution = {"material": args.material, "controller": args.controller, "status": "INVALID"}
    try:
        manifest, _, identity = static_evidence(bundle)
        binary = args.binary.resolve(strict=True)
        gp.checked_digest(binary, identity["binary_sha256"])
        before = bench.snapshot()
        device, = bench.resolve_devices([args.device], before)
        if any(int(g["memory.used"]) or int(g["utilization.gpu"]) for g in before["gpus"]):
            raise ValueError("node GPUs must be idle before the WPE pilot")
        env = dict(os.environ, CUDA_VISIBLE_DEVICES=device, CUDA_DEVICE_ORDER="PCI_BUS_ID")
        library = wpe_library(binary, env)
        gp.checked_digest(library, identity["library_sha256"])
        gp.prepare_job(bundle, directory, args.material, args.controller, 1, binary)
        indices = {g["uuid"]: int(g["index"]) for g in before["gpus"]}

        def sample(pid):
            snapshot = gpu_telemetry(indices)
            snapshot.update(engine_pid=pid, wpe_libraries=mapped_libraries(pid))
            return snapshot

        execution.update(binary=str(binary), library=str(library), identity=identity,
                         visible_device=device, inventory=list(indices))
        rc, wall, timeout = bench.execute([str(binary)], directory, env, 900, 0.2, sample_gpu=sample)
        execution.update(returncode=rc, wall_seconds=wall, timed_out=timeout)
        audit(directory, execution, manifest)
        execution["status"] = "PASS"
    except (KeyError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as err:
        execution["error"] = str(err)
    bench.save(directory / "execution.json", execution)
    print(directory.name, execution["status"], execution.get("error", ""), flush=True)
    return int(execution["status"] != "PASS")


def audit(directory, execution, manifest):
    if execution["returncode"] or execution["timed_out"]:
        raise ValueError("WPE failed; see stdout.txt and stderr.txt")
    material, control = manifest["material"], execution["controller"]
    if material != execution["material"] or (directory / "run.in").read_text() != gp.pilot_input(material, control, 1):
        raise ValueError("wrong material, controller or run input")
    uuid = execution["visible_device"]
    stdout = directory / "stdout.txt"
    verify_log("wpe", stdout, uuid)
    log = stdout.read_text()
    atoms = manifest["model"]["atoms"]
    if (re.findall(r"^number of GPUs = (\d+)$", log, re.M) != ["1"]
            or f"Number of atoms is {atoms}." not in log
            or "Initialized velocities with data in model.xyz." not in log):
        raise ValueError("unexpected visible GPU count, atom count or initial velocities")
    bench.parse_timing(log, "wpe", 1, atoms, 1, 1, None)
    gp.check_controller(log, manifest, control)
    timers = [float(v) for v in re.findall(r"Time used for this run = (\S+) second\.", log)]
    if len(timers) != 2 or not all(math.isfinite(v) and v > 0 for v in timers):
        raise ValueError("invalid run timer")
    with (directory / "telemetry.jsonl").open() as stream:
        samples = [json.loads(line) for line in stream]
    libraries = {path for sample in samples for path in sample["wpe_libraries"]}
    if libraries != {execution["library"]} or len({s["engine_pid"] for s in samples}) != 1:
        raise ValueError("process telemetry does not identify the qualified WPE library")
    peaks = gp.device_peaks(samples, execution["inventory"], [uuid])
    outputs = gp.check_outputs(directory, manifest, 1)
    boxes = outputs["box_lengths_A"]
    for box in boxes[1:]:
        ratios = [length / initial for length, initial in zip(box, boxes[0])]
        if min(ratios) <= 0 or max(ratios) - min(ratios) > 5e-10:
            raise ValueError("expected isotropic box response")
    if all(box == boxes[0] for box in boxes[1:]):
        raise ValueError("no box response in the two NPT steps")
    with (directory / "restart.xyz").open() as stream:
        stream.readline()
        lattice = [float(x) for x in re.search(r'Lattice="([^"]+)"', stream.readline()).group(1).split()]
    expected = [boxes[-1][0], 0, 0, 0, boxes[-1][1], 0, 0, 0, boxes[-1][2]]
    if not all(math.isclose(a, b, rel_tol=2e-10, abs_tol=1e-10) for a, b in zip(lattice, expected)):
        raise ValueError("restart box differs from the last thermo sample")
    return {"versions": bench.reported_versions("wpe", log), "device": uuid, "peak_MiB": peaks,
            "run_seconds": timers, "outputs": outputs}


def summarize(args):
    jobs = {}
    pairs = []
    for material in gp.FIXTURES:
        manifest, manifest_sha, identity = static_evidence(args.inputs / material)
        for control in ("scr", "ber"):
            key = f"{material}-{control}"
            directory = args.jobs / key
            record = read(directory / "execution.json")
            if (record["status"] != "PASS" or record["identity"] != identity
                    or record["controller"] != control):
                raise ValueError(f"invalid pilot {key}")
            for name, digest in (("manifest.json", manifest_sha), ("model.xyz", manifest["model"]["sha256"]),
                                 ("nep.txt", manifest["potential_sha256"])):
                gp.checked_digest(directory / name, digest)
            jobs[key] = {**audit(directory, record, manifest), **identity,
                         "directory": os.path.relpath(directory, args.output.parent),
                         "returncode": record["returncode"], "manifest_sha256": manifest_sha,
                         "model_sha256": manifest["model"]["sha256"], "potential_sha256": manifest["potential_sha256"],
                         "static_verification_sha256": manifest["evidence_sha256"]["evidence/static-verification.json"]}
            for ranks in (1, 2, 4):
                pairs.append({"material": material, "ensemble": "npt_" + control, "wpe_job": key,
                              "wpe_gpus": 1, "dmgmd_ranks": ranks, "pilot": "PASS",
                              "formal_timing": "pending", "ratio": None})
    bench.save(args.output, {"jobs": jobs, "pairs": pairs})
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run")
    run.add_argument("--binary", type=Path, required=True)
    run.add_argument("--material", choices=gp.FIXTURES, required=True)
    run.add_argument("--controller", choices=("scr", "ber"), required=True)
    run.add_argument("--device", required=True, help="one GPU UUID or index")
    replay = sub.add_parser("summarize")
    replay.add_argument("--jobs", type=Path, required=True)
    for cmd in (run, replay):
        cmd.add_argument("--inputs", type=Path, required=True)
        cmd.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    return run_job(args) if args.action == "run" else summarize(args)


if __name__ == "__main__":
    sys.exit(main())
