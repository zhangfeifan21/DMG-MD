"""Read the recorded inputs, trajectory and ensemble seed for a single SCR run."""
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "public_inputs"))
from analyze_preparation import MANIFEST, read_thermo
from three_material_scr_design import groups

# GPUMD 5.9.1, L20 x86_64 release. Both RNG initializers seed MT19937
# from the low 32 bits of system_clock::now(), with the return at symbol+16.
REFERENCE_SHA = "6ab97ed2de95591fd8d2f6e7c86568bc658d8c97b038aa67e0fa2a8e79b9510b"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fields(line):
    return dict(re.findall(r"(\w+)=([^\s]+)", line))


def candidate_evidence(log, devices, backend, mode, steps, axis='y'):
    ranks = len(devices)
    bindings = [fields(s) for s in log.splitlines() if s.startswith("DMGMD_MPI rank=")]
    expected = {str(i): uuid[4:].replace("-", "").lower() for i, uuid in enumerate(devices)}
    if (len(bindings) != ranks or {b["rank"]: b["cuda_uuid"] for b in bindings} != expected
            or any(b["world_size"] != str(ranks) or b["backend"] != backend for b in bindings)):
        raise ValueError("candidate MPI ranks, devices or communication backend differ from request")
    domains = [fields(s) for s in log.splitlines() if s.startswith("DMGMD_DOMAIN mode=")]
    if len(domains) != 1 or domains[0]["ranks"] != str(ranks):
        raise ValueError("missing unambiguous dispatch")
    if ranks == 1 and domains[0]["mode"] not in ("replicated-full", "replicated-full-fallback", "m1", "m1-fallback"):
        raise ValueError("single-GPU candidate did not select the full-system path")
    if ranks > 1 and (domains[0]["mode"] not in ("local-domain", "m2a") or domains[0].get("axis") != axis
                      or re.findall(r"^DMGMD_DOMAIN_NPT mode=(\S+)", log, re.M) != [mode]):
        raise ValueError("multi-GPU SCR did not use the requested local NPT path")
    times = [fields(s) for s in log.splitlines() if s.startswith("DMGMD_TIMING phase=run ")]
    if len(times) != 1 or int(times[0]["steps"]) != steps:
        raise ValueError("candidate run length mismatch")
    return domains[0], float(times[0]["seconds_max"])


REP_ATOMS = {"carbon": 5760, "water": 7680, "copper": 8192}


def expected_axis(material, atoms):
    return "x" if material == "carbon" and atoms == REP_ATOMS["carbon"] else "y"


def observed_reference_seed(log):
    seeds = re.findall(r"^GPUMD_ENSEMBLE_SEED (\d+)$", log, re.M)
    if (len(seeds) != 1 or int(seeds[0]) >= 2**32
            or re.findall(r"^number of GPUs = (\d+)$", log, re.M) != ["1"]
            or "Finished running GPUMD." not in log or "Wisevolve Potential Engine" in log):
        raise ValueError("expected one observed uint32 seed from a completed single-GPU GPUMD run")
    return int(seeds[0])


def scr_record(path, registration_sha256=None):
    """The representative-box archive predates the repository pilot.json writer."""
    def load(name):
        return json.loads((path / name).read_text())

    formal = (path / "formal.json").is_file()
    pilot = (path / "pilot.json").is_file()
    if formal and (pilot or (path / "result.json").is_file()):
        raise ValueError(f"mixed formal and pilot records in {path}")
    if registration_sha256 is not None:
        if not formal:
            raise ValueError(f"expected a new formal run in {path}")
        record = load("formal.json")
        if record.get("stage") != "formal" or record.get("registration_sha256") != registration_sha256:
            raise ValueError(f"formal registration mismatch in {path}")
        return record
    if formal:
        raise ValueError(f"formal results require their original registration in {path}")
    if pilot:
        record = load("pilot.json")
        if record.get("stage") != "pilot":
            raise ValueError(f"expected pilot evidence in {path}")
        return record
    inp, result, end = load("inputs.json"), load("result.json"), load("exit.json")
    job = inp["job"]
    if job != load("request.json"):
        raise ValueError(f"archived request differs from executed input in {path}")
    group = job["group"]
    return dict(material=job["material"], group=group, engine=groups()[group][0],
                valid=result["valid"], exit_code=end["rc"], ensemble_seed=result["seed"],
                requested_seed=job.get("seed"), devices=inp["uuids"], steps=result["steps"],
                stride=result["stride"], dt_fs=result["dt"], binary_sha256=inp["binary_sha256"],
                thermo_sha256=result["thermo_sha256"], dispatch=result.get("dispatch"),
                frozen_inputs={"model.xyz": inp["model_sha256"], "nep.txt": inp["potential_sha256"]})


