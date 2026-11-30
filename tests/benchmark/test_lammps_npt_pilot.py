"""Regression checks for the GPUMD and MatPL Berendsen qualification."""

from pathlib import Path
import tempfile
import unittest

import lammps_npt_pilot as pilot


class BerendsenTests(unittest.TestCase):
    @staticmethod
    def window(base, drift=0, temp=300, pressure=0):
        return [
            (temp, pressure, base + offset) for offset in ([-drift / 2] * 20 + [drift / 2] * 20)
        ]

    def test_matched_volume_response_and_rate_have_separate_limits(self):
        limits = pilot.freeze_windows(
            [self.window(1e6 + i, temp=300 + i / 10, pressure=i / 100) for i in (-2, 0, 2)]
        )
        self.assertEqual(limits["paired_volume_change_limit_A3"], 8)
        reference = self.window(1e6, -20)
        for ref, candidate, expected in (
            (reference, self.window(1e6, -19), "ELIGIBLE_FOR_PAIRED_TIMING"),
            (reference, self.window(1e6, 20), "NOT_APPLICABLE"),
            (reference, self.window(1e6, -20, temp=305), "NOT_APPLICABLE"),
            (reference, self.window(1e6, -101), "NOT_APPLICABLE"),
            (self.window(1e6, -101), self.window(1e6, -101), "INCONCLUSIVE"),
        ):
            with self.subTest(status=expected):
                result = pilot.compare_windows(limits, ref, candidate, -1, -1, -0.01)
                self.assertEqual(pilot.paired_timing_status(result)[0], expected)
        self.assertFalse(
            pilot.compare_windows(limits, reference, reference, -1, 1, -0.01)["passed"]
        )

    def test_each_half_must_match_even_if_mean_and_change_pass(self):
        limits = pilot.freeze_windows(
            [self.window(1e6 + i, temp=300 + i, pressure=i / 100) for i in (-1, 0, 1)]
        )
        array = self.window(1e6 + 1.5, 2)
        result = pilot.compare_windows(limits, self.window(1e6), array, 1, 1, 1)
        self.assertTrue(all(result["criteria"]["platform_differences"]))
        self.assertTrue(result["criteria"]["paired_volume_change"])
        self.assertEqual(result["criteria"]["half_volume_offsets"], [True, False])
        self.assertFalse(result["passed"])

    def test_invalid_or_degenerate_calibration_is_inconclusive(self):
        for windows in ([self.window(1e6, pressure=1)] * 3, [self.window(1e6)] * 3):
            limits = pilot.freeze_windows(windows)
            self.assertFalse(limits["valid_calibration"])
            result = pilot.compare_windows(limits, windows[0], windows[0], 1, 1, 0.01)
            self.assertEqual(pilot.paired_timing_status(result)[0], "INCONCLUSIVE")

    def test_terminal_uses_registered_rate_and_preparation_fit(self):
        stable = [(300.0, 0.0, 1e6 + i) for i in range(50)]
        score = pilot.window_statistics(stable, terminal=True)
        self.assertTrue(score["stable"])
        self.assertAlmostEqual(score["relative_fitted_drift"], 49 / score["mean"][2])
        self.assertAlmostEqual(score["absolute_change_cap_A3"], score["mean"][2] * 0.00125)
        # Cancel both half means but make the fitted 5000-step drift exceed the budget.
        ramp = [(300.0, 0.0, 1e6 + (i % 25 - 12) * 250.0) for i in range(50)]
        result = pilot.window_statistics(ramp, terminal=True)
        self.assertEqual(result["signed_change_A3"], 0)
        self.assertGreater(result["relative_fitted_drift"], 0.0025)
        self.assertFalse(result["stable"])

    def test_long_confirmation_cannot_erase_a_short_paired_mismatch(self):
        criteria = {
            "valid_calibration": True,
            "direction": True,
            "platform_differences": [True] * 3,
            "half_volume_offsets": [True] * 2,
            "paired_volume_change": True,
            "reference_stable": False,
            "candidate_stable": False,
        }
        short = {"passed": False, "criteria": criteria}
        long = {
            "passed": True,
            "criteria": {**criteria, "reference_stable": True, "candidate_stable": True},
        }
        self.assertEqual(pilot.terminal_status(short, long)[0], "ELIGIBLE_FOR_PAIRED_TIMING")
        criteria["direction"] = False
        self.assertNotEqual(pilot.terminal_status(short, long)[0], "ELIGIBLE_FOR_PAIRED_TIMING")

    def test_short_thermo_keeps_step_one_and_converts_bar_to_gpa(self):
        def segment(steps):
            return (
                "Step Atoms Temp Press Volume KinEng\n"
                + "".join(
                    f"{n} 16 300 5000 {1000 + n} {24 * 300 * 8.617343e-5:.17g}\n" for n in steps
                )
                + "Loop time of 1\n"
            )

        log = segment((0, 1, 2)) + segment((2, 3, 4, 5))
        rows = pilot.read_lammps_thermo(log, 16, False)
        self.assertEqual(rows[1], (300, 0.5, 1001))
        self.assertEqual(sorted(rows), list(range(6)))
        with self.assertRaisesRegex(ValueError, "schedule"):
            pilot.read_lammps_thermo(log.replace("1 16 300 5000 1001", "ignored"), 16, False)

    def test_public_water_type_order_and_velocity_units(self):
        with tempfile.TemporaryDirectory() as tmp:
            xyz = Path(tmp) / "model.xyz"
            xyz.write_text(
                "2\nProperties=species:S:1:pos:R:3:mass:R:1:vel:R:3\n"
                "O 1 2 3 16 0.1 0 0\nH 2 1 1 1 0 0.2 0\n"
            )
            data = Path(tmp) / "data.lmp"
            contents = (
                "case\n2 atoms\n2 atom types\n0 8 xlo xhi\n0 9 ylo yhi\n0 10 zlo zhi\n"
                "Masses\n1 16 # O\n2 1 # H\nAtoms # atomic\n\n1 1 1 2 3\n2 2 2 1 1\n"
                "Velocities\n\n1 100 0 0\n2 0 200 0\n"
            )
            manifest = {
                "masses_amu": {"H": 1, "O": 16},
                "model": {"atoms": 2, "box_lengths_A": [8, 9, 10]},
            }
            species = ["O", "H"]
            data.write_text(contents)
            pilot.check_data(xyz, data, manifest, species)
            for old, new in (("2 0 200 0", "2 0 0.2 0"), ("1 1 1 2 3", "1 2 1 2 3")):
                with self.subTest(new=new), self.assertRaises(ValueError):
                    data.write_text(contents.replace(old, new))
                    pilot.check_data(xyz, data, manifest, species)

    def test_duplicate_rank_assignment_invalidates_pilot(self):
        log = (
            "LAMMPS_GPU_BIND rank=0 local_rank=0 cuda_uuid=GPU-0 pid=100 cpus=0 numa=0\n"
            "LAMMPS_GPU_BIND rank=1 local_rank=1 cuda_uuid=GPU-0 pid=101 cpus=1 numa=0\n"
        )
        cpu = {"by_gpu": {i: [{"cpus": [i], "numa": 0}] for i in range(2)}}
        with self.assertRaisesRegex(ValueError, "rank placement"):
            pilot.verify_ranks(Path("."), log, cpu, ["GPU-0", "GPU-1"])


if __name__ == "__main__":
    unittest.main()
