#!/usr/bin/env python3
"""Validate single-GPU LJ potential against GPUMD 5.9.1."""
import argparse
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def run_engine(binary, workdir, device):
    binary = str(Path(binary).resolve())
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(device))
    res = subprocess.run([str(binary)], cwd=workdir, env=env, capture_output=True, text=True, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(f"{binary} failed in {workdir} (rc={res.returncode}):\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
    return res.stdout + res.stderr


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


def check_static_binary_and_cutoff(candidate, gpumd, device):
    # Binary Ar-Kr system testing:
    # 1) Non-identical pair order (Kr first, Ar second)
    # 2) Inside cutoff, outside cutoff, and right near cutoff boundary
    # 3) Cell-list path (large box: 32x32x32 A, rc=8.5 -> num_bins >= 6)
    pot = (
        "lj 2 Kr Ar\n"
        "0.0140 3.65 8.5\n"   # Kr-Kr
        "0.0120 3.52 7.5\n"   # Kr-Ar
        "0.0120 3.52 7.5\n"   # Ar-Kr
        "0.0104 3.40 6.5\n"   # Ar-Ar
    )
    # 8 atoms in 32x32x32 box:
    # pair (0,1) Kr-Ar at d=3.8 (<7.5, inside)
    # pair (0,2) Kr-Kr at d=8.49 (<8.5, just inside cutoff)
    # pair (0,3) Kr-Kr at d=8.51 (>8.5, just outside cutoff)
    # pair (4,5) Ar-Ar at d=3.6 (<6.5, inside)
    # pair (4,6) Ar-Ar at d=6.49 (<6.5, just inside)
    # pair (4,7) Ar-Ar at d=6.51 (>6.5, just outside)
    model = (
        '8\n'
        'pbc="T T T" Lattice="32 0 0 0 32 0 0 0 32" Properties=species:S:1:pos:R:3:vel:R:3\n'
        'Kr 2.0 2.0 2.0 0 0 0\n'
        'Ar 5.8 2.0 2.0 0 0 0\n'
        'Kr 2.0 10.49 2.0 0 0 0\n'
        'Kr 2.0 2.0 10.51 0 0 0\n'
        'Ar 18.0 18.0 18.0 0 0 0\n'
        'Ar 21.6 18.0 18.0 0 0 0\n'
        'Ar 18.0 24.49 18.0 0 0 0\n'
        'Ar 18.0 18.0 24.51 0 0 0\n'
    )
    run_in = (
        'potential lj.txt\n'
        'time_step 0\n'
        'ensemble nve\n'
        'dump_thermo 1\n'
        'dump_xyz 1 dump.xyz precision double force potential virial\n'
        'run 1\n'
    )
    with TemporaryDirectory(prefix='dmgmd-lj-static-') as tmp:
        d_cand = Path(tmp) / 'cand'
        d_ref = Path(tmp) / 'ref'
        for d in (d_cand, d_ref):
            d.mkdir()
            (d / 'lj.txt').write_text(pot)
            (d / 'model.xyz').write_text(model)
            (d / 'run.in').write_text(run_in)
        run_engine(candidate, d_cand, device)
        run_engine(gpumd, d_ref, device)

        tc = parse_thermo(d_cand / 'thermo.out')
        tr = parse_thermo(d_ref / 'thermo.out')
        assert len(tc) == len(tr) == 1
        # thermo columns: T, K, U, Px, Py, Pz, Pyz, Pxz, Pxy, ...
        du = abs(tc[0][2] - tr[0][2])
        dp = max_diff(tc[0][3:9], tr[0][3:9])

        fc = parse_xyz_frames(d_cand / 'dump.xyz')
        fr = parse_xyz_frames(d_ref / 'dump.xyz')
        assert len(fc) == len(fr) == 1
        max_df = 0.0
        max_dpe = 0.0
        max_dv = 0.0
        for (sc, vc), (sr, vr) in zip(fc[0][1], fr[0][1]):
            assert sc == sr
            # columns: pos(3), force(3), potential(1), virial(9) -> total 16 floats
            max_df = max(max_df, max_diff(vc[3:6], vr[3:6]))
            max_dpe = max(max_dpe, abs(vc[6] - vr[6]))
            max_dv = max(max_dv, max_diff(vc[7:16], vr[7:16]))

        print(f'[static_binary_cutoff] U_ref={tr[0][2]:.10e} dU={du:.3e} dP={dp:.3e} max_dF={max_df:.3e} max_dPE={max_dpe:.3e} max_dVir={max_dv:.3e}')
        assert du < 1e-6, f'U mismatch: {du}'
        assert dp < 1e-6, f'P/virial mismatch: {dp}'
        assert max_df < 1e-6, f'Force mismatch: {max_df}'
        assert max_dpe < 1e-6, f'Per-atom PE mismatch: {max_dpe}'
        assert max_dv < 1e-6, f'Per-atom virial mismatch: {max_dv}'


def make_fcc_ar(nx=4, ny=4, nz=4, a=5.256):
    basis = [(0, 0, 0), (0.5, 0.5, 0), (0.5, 0, 0.5), (0, 0.5, 0.5)]
    atoms = []
    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                for bx, by, bz in basis:
                    x = (ix + bx) * a
                    y = (iy + by) * a
                    z = (iz + bz) * a
                    # deterministic small velocities
                    idx = len(atoms)
                    vx = 0.002 * math.sin(idx * 1.1)
                    vy = 0.002 * math.cos(idx * 1.7)
                    vz = 0.002 * math.sin(idx * 2.3)
                    atoms.append(('Ar', x, y, z, vx, vy, vz))
    lx, ly, lz = nx * a, ny * a, nz * a
    lines = [
        str(len(atoms)),
        f'pbc="T T T" Lattice="{lx:.8f} 0 0 0 {ly:.8f} 0 0 0 {lz:.8f}" Properties=species:S:1:pos:R:3:vel:R:3',
    ]
    for sp, x, y, z, vx, vy, vz in atoms:
        lines.append(f'{sp} {x:.8f} {y:.8f} {z:.8f} {vx:.8f} {vy:.8f} {vz:.8f}')
    return '\n'.join(lines) + '\n'


def check_nve_thermo_traj_restart(candidate, gpumd, device):
    pot = 'lj 1 Ar\n0.01032 3.405 8.5\n'
    model = make_fcc_ar(4, 4, 4, 5.256)
    run_in = (
        'potential lj.txt\n'
        'time_step 1.0\n'
        'ensemble nve\n'
        'dump_thermo 5\n'
        'dump_xyz 10 dump.xyz precision double velocity force potential virial\n'
        'dump_restart 20\n'
        'run 20\n'
    )
    with TemporaryDirectory(prefix='dmgmd-lj-nve-') as tmp:
        d_cand = Path(tmp) / 'cand'
        d_ref = Path(tmp) / 'ref'
        for d in (d_cand, d_ref):
            d.mkdir()
            (d / 'lj.txt').write_text(pot)
            (d / 'model.xyz').write_text(model)
            (d / 'run.in').write_text(run_in)
        run_engine(candidate, d_cand, device)
        run_engine(gpumd, d_ref, device)

        tc = parse_thermo(d_cand / 'thermo.out')
        tr = parse_thermo(d_ref / 'thermo.out')
        assert len(tc) == len(tr) == 4
        max_dt = max(abs(c[0] - r[0]) for c, r in zip(tc, tr))
        max_du = max(abs(c[2] - r[2]) for c, r in zip(tc, tr))
        max_dp = max(max_diff(c[3:9], r[3:9]) for c, r in zip(tc, tr))

        fc = parse_xyz_frames(d_cand / 'dump.xyz')
        fr = parse_xyz_frames(d_ref / 'dump.xyz')
        assert len(fc) == len(fr) == 2
        max_dx = 0.0
        for frame_c, frame_r in zip(fc, fr):
            for (_, vc), (_, vr) in zip(frame_c[1], frame_r[1]):
                max_dx = max(max_dx, max_diff(vc[:3], vr[:3]))

        # Restart continuation test
        d_cont = Path(tmp) / 'cont'
        d_cont.mkdir()
        (d_cont / 'lj.txt').write_text(pot)
        (d_cont / 'model.xyz').write_text((d_cand / 'restart.xyz').read_text())
        (d_cont / 'run.in').write_text('potential lj.txt\ntime_step 1.0\nensemble nve\ndump_thermo 5\nrun 10\n')
        run_engine(candidate, d_cont, device)
        t_cont = parse_thermo(d_cont / 'thermo.out')
        assert len(t_cont) == 2

        print(f'[nve_20step] max_dT={max_dt:.3e} max_dU={max_du:.3e} max_dP={max_dp:.3e} max_dPos={max_dx:.3e} restart_rows={len(t_cont)}')
        assert max_dt < 1e-4, max_dt
        assert max_du < 1e-4, max_du
        assert max_dp < 1e-4, max_dp
        assert max_dx < 1e-5, max_dx


def check_box_shrink_neighbor_refresh(candidate, gpumd, device):
    # Two Ar atoms start at d = 7.6 A in a 32 A box with rc = 6.0 A (skin=1.0 -> build radius 7.0 A).
    # Initially the pair is OUTSIDE the initial Verlet build list (7.6 > 7.0), so U = 0.
    # Under strong isotropic compression (NPT Berendsen, high target pressure), the box shrinks
    # so d drops below 6.0 A. notify_box_changed() must rebuild the neighbor list so the pair
    # enters the interaction and produces non-zero potential energy matching GPUMD 5.9.1.
    pot = 'lj 1 Ar\n0.01032 3.405 6.0\n'
    # Build a sparse 8-atom cubic lattice with spacing 7.6 A in 15.2^3? No, use 30.4^3 box with 4x4x4=64 atoms
    # spaced at 7.6 A (> rc+skin = 7.0 A). Wait: if U=0 and T=10K, P_kin > 0, target P = 50 GPa -> box shrinks!
    a = 7.6
    atoms = []
    for ix in range(4):
        for iy in range(4):
            for iz in range(4):
                idx = len(atoms); atoms.append(('Ar', ix * a, iy * a, iz * a, 1e-4 * (1 if idx % 2 == 0 else -1), 0.0, 0.0))
    L = 4 * a
    lines = [str(len(atoms)), f'pbc="T T T" Lattice="{L:.6f} 0 0 0 {L:.6f} 0 0 0 {L:.6f}" Properties=species:S:1:pos:R:3:vel:R:3']
    for sp, x, y, z, vx, vy, vz in atoms:
        lines.append(f'{sp} {x:.6f} {y:.6f} {z:.6f} {vx} {vy} {vz}')
    model = '\n'.join(lines) + '\n'
    run_in = (
        'potential lj.txt\n'
        'time_step 1.0\n'
        'ensemble npt_ber 10 10 100 5.0 20.0 10\n'
        'dump_thermo 1\n'
        'run 35\n'
    )
    with TemporaryDirectory(prefix='dmgmd-lj-shrink-') as tmp:
        d_cand = Path(tmp) / 'cand'
        d_ref = Path(tmp) / 'ref'
        for d in (d_cand, d_ref):
            d.mkdir()
            (d / 'lj.txt').write_text(pot)
            (d / 'model.xyz').write_text(model)
            (d / 'run.in').write_text(run_in)
        run_engine(candidate, d_cand, device)
        run_engine(gpumd, d_ref, device)
        tc = parse_thermo(d_cand / 'thermo.out')
        tr = parse_thermo(d_ref / 'thermo.out')
        assert len(tc) == len(tr) == 35
        assert abs(tc[0][2]) < 1e-12, f'Expected initial U=0 outside cutoff, got {tc[0][2]}'
        # Verify final step has entered cutoff (U != 0) and matches GPUMD
        assert abs(tc[-1][2]) > 1e-3, f'Expected non-zero U after box shrink, got {tc[-1][2]}'
        max_du = max(abs(c[2] - r[2]) for c, r in zip(tc, tr))
        print(f'[box_shrink] U_step1={tc[0][2]:.3e} U_step35_cand={tc[-1][2]:.8e} U_step35_ref={tr[-1][2]:.8e} max_dU={max_du:.3e}')
        assert max_du < 1e-5, f'Box shrink U mismatch: {max_du}'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--candidate', required=True)
    parser.add_argument('--gpumd', default='/opt/envdeploy/apps/gpumd/5.9.1/bin/gpumd')
    parser.add_argument('--device', type=int, default=0)
    args = parser.parse_args()

    check_static_binary_and_cutoff(args.candidate, args.gpumd, args.device)
    check_nve_thermo_traj_restart(args.candidate, args.gpumd, args.device)
    check_box_shrink_neighbor_refresh(args.candidate, args.gpumd, args.device)
    print('ALL LJ VALIDATION CHECKS PASSED')


if __name__ == '__main__':
    main()
