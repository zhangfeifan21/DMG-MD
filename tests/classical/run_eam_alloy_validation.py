#!/usr/bin/env python3
"""Validate single-GPU EAM/alloy potential against GPUMD 5.9.1."""
import argparse
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def run_engine(binary, workdir, device, expect_fail=False):
    binary = str(Path(binary).resolve())
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(device))
    res = subprocess.run([binary], cwd=workdir, env=env, capture_output=True, text=True, timeout=120)
    log = res.stdout + res.stderr
    if expect_fail:
        if res.returncode == 0:
            raise RuntimeError(f"Expected failure for {binary} in {workdir}, but exited 0:\n{log}")
        return res.returncode, log
    if res.returncode != 0:
        raise RuntimeError(f"{binary} failed in {workdir} (rc={res.returncode}):\n{log}")
    return res.returncode, log


def parse_thermo(path):
    rows = []
    for line in Path(path).read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            rows.append([float(x) for x in line.split()])
    return rows


def parse_xyz_frames(path):
    lines = Path(path).read_text().splitlines()
    frames = []
    i = 0
    while i < len(lines):
        if not lines[i].strip():
            i += 1
            continue
        n = int(lines[i].strip())
        header = lines[i + 1]
        atoms = []
        for k in range(n):
            parts = lines[i + 2 + k].split()
            atoms.append((parts[0], [float(x) for x in parts[1:]]))
        frames.append((header, atoms))
        i += 2 + n
    return frames


def max_diff(a, b):
    return max(abs(x - y) for x, y in zip(a, b))


def extract_pure_cu_setfl(cuni_path: Path) -> str:
    """Extract a valid single-element pure Cu GPUMD eam/alloy setfl from CuNi.eam.alloy."""
    lines = cuni_path.read_text().splitlines()
    # Header: lines 0..2 comments, line 3 "2 Cu Ni", line 4 "nrho drho nr dr rc"
    grid = lines[4].split()
    nrho = int(grid[0])
    nr = int(grid[2])
    out = [
        "eam/alloy 1 Cu",
        lines[1],
        lines[2],
        "1 Cu",
        lines[4],
    ]
    # Read element 0 (Cu): info line + F(rho) + rho(r), then skip element 1 (Ni), then read Cu-Cu phi(r)
    idx = 5
    def read_block(nvals):
        nonlocal idx
        block = []
        cnt = 0
        while cnt < nvals:
            toks = lines[idx].split()
            block.append(lines[idx])
            cnt += len(toks)
            idx += 1
        return block

    cu_info = lines[idx]; idx += 1
    cu_F = read_block(nrho)
    cu_rho = read_block(nr)
    # skip Ni
    idx += 1  # Ni info
    _ = read_block(nrho)
    _ = read_block(nr)
    # first pair block is Cu-Cu (i=0, j=0)
    cu_cu_phi = read_block(nr)

    out.append(cu_info)
    out.extend(cu_F)
    out.extend(cu_rho)
    out.extend(cu_cu_phi)
    return "\n".join(out) + "\n"


def make_fcc(species_fn, nx=4, ny=4, nz=4, a=3.615, perturb=0.03):
    basis = [(0, 0, 0), (0.5, 0.5, 0), (0.5, 0, 0.5), (0, 0.5, 0.5)]
    atoms = []
    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                for bx, by, bz in basis:
                    idx = len(atoms)
                    x = (ix + bx) * a + perturb * math.sin(idx * 1.3)
                    y = (iy + by) * a + perturb * math.cos(idx * 1.9)
                    z = (iz + bz) * a + perturb * math.sin(idx * 2.7)
                    vx = 0.002 * math.sin(idx * 0.7)
                    vy = 0.002 * math.cos(idx * 1.1)
                    vz = 0.002 * math.sin(idx * 1.7)
                    atoms.append((species_fn(idx), x, y, z, vx, vy, vz))
    lx, ly, lz = nx * a, ny * a, nz * a
    lines = [
        str(len(atoms)),
        f'pbc="T T T" Lattice="{lx:.8f} 0 0 0 {ly:.8f} 0 0 0 {lz:.8f}" Properties=species:S:1:pos:R:3:vel:R:3',
    ]
    for sp, x, y, z, vx, vy, vz in atoms:
        lines.append(f"{sp} {x:.8f} {y:.8f} {z:.8f} {vx:.8f} {vy:.8f} {vz:.8f}")
    return "\n".join(lines) + "\n"


