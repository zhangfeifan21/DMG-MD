"""Describe ticket 09 on L20 and reproduce the historical pilot registration."""

import argparse
import json


def groups():
    """Historical pilot grid, also used to replay archived jobs and quotes."""
    rows = {}
    for grid in ("base", "half"):
        rows[f"{grid}-gpumd"] = ("gpumd", grid, 1, None, None)
        rows[f"{grid}-p1"] = ("dmgmd", grid, 1, "HostStaged", "off")
        for ranks in (2, 4):
            for backend in ("HostStaged", "CudaAware"):
                for mode in ("affine", "rebuild"):
                    if grid == "half" and (ranks, backend, mode) not in (
                        (2, "HostStaged", "affine"), (4, "CudaAware", "affine")
                    ):
                        continue
                    rows[f"{grid}-p{ranks}-{backend}-{mode}"] = ("dmgmd", grid, ranks, backend, mode)
    for ratio in ("0.99", "1.00", "1.01"):
        rows[f"nvt-{ratio}"] = ("gpumd", "half", 1, None, None)
    return rows


def comparisons():
    """Historical 103-item design used by the pilot analysis."""
    records = []

    def add(family, group, metric, reference, bounds):
        records.append(dict(family=family, group=group, metric=metric,
                            reference=reference, bounds=bounds))

    difference_metrics = {"temperature_difference_K": [-6, 6],
                          "pressure_difference_GPa": ["-delta_P", "+delta_P"],
                          "relative_mean_volume_difference": [-0.0025, 0.0025],
                          "volume_variance_ratio": [0.85, 1.15]}
    for group, (engine, grid, _, _, _) in groups().items():
        if group.startswith("nvt-"):
            add("nvt", group, "temperature_K", None, [294, 306])
            continue
        add(grid, group, "temperature_K", None, [294, 306])
        add(grid, group, "pressure_GPa", None, ["-delta_P", "+delta_P"])
        if engine == "dmgmd":
            for metric, bounds in difference_metrics.items():
                add(grid, group, metric, f"{grid}-gpumd", bounds)
            add(grid, group, "volume_variance_ratio", "nvt-slope-envelope", [0.85, 1.15])
            if grid == "half":
                for metric, bounds in difference_metrics.items():
                    add("cross", group.replace("half-", "base-", 1), metric, group, bounds)
    return records


PRESSURE_MARGIN_GPA = {"carbon": 0.100, "water": 0.003, "copper": 0.100}


ORIGINAL_PLAN_C = "L20-C"
CURRENT_PLAN_C = "L20-C-v2"


def l20_plan_c(material, protocol=CURRENT_PLAN_C):
    if protocol not in (ORIGINAL_PLAN_C, CURRENT_PLAN_C):
        raise ValueError(f"unknown ticket 09 protocol: {protocol}")
    margin = PRESSURE_MARGIN_GPA[material]
    selected = {name: group for name, group in groups().items()
                if group[4] in ("off", "affine") or name in ("base-gpumd", "half-gpumd")}
    limits = {"temperature_difference_K": [-6, 6],
              "pressure_difference_GPa": [-margin, margin],
              "relative_mean_volume_difference": [-0.0025, 0.0025]}
    if protocol == ORIGINAL_PLAN_C:
        limits["volume_variance_ratio"] = [0.85, 1.15]
    direct = []
    step_pairs = []
    for name, (engine, grid, _, _, _) in selected.items():
        if grid == "half":
            step_pairs.append({"base": name.replace("half-", "base-", 1), "half": name})
        if engine == "dmgmd":
            for metric, bounds in limits.items():
                direct.append({"group": name, "reference": f"{grid}-gpumd",
                               "metric": metric, "bounds": bounds})
    return {"protocol": protocol, "material": material, "groups": selected,
            "comparisons": direct,
            "pairing": {"ensemble_seed": "observed_gpumd_uint32", "same_seed_within_pair": True,
                        "independent_seeds_between_replicates": True, "match_time_blocks": True},
            "diagnostics": {
                "timestep_pairs": step_pairs, "timestep_observables": list(limits),
                "physical_checks": ["absolute_temperature", "absolute_pressure", "density",
                                    "structure", "nvt_predicted_volume_variance"]},
            "sampling_design_status": "pending" if protocol == ORIGINAL_PLAN_C else "per_batch_registration", "minimum_effective_samples_per_observable": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--material", choices=PRESSURE_MARGIN_GPA, help="show one L20 plan C material")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--protocol", choices=(ORIGINAL_PLAN_C, CURRENT_PLAN_C),
                         help="select the registered L20 plan (default: L20-C-v2)")
    options.add_argument("--legacy-pilot", action="store_true", help="reproduce the original pilot design")
    args = parser.parse_args()
    protocol = args.protocol or CURRENT_PLAN_C
    if args.legacy_pilot and args.material:
        parser.error("--legacy-pilot describes the full historical pilot grid")
    if args.legacy_pilot:
        design = dict(groups=groups(), comparisons=comparisons(), family_alpha=0.05,
                      minimum_chains_per_group=8, minimum_complete_blocks_per_chain=32,
                      minimum_effective_samples_per_observable=1000, required_joint_power=0.9)
    elif args.material:
        design = l20_plan_c(args.material, protocol)
    else:
        design = {material: l20_plan_c(material, protocol) for material in PRESSURE_MARGIN_GPA}
    print(json.dumps(design, indent=2))


if __name__ == "__main__":
    main()
