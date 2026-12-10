"""Compare SCR pilot trajectories in matched seed and time blocks."""
from collections import defaultdict
import math
import random
from three_material_scr_design import l20_plan_c
from three_material_scr_evidence import scr_record, verified_scr


def _moments(series, origin):
    volumes = [s.volume_A3 - origin for s in series]
    return (len(series), math.fsum(s.temperature_K for s in series),
            math.fsum(s.pressure_GPa for s in series), math.fsum(volumes),
            math.fsum(v*v for v in volumes))


def _sum(parts):
    return tuple(map(math.fsum, zip(*parts)))


def _contrast(candidate, reference, origin):
    def stats(moment):
        n, t, p, v, v2 = moment
        return t/n, p/n, origin + v/n, (v2 - v*v/n) / (n-1)
    a, b = stats(candidate), stats(reference)
    if b[3] <= 0:
        raise ValueError("reference volume variance must be positive")
    return {"temperature_difference_K": a[0]-b[0], "pressure_difference_GPa": a[1]-b[1],
            "relative_mean_volume_difference": a[2]/b[2]-1, "volume_variance_ratio": a[3]/b[3]}


def paired_window(chains, discard_frames=0, block_frames=None):
    """All moments use a common volume origin. Each draw keeps both engines together."""
    seeds = sorted(chains)
    lengths = {len(s) for pair in chains.values() for s in pair}
    if len(lengths) != 1 or discard_frames < 0 or (keep := lengths.pop() - discard_frames) < 2:
        raise ValueError("matched trajectories need a common window with at least two frames")
    origin = chains[seeds[0]][1][discard_frames].volume_A3
    size = keep if block_frames is None else block_frames
    if size < 1 or keep % size:
        raise ValueError("the retained window must contain whole paired blocks")
    blocks, per_seed = [], {}
    for seed in seeds:
        pair = chains[seed]
        parts = [tuple(_moments(s[i:i+size], origin) for s in pair)
                 for i in range(discard_frames, discard_frames+keep, size)]
        blocks.append(parts)
        per_seed[seed] = _contrast(*map(_sum, zip(*parts)), origin)
    flat = [b for chain in blocks for b in chain]
    estimate = _contrast(*map(_sum, zip(*flat)), origin)
    result = dict(pairs=len(seeds), retained_frames_per_chain=keep, estimates=estimate, per_seed=per_seed)
    if block_frames is None:
        return result
    if len(seeds) < 2 or keep // size < 2:
        raise ValueError("paired pilot interval requires two seeds and two complete blocks per seed")
    # Shared references and matching replicate sets receive the same draws across configurations.
    rng = random.Random(20261203)
    draws = {key: [] for key in estimate}
    for _ in range(3000):
        chosen = []
        for parts in rng.choices(blocks, k=len(seeds)):
            chosen.extend(rng.choices(parts, k=len(parts)))
        for k, x in _contrast(*map(_sum, zip(*chosen)), origin).items():
            draws[k].append(x)
    # Equal-tailed empirical percentiles for 3,000 equally weighted replicates.
    result["paired_marginal_95"] = {}
    for key, values in draws.items():
        values.sort()
        result["paired_marginal_95"][key] = [values[74], values[2924]]
    result["block_frames"] = block_frames
    return result


def summarize_pairs(paths, discard_frames=0, block_frames=None):
    chains, identities, shared, sources = defaultdict(dict), {}, {}, defaultdict(list)
    for ref_path, cand_path in paths:
        identity = scr_record(cand_path)
        material, group = identity["material"], identity["group"]
        plan = l20_plan_c(material)
        if group not in plan["groups"] or plan["groups"][group][0] != "dmgmd":
            raise ValueError(f"unregistered plan C candidate in {cand_path}")
        grid = plan["groups"][group][1]
        ref, rs = verified_scr(ref_path, material, grid + "-gpumd")
        cand, cs = verified_scr(cand_path, material, group)
        seed = ref["ensemble_seed"]
        if cand["ensemble_seed"] != seed:
            raise ValueError("different ensemble seeds cannot form an SCR pair")
        if (cand.get("reference_thermo_sha256", ref["thermo_sha256"]) != ref["thermo_sha256"]
                or any(cand[k] != ref[k] for k in ("atoms","steps","stride","dt_fs","run_in_sha256"))
                or any(cand["frozen_inputs"][f] != ref["frozen_inputs"][f] for f in ("model.xyz","nep.txt"))):
            raise ValueError("candidate and reference have different inputs, outputs or schedules")
        key = (material, group)
        if seed in chains[key]:
            raise ValueError(f"duplicate replicate seed {seed} in {group}")
        config = (cand["binary_sha256"], cand["steps"], cand["stride"], cand["dt_fs"], cand["atoms"], cand["frozen_inputs"]["nep.txt"])
        if identities.setdefault(key, config) != config:
            raise ValueError(f"mixed candidate binaries or schedules in {group}")
        source = (ref["thermo_sha256"], ref["run_in_sha256"], ref["frozen_inputs"]["model.xyz"])
        if shared.setdefault((material, grid, seed), source) != source:
            raise ValueError("shared GPUMD reference differs between candidate configurations")
        chains[key][seed] = (cs, rs)
        sources[key].append(dict(seed=seed, reference=str(ref_path), candidate=str(cand_path),
                                 model_sha256=source[2], reference_thermo_sha256=source[0],
                                 candidate_thermo_sha256=cand["thermo_sha256"]))
    if not chains:
        raise ValueError("at least one completed SCR pair is required")
    report = {}
    for (material, group), pairs in chains.items():
        row = paired_window(pairs, discard_frames, block_frames)
        row["sources"] = sources[material,group]
        report.setdefault(material, {})[group] = row
    return dict(stage="paired-pilot", formal_chains=0, discarded_frames=discard_frames, materials=report)