def compare_static_and_traj(name, pot_text, model_text, candidate, gpumd, device, extra_pot_arg=""):
    # 1) Static per-atom energy, force, virial
    run_static = (
        f"potential pot.eam.alloy{extra_pot_arg}\n"
        "time_step 0\n"
        "ensemble nve\n"
        "dump_thermo 1\n"
        "dump_xyz 1 dump.xyz precision double force potential virial\n"
        "run 1\n"
    )
    with TemporaryDirectory(prefix=f"dmgmd-eam-{name}-static-") as tmp:
        d_c, d_r = Path(tmp) / "cand", Path(tmp) / "ref"
        for d in (d_c, d_r):
            d.mkdir()
            (d / "pot.eam.alloy").write_text(pot_text)
            (d / "model.xyz").write_text(model_text)
            (d / "run.in").write_text(run_static)
        run_engine(candidate, d_c, device)
        run_engine(gpumd, d_r, device)
        tc, tr = parse_thermo(d_c / "thermo.out"), parse_thermo(d_r / "thermo.out")
        du = abs(tc[0][2] - tr[0][2])
        dp = max_diff(tc[0][3:9], tr[0][3:9])
        fc, fr = parse_xyz_frames(d_c / "dump.xyz"), parse_xyz_frames(d_r / "dump.xyz")
        max_df = max_dpe = max_dv = 0.0
        for (sc, vc), (sr, vr) in zip(fc[0][1], fr[0][1]):
            assert sc == sr
            max_df = max(max_df, max_diff(vc[3:6], vr[3:6]))
            max_dpe = max(max_dpe, abs(vc[6] - vr[6]))
            max_dv = max(max_dv, max_diff(vc[7:16], vr[7:16]))
        print(f"[{name}:static] U_ref={tr[0][2]:.8e} dU={du:.3e} dP={dp:.3e} max_dF={max_df:.3e} max_dPE={max_dpe:.3e} max_dVir={max_dv:.3e}")
        assert du < 1e-4, du
        assert dp < 1e-4, dp
        assert max_df < 1e-5, max_df
        assert max_dpe < 1e-5, max_dpe
        assert max_dv < 1e-5, max_dv

    # 2) Short trajectory with NPT box change (tests neighbor refresh after box scaling)
    run_npt = (
        f"potential pot.eam.alloy{extra_pot_arg}\n"
        "time_step 1.0\n"
        "ensemble npt_ber 300 300 100 5.0 100.0 10\n"
        "dump_thermo 5\n"
        "dump_xyz 10 dump.xyz precision double velocity force\n"
        "run 20\n"
    )
    with TemporaryDirectory(prefix=f"dmgmd-eam-{name}-npt-") as tmp:
        d_c, d_r = Path(tmp) / "cand", Path(tmp) / "ref"
        for d in (d_c, d_r):
            d.mkdir()
            (d / "pot.eam.alloy").write_text(pot_text)
            (d / "model.xyz").write_text(model_text)
            (d / "run.in").write_text(run_npt)
        run_engine(candidate, d_c, device)
        run_engine(gpumd, d_r, device)
        tc, tr = parse_thermo(d_c / "thermo.out"), parse_thermo(d_r / "thermo.out")
        max_dt = max(abs(c[0] - r[0]) for c, r in zip(tc, tr))
        max_du = max(abs(c[2] - r[2]) for c, r in zip(tc, tr))
        max_dp = max(max_diff(c[3:9], r[3:9]) for c, r in zip(tc, tr))
        fc, fr = parse_xyz_frames(d_c / "dump.xyz"), parse_xyz_frames(d_r / "dump.xyz")
        max_dx = 0.0
        for f1, f2 in zip(fc, fr):
            for (_, v1), (_, v2) in zip(f1[1], f2[1]):
                max_dx = max(max_dx, max_diff(v1[:3], v2[:3]))
        print(f"[{name}:npt_20step] max_dT={max_dt:.3e} max_dU={max_du:.3e} max_dP={max_dp:.3e} max_dPos={max_dx:.3e}")
        assert max_dt < 1e-3, max_dt
        assert max_du < 1e-3, max_du
        assert max_dp < 1e-3, max_dp
        assert max_dx < 1e-4, max_dx


