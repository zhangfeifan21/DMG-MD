"""Exercise the user-visible command line on a login node with no GPU or job input."""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

candidate = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as directory:
    def invoke(*args):
        return subprocess.run(
            [candidate, *args], cwd=directory, timeout=15, text=True, capture_output=True,
            env={**os.environ, "CUDA_VISIBLE_DEVICES": "", "OMPI_MCA_pml": "unavailable"},
        )

    help_text = invoke("--help")
    assert help_text.returncode == 0, help_text.stderr
    for token in ("run.in", "model.xyz", "mpirun", "--probe-mpi-environment", "--version"):
        assert token in help_text.stdout, help_text.stdout
    assert not list(Path(directory).iterdir())
    version = invoke("--version")
    assert version.returncode == 0, version.stderr
    assert version.stdout.startswith("dmg-md "), version.stdout
    assert re.search(r"\bsource_sha256=[0-9a-f]{64}\b", version.stdout), version.stdout
    assert not list(Path(directory).iterdir())
    assert version.stdout == Path(sys.argv[2]).read_text()
    for args in (("--bad-option",), ("--help", "--version"), ("--probe-mpi-environment", "extra")):
        invalid = invoke(*args)
        assert invalid.returncode == 2, (args, invalid.stderr)
        assert "Usage:" in invalid.stderr and args[-1] in invalid.stderr, invalid.stderr
    assert not list(Path(directory).iterdir())