def verified_scr(path, material, group, registration_sha256=None):
    record = scr_record(path, registration_sha256)
    engine, grid, ranks, backend, mode = groups()[group]
    if (group.startswith("nvt-") or record["valid"] is not True or record["exit_code"] != 0
            or (record["material"], record["group"], record["engine"]) != (material, group, engine)):
        raise ValueError(f"incorrect or incomplete SCR job in {path}")
    files = record["frozen_inputs"]
    registered = MANIFEST["materials"][material]
    if (digest(path / "model.xyz") != files["model.xyz"] or digest(path / "nep.txt") != files["nep.txt"]
            or files["nep.txt"] != registered["potential_sha256"]):
        raise ValueError(f"SCR snapshot or potential mismatch in {path}")
    steps, stride, dt = record["steps"], record["stride"], record["dt_fs"]
    scale = 1 if grid == "base" else 2
    if dt != registered["time_step_fs"] / scale or steps < 1 or stride < 1 or steps % stride:
        raise ValueError(f"invalid SCR schedule in {path}")
    run_sha = digest(path / "run.in")
    if "run_in_sha256" in record and record["run_in_sha256"] != run_sha:
        raise ValueError(f"run.in hash mismatch in {path}")
    lines = [s.split("#")[0].split() for s in (path / "run.in").read_text().splitlines()]
    lines = [s for s in lines if s]
    if len(lines) == 6 and lines[4] == ["dump_restart", str(steps)]:
        lines.pop(4)
    names = [s[0] for s in lines]
    if (names != ["potential", "time_step", "ensemble", "dump_thermo", "run"]
            or lines[0] != ["potential", "nep.txt"] or list(map(float, lines[1][1:])) != [dt]
            or lines[2][1:2] != ["npt_scr"] or list(map(float, lines[2][2:])) !=
            [300, 300, 40 * scale, 0, registered["bulk_modulus_GPa"], 1000 * scale]
            or lines[3][1:] != [str(stride)] or lines[4][1:] != [str(steps)]):
        raise ValueError(f"run.in differs from registered SCR conditions in {path}")
    if digest(path / "thermo.out") != record["thermo_sha256"]:
        raise ValueError(f"trajectory hash mismatch in {path}")
    atoms, samples = read_thermo(path / "thermo.out", ((steps, stride),), dt)
    with (path / "model.xyz").open() as model:
        if int(model.readline()) != atoms:
            raise ValueError(f"atom count mismatch in {path}")
    devices = record["devices"]
    if (len(devices) != ranks or len(set(devices)) != ranks
            or (record.get("samples", len(samples)), record.get("atoms", atoms)) != (len(samples), atoms)):
        raise ValueError(f"device count or trajectory shape mismatch in {path}")
    log = (path / "run.log").read_text()
    seed = record["ensemble_seed"]
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError(f"invalid recorded ensemble seed in {path}")
    if engine == "gpumd":
        if record["binary_sha256"] != REFERENCE_SHA or observed_reference_seed(log) != seed:
            raise ValueError(f"GPUMD reference binary or observed seed mismatch in {path}")
    else:
        dom, _ = candidate_evidence(log, devices, backend, mode, steps, expected_axis(material, atoms))
        if seed != record["requested_seed"] or dom != record["dispatch"]:
            raise ValueError(f"candidate seed or dispatch mismatch in {path}")
    return dict(record, atoms=atoms, run_in_sha256=run_sha), samples
