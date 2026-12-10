#!/usr/bin/env python3
import argparse
import collections
import json
import os
import subprocess
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import three_material_scr_pilot as pilot
from analyze_preparation import Sample, THERMO_COLUMNS
from three_material_scr_design import comparisons, groups, l20_plan_c
from summarize_three_material_scr_pilot import budget, nvt_response
from three_material_scr_equilibration import equilibration


def write_scr_fixture(path, engine, seed):
    group = "base-" + ("gpumd" if engine == "gpumd" else "p1")
    (path / "nep.txt").write_text("fixture potential")
    (path / "model.xyz").write_text("1\nfixture snapshot\n")
    (path / "run.in").write_text("potential nep.txt\ntime_step 1\n"
        "ensemble npt_scr 300 300 40 0 425 1000\ndump_thermo 6\nrun 24\n")
    thermo = ("# dump_thermo 6\n# format_version 1\n# num_atoms 1\n"
              "# dt_output 6 fs\n# columns " + THERMO_COLUMNS + "\n")
    for j in range(1, 5):
        row = [300+j, 0, 0, 1, 1, 1, 0, 0, 0, j, 0, 0, 0, 1, 0, 0, 0, 1]
        thermo += " ".join(map(str, row)) + "\n"
    (path / "thermo.out").write_text(thermo)
    domain = dict(mode="replicated-full", ranks="1")
    log = (f"number of GPUs = 1\nGPUMD_ENSEMBLE_SEED {seed}\nFinished running GPUMD.\n"
           if engine == "gpumd" else "DMGMD_MPI rank=0 world_size=1 cuda_uuid=0011 backend=HostStaged\n"
           "DMGMD_DOMAIN mode=replicated-full ranks=1\nDMGMD_TIMING phase=run steps=24 seconds_max=1.0\n")
    (path / "run.log").write_text(log)
    rec = dict(stage="pilot", material="carbon", group=group, engine=engine,
        valid=True, exit_code=0, ensemble_seed=seed, requested_seed=seed, devices=["GPU-0011"],
        steps=24, stride=6, dt_fs=1, atoms=1, samples=4, dispatch=domain,
        binary_sha256=pilot.REFERENCE_SHA if engine == "gpumd" else "candidate",
        run_in_sha256=pilot.digest(path/"run.in"), thermo_sha256=pilot.digest(path/"thermo.out"),
        frozen_inputs={f:pilot.digest(path/f) for f in ("model.xyz","nep.txt")})
    (path / "pilot.json").write_text(json.dumps(rec))


