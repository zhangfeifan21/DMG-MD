#!/usr/bin/env python3
"""Give each LAMMPS MPI rank exactly one selected GPU before KOKKOS starts."""

from __future__ import annotations

import argparse
import os
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--input", default="in.lmp")
    parser.add_argument("--rank-cpus", help="optional per-rank Linux CPU lists separated by semicolons")
    args = parser.parse_args()
    world_rank = int(os.environ["OMPI_COMM_WORLD_RANK"])
    local_rank = int(os.environ["OMPI_COMM_WORLD_LOCAL_RANK"])
    devices = os.environ["LAMMPS_RANK_GPU_UUIDS"].split(",")
    if not devices or any(not value.startswith("GPU-") for value in devices):
        raise SystemExit("LAMMPS_RANK_GPU_UUIDS must contain selected full GPU UUIDs")
    if not 0 <= local_rank < len(devices):
        raise SystemExit(f"local rank {local_rank} has no assigned GPU")
    selected = devices[local_rank]
    os.environ["CUDA_VISIBLE_DEVICES"] = selected
    os.environ["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"
    os.environ["OMP_NUM_THREADS"] = "1"
    placement = ""
    if args.rank_cpus:
        masks = args.rank_cpus.split(";")
        if len(masks) != len(devices):
            raise SystemExit("one CPU list is required for each selected GPU")
        cpus = {int(cpu) for cpu in masks[local_rank].split(",")}
        if not cpus <= os.sched_getaffinity(0):
            raise SystemExit("requested CPUs exceed MPI rank affinity")
        os.sched_setaffinity(0, cpus)
        actual = sorted(os.sched_getaffinity(0))
        nodes = sorted({int(node.name[4:]) for cpu in actual
                        for node in Path(f"/sys/devices/system/cpu/cpu{cpu}").glob("node[0-9]*")})
        placement = (f" pid={os.getpid()} cpus={','.join(map(str, actual))}"
                     f" numa={','.join(map(str, nodes))}")
    print(f"LAMMPS_GPU_BIND rank={world_rank} local_rank={local_rank} cuda_uuid={selected}{placement}",
          flush=True)
    binary = str(args.binary.resolve())
    os.execv(binary, [binary, "-k", "on", "g", "1", "-sf", "kk",
                      "-in", args.input, "-log", "none"])


if __name__ == "__main__":
    main()
