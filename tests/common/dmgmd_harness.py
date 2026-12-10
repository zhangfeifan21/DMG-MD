"""Shared DMG-MD test driver helpers: thermo.out parsing, domain log parsing, and MPI launch."""
from __future__ import annotations

import math
import os
import subprocess
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence


DEFAULT_THERMO_COLUMNS = 18


def parse_key_value_line(line: str) -> Dict[str, str]:
    """Parse a space-delimited DMGMD_* stdout record into a key-value dict."""
    fields: Dict[str, str] = {}
    for token in line.split()[1:]:
        if "=" in token:
            key, value = token.split("=", 1)
            fields[key] = value
    return fields


def parse_domain_records(stdout: str, prefix: str = "DMGMD_DOMAIN ") -> List[Dict[str, str]]:
    """Return parsed key-value dicts for all stdout lines starting with prefix."""
    return [
        parse_key_value_line(line)
        for line in stdout.splitlines()
        if line.startswith(prefix)
    ]


def parse_domain_mode(stdout: str) -> Dict[str, str]:
    """Extract the unique DMGMD_DOMAIN record from stdout."""
    records = parse_domain_records(stdout, "DMGMD_DOMAIN ")
    if len(records) != 1:
        raise ValueError(f"expected exactly 1 DMGMD_DOMAIN record, found {len(records)}")
    return records[0]


def read_thermo_rows(
    path: Path,
    *,
    columns: int = DEFAULT_THERMO_COLUMNS,
    strict: bool = True,
) -> List[List[float]]:
    """Read numeric rows from a GPUMD/DMG-MD thermo.out file."""
    rows: List[List[float]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        fields = line.split()
        if not fields:
            continue
        if len(fields) != columns:
            if strict and (fields[0][0].isdigit() or fields[0][0] in "+-."):
                raise ValueError(
                    f"{path}:{line_number}: numeric-looking thermo row has {len(fields)} columns (expected {columns})"
                )
            continue
        try:
            row = [float(value) for value in fields]
        except ValueError:
            if strict and (fields[0][0].isdigit() or fields[0][0] in "+-."):
                raise ValueError(f"{path}:{line_number}: malformed numeric thermo row")
            continue
        if strict and not all(math.isfinite(value) for value in row):
            raise ValueError(f"{path}:{line_number}: non-finite thermo value")
        rows.append(row)
    return rows


def count_thermo_rows(path: Path, *, columns: int = DEFAULT_THERMO_COLUMNS) -> int:
    """Count valid numeric thermo.out rows without raising on truncated/comment lines."""
    return len(read_thermo_rows(path, columns=columns, strict=False))


def build_mpirun_command(
    candidate: Path,
    ranks: int,
    *,
    mpirun: str = "mpirun",
    extra_mpi_args: Sequence[str] = (),
    candidate_args: Sequence[str] = (),
) -> List[str]:
    """Build a standard mpirun invocation for dmg-md."""
    return [mpirun, *extra_mpi_args, "-np", str(ranks), str(candidate), *candidate_args]


def run_dmgmd_mpi(
    candidate: Path,
    workdir: Path,
    ranks: int,
    *,
    devices: Optional[Sequence[int]] = None,
    env_overrides: Optional[Mapping[str, str]] = None,
    mpirun: str = "mpirun",
    extra_mpi_args: Sequence[str] = (),
    candidate_args: Sequence[str] = (),
    timeout: Optional[float] = None,
) -> subprocess.CompletedProcess[str]:
    """Execute dmg-md under mpirun with optional CUDA_VISIBLE_DEVICES and env overrides."""
    env = os.environ.copy()
    if devices is not None:
        env["CUDA_VISIBLE_DEVICES"] = ",".join(str(d) for d in devices)
    if env_overrides:
        env.update(env_overrides)
    cmd = build_mpirun_command(
        candidate,
        ranks,
        mpirun=mpirun,
        extra_mpi_args=extra_mpi_args,
        candidate_args=candidate_args,
    )
    return subprocess.run(
        cmd,
        cwd=str(workdir),
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