class ThreeMaterialPilotTest(unittest.TestCase):
    def test_registered_families_and_shared_references(self):
        intervals = comparisons()
        self.assertEqual(collections.Counter(x["family"] for x in intervals),
                         {"base": 65, "half": 23, "cross": 12, "nvt": 3})
        keys = {(x["group"], x["metric"], x["reference"]) for x in intervals}
        self.assertEqual(len(keys), 103)
        self.assertEqual(len(groups()) * 3 * 8, 408)
        for item in intervals:
            ref = item["reference"]
            if ref and ref != "nvt-slope-envelope":
                self.assertIn(ref, groups())
            if item["family"] == "cross":
                self.assertEqual(item["group"].replace("base-", "half-", 1), ref)

    def test_plan_c_uses_same_step_reference_and_separates_diagnostics(self):
        base = {"base-gpumd", "base-p1", "base-p2-HostStaged-affine", "base-p2-CudaAware-affine",
                "base-p4-HostStaged-affine", "base-p4-CudaAware-affine"}
        half = {"half-gpumd", "half-p1", "half-p2-HostStaged-affine", "half-p4-CudaAware-affine"}
        for material, margin in (("carbon", 0.100), ("water", 0.003), ("copper", 0.100)):
            with self.subTest(material=material):
                plan = l20_plan_c(material)
                self.assertEqual(set(plan["groups"]), base | half)
                limits = {"temperature_difference_K": [-6, 6], "pressure_difference_GPa": [-margin, margin],
                          "relative_mean_volume_difference": [-0.0025, 0.0025]}
                expected = {(group, metric) for group in base | half if not group.endswith("gpumd")
                            for metric in limits}
                self.assertEqual(plan["protocol"], "L20-C-v2")
                self.assertEqual(len(plan["comparisons"]), 24)
                self.assertEqual(set(plan["diagnostics"]["timestep_observables"]), set(limits))
                prior = l20_plan_c(material, "L20-C")
                self.assertEqual(set(prior["groups"]), set(plan["groups"]))
                self.assertEqual(len(prior["comparisons"]), 32)
                self.assertEqual([r for r in prior["comparisons"] if r["metric"] != "volume_variance_ratio"],
                                 plan["comparisons"])
                self.assertEqual([r["bounds"] for r in prior["comparisons"] if r["metric"] == "volume_variance_ratio"],
                                 [[0.85, 1.15]] * 8)
                self.assertEqual({(c["group"], c["metric"]) for c in plan["comparisons"]}, expected)
                for row in plan["comparisons"]:
                    self.assertEqual(row["reference"], row["group"].split("-")[0] + "-gpumd")
                    self.assertEqual(row["bounds"], limits[row["metric"]])
                self.assertEqual({(p["base"], p["half"]) for p in plan["diagnostics"]["timestep_pairs"]},
                                 {(group.replace("half-", "base-"), group) for group in half})
                self.assertIsNone(plan["minimum_effective_samples_per_observable"])
                self.assertEqual(plan["sampling_design_status"], "per_batch_registration")

    def test_candidate_rejects_a_free_seed_before_creating_output(self):
        with tempfile.TemporaryDirectory() as root:
            job = Path(root) / "candidate"
            args = argparse.Namespace(material="carbon", group="base-p1", devices="GPU-0011",
                                      seed=72, center_pilot=None, reference_job=None, snapshot=None,
                                      base_steps=12, base_stride=6, inputs=Path(root), output=job)
            with self.assertRaisesRegex(ValueError, "GPUMD reference"):
                pilot.run(args)
            self.assertFalse(job.exists())

    def test_paired_evidence_rejects_mismatched_seeds_and_preserves_real_pairs(self):
        from summarize_three_material_scr_pilot import summarize_pairs
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pairs = []
            for seed in (0, 2**32 - 1):
                paths = []
                for engine in ("gpumd", "dmgmd"):
                    path = root / f"{seed}-{engine}"
                    path.mkdir()
                    paths.append(path)
                    write_scr_fixture(path, engine, seed)
                pairs.append(paths)
            material = pilot.MANIFEST["materials"]["carbon"]
            with patch.dict(material, potential_sha256=pilot.digest(paths[0]/"nep.txt")):
                output = summarize_pairs(pairs, block_frames=2)
                row = output["materials"]["carbon"]["base-p1"]
                self.assertEqual(row["pairs"], 2)
                self.assertEqual(row["estimates"]["volume_variance_ratio"], 1)
                self.assertEqual(row["paired_marginal_95"]["volume_variance_ratio"], [1, 1])
                self.assertEqual(row["paired_marginal_95"]["pressure_difference_GPa"], [0, 0])
                with self.assertRaisesRegex(ValueError, "different ensemble seeds"):
                    summarize_pairs([(pairs[0][0], pairs[1][1])])
                with self.assertRaisesRegex(ValueError, "duplicate replicate"):
                    summarize_pairs([pairs[0], pairs[0]])
                (pairs[0][0]/"run.log").write_text("number of GPUs = 1\nGPUMD_ENSEMBLE_SEED 42\nFinished running GPUMD.\n")
                with self.assertRaisesRegex(ValueError, "observed seed"):
                    summarize_pairs([pairs[0]])

    def test_candidate_launch_replays_the_observed_seed_from_an_archived_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref, log_template = root / "ref", root / "log-template"
            ref.mkdir()
            log_template.mkdir()
            write_scr_fixture(ref, "gpumd", 0)
            write_scr_fixture(log_template, "dmgmd", 0)
            record = json.loads((ref / "pilot.json").read_text())
            (ref / "pilot.json").unlink()
            # Old GPUMD requests included a placeholder. Only the observed value was effective.
            request = dict(material="carbon", group=record["group"], seed=888)
            archive = {
                "request.json": request,
                "inputs.json": dict(job=request, uuids=record["devices"], binary_sha256=pilot.REFERENCE_SHA,
                                    model_sha256=record["frozen_inputs"]["model.xyz"],
                                    potential_sha256=record["frozen_inputs"]["nep.txt"]),
                "result.json": dict(valid=True, seed=0, steps=24, stride=6, dt=1,
                                    thermo_sha256=record["thermo_sha256"]),
                "exit.json": dict(rc=0),
            }
            for name, content in archive.items():
                (ref / name).write_text(json.dumps(content))
            job = root / "candidate"
            args = argparse.Namespace(material="carbon", group="base-p1", devices="GPU-0011",
                                      seed=888, center_pilot=None, reference_job=ref, snapshot=None,
                                      base_steps=24, base_stride=6, inputs=None, output=job,
                                      binary=log_template / "run.log")
            def capture(command, *, cwd, env, stdout, stderr):
                self.assertEqual(env["DMGMD_ENSEMBLE_SEED"], "0")
                self.assertEqual(command, ["mpirun", "-n", "1", str(args.binary)])
                self.assertEqual((cwd / "run.in").read_bytes(), (ref / "run.in").read_bytes())
                self.assertEqual((cwd / "model.xyz").resolve(), ref / "model.xyz")
                self.assertEqual((cwd / "nep.txt").resolve(), ref / "nep.txt")
                stdout.write((log_template / "run.log").read_text())
                (cwd / "thermo.out").write_bytes((ref / "thermo.out").read_bytes())
                return subprocess.CompletedProcess(command, 0)

            with patch.dict(pilot.MANIFEST["materials"]["carbon"], potential_sha256=record["frozen_inputs"]["nep.txt"]):
                with self.assertRaisesRegex(ValueError, "seed differs"):
                    pilot.run(args)
                self.assertFalse(job.exists())
                args.seed, args.base_steps = None, 48
                with self.assertRaisesRegex(ValueError, "schedule differs"):
                    pilot.run(args)
                self.assertFalse(job.exists())
                args.base_steps = 24
                # Some completed GPUMD references did not register any placeholder.
                request.pop("seed")
                for name in ("inputs.json", "request.json"):
                    (ref / name).write_text(json.dumps(archive[name]))
                with patch.dict(os.environ, DMGMD_ENSEMBLE_SEED="999"), patch.object(pilot.subprocess, "run", capture):
                    pilot.run(args)
                candidate = json.loads((job / "pilot.json").read_text())
                self.assertTrue(candidate["valid"])
                self.assertEqual(candidate["ensemble_seed"], 0)
                self.assertEqual(candidate["reference_thermo_sha256"], record["thermo_sha256"])
                from three_material_scr_pairs import summarize_pairs
                paired = summarize_pairs([(ref, job)])["materials"]["carbon"]["base-p1"]
                self.assertEqual(paired["estimates"]["volume_variance_ratio"], 1.0)

    def test_formal_evidence_cannot_reuse_a_pilot_or_another_registration(self):
        from three_material_scr_evidence import verified_scr
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            write_scr_fixture(path, "gpumd", 0)
            group = "base-" + "gpumd"
            registration = "a" * 64
            with patch.dict(pilot.MANIFEST["materials"]["carbon"], potential_sha256=pilot.digest(path / "nep.txt")):
                with self.assertRaisesRegex(ValueError, "formal"):
                    verified_scr(path, "carbon", group, registration)
                raw = json.loads((path / "pilot.json").read_text())
                raw.update(stage="formal", registration_sha256=registration)
                (path / "formal.json").write_text(json.dumps(raw))
                with self.assertRaisesRegex(ValueError, "mixed"):
                    verified_scr(path, "carbon", group, registration)
                (path / "pilot.json").unlink()
                record, rows = verified_scr(path, "carbon", group, registration)
                self.assertEqual((record["ensemble_seed"], len(rows)), (0, 4))
                with self.assertRaisesRegex(ValueError, "registration"):
                    verified_scr(path, "carbon", group, "b" * 64)
                with self.assertRaisesRegex(ValueError, "formal"):
                    verified_scr(path, "carbon", group)

    def test_formal_runner_pins_inputs_and_keeps_new_runs_out_of_the_pilot(self):
        for protocol in ("L20-C", "L20-C-v2"):
            with self.subTest(protocol=protocol):
                self.check_formal_runner(protocol)

    def check_formal_runner(self, protocol):
        import hashlib
        from three_material_scr_evidence import verified_scr
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref, template = root / "ref", root / "template"
            ref.mkdir()
            template.mkdir()
            write_scr_fixture(ref, "gpumd", 17)
            write_scr_fixture(template, "dmgmd", 17)
            raw = json.loads((ref / "pilot.json").read_text())
            config = dict(base_steps=24, base_stride=6, model_sha256=raw["frozen_inputs"]["model.xyz"],
                          potential_sha256=raw["frozen_inputs"]["nep.txt"])
            spec = dict(stage="formal", sampling_authorized=True, protocol=protocol, materials={"carbon": config},
                        binaries={"gpumd": pilot.REFERENCE_SHA, "dmgmd": pilot.digest(template / "run.log")}, pilot_seeds=[])
            reg = root / "design.json"
            reg.write_text(json.dumps(spec))
            fingerprint = hashlib.sha256(reg.read_bytes()).hexdigest()
            args = argparse.Namespace(material="carbon",group="base-p1",base_steps=24,base_stride=6,
                                      devices="GPU-0011", reference_job=ref, formal_registration=reg,
                                      inputs=None,snapshot=None,center_pilot=None,seed=None,
                                      binary=template / "run.log",output=root / "result")
            def launch(command, *, cwd, env, stdout, stderr):
                self.assertEqual(env["DMGMD_ENSEMBLE_SEED"], "17")
                stdout.write((template / "run.log").read_text())
                (cwd / "thermo.out").write_bytes((ref / "thermo.out").read_bytes())
                return subprocess.CompletedProcess(command, 0)
            with patch.dict(pilot.MANIFEST["materials"]["carbon"], potential_sha256=config["potential_sha256"]):
                reg.write_text(json.dumps(dict(spec, sampling_authorized=False)))
                with self.assertRaisesRegex(ValueError, "authorized"):
                    pilot.run(args)
                self.assertFalse(args.output.exists())
                reg.write_text(json.dumps(spec))
                with self.assertRaisesRegex(ValueError, "formal"):
                    pilot.run(args)
                self.assertFalse(args.output.exists())
                raw.update(stage="formal", registration_sha256=fingerprint)
                (ref / "pilot.json").unlink()
                (ref / "formal.json").write_text(json.dumps(raw))
                with patch.object(pilot.subprocess, "run", launch):
                    pilot.run(args)
                result, _ = verified_scr(args.output,"carbon","base-p1",fingerprint)
                self.assertEqual(result["ensemble_seed"], 17)
                self.assertFalse((args.output / "pilot.json").exists())

    def test_budget_counts_device_hours_and_launches_separately(self):
        cells = {"carbon": {"example": dict(dt_fs=1, ranks=2, seconds_per_step=0.5, launch_seconds=5)}}
        result = budget(cells, 8, 1)
        expected_hours = 8 * 2 * (500 + 5) / 3600
        self.assertAlmostEqual(result["total_GPU_hours"], expected_hours)
        self.assertAlmostEqual(result["serial_exclusive_node_days"], expected_hours / 2 / 24)
        self.assertEqual(result["total_chains"], 8)

    def test_nvt_linear_response_and_no_bracket(self):
        boxes = [dict(volume_A3=v, mean_pressure_GPa=2*(100-v)) for v in (99, 100, 101)]
        response = nvt_response(boxes)
        self.assertEqual(response["slopes_GPa_per_A3"], [-2, -2, -2])
        self.assertEqual(response["exploratory_bulk_GPa"], 200)
        self.assertEqual(response["exploratory_delta_P_GPa"], 0.1)
        for box in boxes:
            box["mean_pressure_GPa"] += 10
        self.assertIsNone(nvt_response(boxes)["exploratory_delta_P_GPa"])

    def test_clock_observer_rejects_unlocked_binary(self):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "gpumd"
            file.write_bytes(b"unlocked fixture")
            with self.assertRaisesRegex(ValueError, "pinned"):
                pilot.reference_command(file, file.parent, False)

    def test_equilibration_considers_each_quantity(self):
        samples = [Sample(2*i, 299 + i%3, i%5 - 2, 2 + i%7) for i in range(1, 17)]
        cuts = equilibration(samples)
        self.assertEqual(set(cuts), {"temperature_K", "pressure_GPa", "volume_A3", "squared_volume_deviation"})
        self.assertTrue(all(0 < c["ess"] <= 16 and c["first_retained_step"] % 2 == 0 for c in cuts.values()))
        with self.assertRaisesRegex(ValueError, "no measurable variation"):
            equilibration([samples[0]] * 16)
        with self.assertRaises(ValueError):
            equilibration(samples[:3])

    def test_rejects_wrong_dispatch_or_rank_mapping(self):
        log = ("DMGMD_MPI rank=0 world_size=2 cuda_uuid=0011 backend=CudaAware\n"
               "DMGMD_MPI rank=1 world_size=2 cuda_uuid=0022 backend=CudaAware\n"
               "DMGMD_DOMAIN mode=local-domain axis=y ranks=2\nDMGMD_DOMAIN_NPT mode=affine\n"
               "DMGMD_TIMING phase=run steps=16 seconds_max=2.1\n")
        args = (["GPU-0011", "GPU-0022"], "CudaAware", "affine", 16)
        self.assertEqual(pilot.candidate_evidence(log, *args)[1], 2.1)
        for old, new in (("local-domain", "replicated-full-fallback"), ("cuda_uuid=0022", "cuda_uuid=0011"),
                         ("mode=affine", "mode=rebuild"), ("steps=16", "steps=15"),
                         ("backend=CudaAware", "backend=HostStaged")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                pilot.candidate_evidence(log.replace(old, new), *args)


if __name__ == "__main__":
    unittest.main()