def check_exact_capacity_and_overflow(pot_text, candidate, gpumd, device):
    # Perfect unperturbed 4x4x4 FCC Cu (a=3.615 A): every atom has the exact same neighbor count
    # within rc + skin = 5.71575 + 1.0 = 6.71575 A.
    # For FCC with a=3.615, shells within 6.71575 A:
    # d1 = a/sqrt(2) = 2.556 (12), d2 = a = 3.615 (6), d3 = a*sqrt(1.5) = 4.427 (24),
    # d4 = a*sqrt(2) = 5.112 (12), d5 = a*sqrt(2.5) = 5.716 (24), d6 = a*sqrt(3) = 6.261 (8),
    # d7 = a*sqrt(3.5) = 6.763 (>6.71575) -> exact count = 12+6+24+12+24+8 = 86!
    model = make_fcc(lambda i: "Cu", 5, 5, 5, a=3.615, perturb=0.0)
    exact_cap = 86
    # 1) Exact capacity: max_neighbor = 86 must succeed and match GPUMD (max_neighbor=400)
    run_exact = (
        f"potential pot.eam.alloy {exact_cap}\n"
        "time_step 0\n"
        "ensemble nve\n"
        "dump_thermo 1\n"
        "run 1\n"
    )
    run_ref = (
        "potential pot.eam.alloy 400\n"
        "time_step 0\n"
        "ensemble nve\n"
        "dump_thermo 1\n"
        "run 1\n"
    )
    with TemporaryDirectory(prefix="dmgmd-eam-cap-") as tmp:
        d_c, d_r = Path(tmp) / "exact", Path(tmp) / "ref"
        for d, r_in in ((d_c, run_exact), (d_r, run_ref)):
            d.mkdir()
            (d / "pot.eam.alloy").write_text(pot_text)
            (d / "model.xyz").write_text(model)
            (d / "run.in").write_text(r_in)
        run_engine(candidate, d_c, device)
        run_engine(gpumd, d_r, device)
        tc, tr = parse_thermo(d_c / "thermo.out"), parse_thermo(d_r / "thermo.out")
        du = abs(tc[0][2] - tr[0][2])
        print(f"[exact_capacity={exact_cap}] U_cand={tc[0][2]:.8e} U_ref={tr[0][2]:.8e} dU={du:.3e}")
        assert du < 1e-4, du

        # 2) Overflow: max_neighbor = 85 must fail BEFORE force evaluation (no thermo.out written)
        d_ov = Path(tmp) / "overflow"
        d_ov.mkdir()
        (d_ov / "pot.eam.alloy").write_text(pot_text)
        (d_ov / "model.xyz").write_text(model)
        (d_ov / "run.in").write_text(run_exact.replace(f" {exact_cap}", f" {exact_cap - 1}"))
        rc, log = run_engine(candidate, d_ov, device, expect_fail=True)
        assert "overflow" in log.lower(), log
        assert not (d_ov / "thermo.out").exists() or len(parse_thermo(d_ov / "thermo.out")) == 0, "thermo.out should not contain any data rows on overflow"
        print(f"[overflow_cap={exact_cap - 1}] rc={rc} diagnostic_ok=True")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--gpumd", default="/opt/envdeploy/apps/gpumd/5.9.1/bin/gpumd")
    parser.add_argument("--cuni-potential", default="/opt/envdeploy/src/GPUMD-5.9.1/potentials/eam/CuNi.eam.alloy")
    parser.add_argument("--device", type=int, default=0)
    args = parser.parse_args()

    cuni_text = Path(args.cuni_potential).read_text()
    cu_text = extract_pure_cu_setfl(Path(args.cuni_potential))

    model_cu = make_fcc(lambda i: "Cu", 4, 4, 4, a=3.615, perturb=0.03)
    model_cuni = make_fcc(lambda i: "Cu" if i % 2 == 0 else "Ni", 4, 4, 4, a=3.57, perturb=0.03)

    compare_static_and_traj("pure_Cu", cu_text, model_cu, args.candidate, args.gpumd, args.device)
    compare_static_and_traj("CuNi_alloy", cuni_text, model_cuni, args.candidate, args.gpumd, args.device)
    check_exact_capacity_and_overflow(cu_text, args.candidate, args.gpumd, args.device)
    print("ALL EAM/ALLOY VALIDATION CHECKS PASSED")


if __name__ == "__main__":
    main()
