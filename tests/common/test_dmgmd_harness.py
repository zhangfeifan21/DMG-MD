#!/usr/bin/env python3
"""Unit tests for tests/common/dmgmd_harness.py."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import (
    build_mpirun_command,
    count_thermo_rows,
    parse_domain_mode,
    parse_domain_records,
    parse_key_value_line,
    read_thermo_rows,
)


class HarnessTests(unittest.TestCase):
    def test_parse_domain_mode_and_records(self) -> None:
        stdout = (
            "header\n"
            "DMGMD_DOMAIN mode=local-domain ranks=4 axis=0\n"
            "DMGMD_DOMAIN_SUMMARY rank=0 owned=100\n"
            "DMGMD_DOMAIN_SUMMARY rank=1 owned=100\n"
        )
        mode = parse_domain_mode(stdout)
        self.assertEqual(mode["mode"], "local-domain")
        self.assertEqual(mode["ranks"], "4")
        summaries = parse_domain_records(stdout, "DMGMD_DOMAIN_SUMMARY ")
        self.assertEqual(len(summaries), 2)
        self.assertEqual(parse_key_value_line("DMGMD_TEST a=1 b=two"), {"a": "1", "b": "two"})
        with self.assertRaises(ValueError):
            parse_domain_mode("no domain line here\n")

    def test_read_and_count_thermo_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            thermo = Path(tmp) / "thermo.out"
            valid_row = " ".join(str(float(i)) for i in range(18))
            thermo.write_text(f"# header comment\n{valid_row}\n{valid_row}\n", encoding="utf-8")
            rows = read_thermo_rows(thermo, strict=True)
            self.assertEqual(len(rows), 2)
            self.assertEqual(len(rows[0]), 18)
            self.assertEqual(count_thermo_rows(thermo), 2)

            bad = Path(tmp) / "bad_thermo.out"
            bad.write_text("1.0 2.0 3.0\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_thermo_rows(bad, strict=True)
            self.assertEqual(count_thermo_rows(bad), 0)

    def test_build_mpirun_command(self) -> None:
        cmd = build_mpirun_command(Path("/bin/dmg-md"), 4, extra_mpi_args=("--bind-to", "none"))
        self.assertEqual(cmd, ["mpirun", "--bind-to", "none", "-np", "4", "/bin/dmg-md"])


if __name__ == "__main__":
    unittest.main()
