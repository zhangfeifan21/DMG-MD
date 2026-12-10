#!/usr/bin/env python3
from __future__ import annotations
"""Consolidated local-domain NPT runner, contract, migration, cache, and oracle unit tests."""

# --- Merged from test_domain_npt_runner.py ---
import unittest
from run_domain_npt import check_route


class RouteTest(unittest.TestCase):
    def test_local_requires_both_exact_records(self):
        check_route('DMGMD_DOMAIN mode=local-domain\nDMGMD_DOMAIN_NPT mode=affine\n', 2, 'affine')
        for log in ('DMGMD_DOMAIN mode=replicated-full-fallback\nDMGMD_DOMAIN_NPT mode=affine',
                    'DMGMD_DOMAIN mode=local-domain\n',
                    'DMGMD_DOMAIN mode=local-domain\nDMGMD_DOMAIN_NPT mode=rebuild'):
            with self.assertRaises(ValueError): check_route(log, 2, 'affine')

    def test_off_cannot_claim_local_npt(self):
        check_route('DMGMD_DOMAIN mode=replicated-full-fallback\n', 2, 'off')
        with self.assertRaises(ValueError):
            check_route('DMGMD_DOMAIN mode=local-domain\nDMGMD_DOMAIN_NPT mode=affine', 2, 'off')

# --- Merged from test_domain_npt_contracts_runner.py ---
"""CPU checks for the operational runner's generated input and fail-closed route."""
from tempfile import TemporaryDirectory
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace
import run_domain_npt as domain
import run_domain_npt_contracts as runner
import run_domain_npt_negatives as negatives
import run_domain_npt_pmpi as pmpi
import run_domain_npt_restarts as restarts
import run_domain_npt_stop_boundary as stop_boundary


class ContractInputTests(unittest.TestCase):
    def test_segments_have_explicit_transitions_and_output(self):
        text = runner.run_text('npt_ber', 'segments')
        self.assertEqual(text.count('dump_thermo 1'), 4)
        self.assertEqual(text.count('dump_xyz 1 '), 4)
        self.assertEqual(text.count('dump_restart 1'), 4)
        self.assertEqual([int(x.split()[1]) for x in text.splitlines() if x.startswith('run ')], [1, 2, 2, 2])
        self.assertIn('run 1\nensemble nve\n', text)
        self.assertTrue(text.endswith('run 2\n'))
        self.assertIn('velocity force potential virial', text)

    def test_fixed_box_only_changes_pressure_parameter(self):
        normal = runner.run_text('npt_scr', 'single')
        fixed = runner.run_text('npt_scr', 'fixed-box')
        self.assertEqual(normal.replace('0 425 200', '0 2001 200'), fixed)

    def test_late_unwrapped_starts_after_first_segment(self):
        text = runner.run_text('npt_ber', 'late-unwrapped')
        first, rest = text.split('run 1\n', 1)
        self.assertNotIn('unwrapped_position', first)
        self.assertEqual(rest.count('unwrapped_position'), 2)
        self.assertIn('ensemble nve\n', rest)

    def test_missing_output_frames_cannot_pass(self):
        frame = {'natoms': 2}
        with mock.patch.object(runner.baseline, 'parse_thermo', return_value=[{'rows': [[0]] * 7}]), \
             mock.patch.object(runner.baseline, 'parse_xyz', side_effect=[[frame], [frame]]):
            with self.assertRaisesRegex(ValueError, 'expected 7 thermo rows/frames'):
                runner.validate_outputs(Path('/fake'), 7)

    def test_output_validator_rejects_stale_restart_and_bad_time(self):
        props = [('species', 'S', 1), ('pos', 'R', 3), ('vel', 'R', 3),
                 ('forces', 'R', 3), ('energy_atom', 'R', 1), ('virial', 'R', 9)]
        frame = {'natoms': 1, 'fields': {'Time': '0.25', 'Lattice': '1 0 0 0 1 0 0 0 1'},
                 'properties': props, 'rows': [['C'] + ['1'] * 19]}
        restart = {'natoms': 1, 'fields': {'Lattice': '1 0 0 0 1 0 0 0 1'},
                   'properties': props[:3], 'rows': [['C'] + ['1'] * 6]}
        def check(end, saved):
            with mock.patch.object(runner.baseline, 'parse_thermo', return_value=[{'rows': [[0]]}]), \
                 mock.patch.object(runner.baseline, 'parse_xyz', side_effect=[[end], [saved], [{'natoms': 1}]]):
                return runner.validate_outputs(Path('/fake'), 1)
        self.assertTrue(check(frame, restart)['restart_matches_final'])
        stale = dict(restart, rows=[['C'] + ['2'] * 6])
        with self.assertRaisesRegex(ValueError, 'restart pos'): check(frame, stale)
        wrong = dict(frame, fields=dict(frame['fields'], Time='0.5'))
        with self.assertRaisesRegex(ValueError, 'wrong trajectory time'): check(wrong, restart)

    def test_restart_uses_restart_tolerance(self):
        calls = []
        with mock.patch.object(runner.baseline, 'DiffCollector') as collector, \
             mock.patch.object(runner.baseline, 'compare_thermo'), \
             mock.patch.object(runner.baseline, 'parse_xyz', return_value=[]), \
             mock.patch.object(runner.baseline, 'compare_xyz', side_effect=lambda *args: calls.append(args)):
            collector.return_value.stats = {}
            runner.compare(Path('/left'), Path('/right'), {})
        self.assertEqual([call[2]['kind'] for call in calls], ['xyz', 'restart'])

    def test_restart_freeze_checks_registered_metadata_and_input_set(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            candidate = root / "candidate"
            candidate.write_bytes(b"candidate")
            freeze_root = root / "freeze"
            restarts.freeze(candidate, freeze_root)
            frozen = restarts.load_freeze(candidate, freeze_root)
            freeze_path = freeze_root / "freeze.json"
            changes = {
                "files": {key: digest for key, digest in frozen["files"].items()
                          if key != restarts.MODEL},
                "seed": "9",
                "steps": 5,
                "tolerances": {**frozen["tolerances"], "velocity": {"atol": 1, "rtol": 1}},
            }
            for key, value in changes.items():
                with self.subTest(key=key):
                    restarts.save(freeze_path, {**frozen, key: value})
                    with self.assertRaisesRegex(ValueError, "freeze metadata"):
                        restarts.load_freeze(candidate, freeze_root)

            restarts.save(freeze_path, frozen)
            model = freeze_root / restarts.MODEL
            model.unlink()
            with self.assertRaisesRegex(ValueError, "file set"):
                restarts.load_freeze(candidate, freeze_root)
            model.write_bytes(b"different snapshot")
            with self.assertRaisesRegex(ValueError, "input bytes"):
                restarts.load_freeze(candidate, freeze_root)

    def test_nvt_template_rejects_missing_or_multiple_ensemble_commands(self):
        expected = restarts.run_text("nvt_nhc")
        self.assertIn("\nensemble nvt_nhc 300 300 40\n", expected)
        for template in ("ensemble npt_ber 300 300 40 0 425 201\nrun 4\n",
                         "ensemble npt_ber 300 300 40 0 425 200\nensemble nve\nrun 4\n"):
            with mock.patch.object(runner, "run_text", return_value=template), \
                 self.assertRaisesRegex(ValueError, "one frozen command"):
                restarts.run_text("nvt_nhc")

    def test_restart_reset_requires_each_controller_field_to_exceed_full_tolerance(self):
        def frame(velocity, lattice):
            return {"fields": {"Lattice": f"{lattice} 0 0 0 1 0 0 0 1"},
                    "properties": [("vel", "R", 3)], "rows": [[str(velocity), "0", "0"]]}

        args = SimpleNamespace(freeze=Path("/fixture"),
                               frozen={"tolerances": {category: {"atol": 0.2, "rtol": 0.1}
                                                      for category in ("velocity", "lattice")}})
        checkpoint_prefix = [frame(1.0, 1.0)] * restarts.STEPS
        continuation = checkpoint_prefix + [frame(1.0, 1.0)]

        def check(ensemble, velocity, lattice):
            with mock.patch.object(restarts, "launch"), mock.patch.object(restarts, "save"), \
                 mock.patch.object(restarts.baseline, "parse_xyz",
                                   side_effect=[checkpoint_prefix, continuation, [frame(velocity, lattice)]]):
                return restarts.reset_control(args, Path("/producer"), Path("/fresh"), ensemble,
                                              1, "HostStaged", Path("/uninterrupted"))

        for ensemble in ("nvt_nhc", "nvt_bdp", "npt_scr"):
            with self.subTest(ensemble=ensemble), self.assertRaisesRegex(ValueError, "vel"):
                check(ensemble, 1.25, 1.4)
        with self.assertRaisesRegex(ValueError, "Lattice"):
            check("npt_scr", 1.4, 1.25)
        self.assertEqual(check("nvt_nhc", 1.4, 1.0)["required_fields"], ("vel",))
        self.assertEqual(check("nvt_bdp", 1.4, 1.0)["comparisons"]["vel"]["above_tolerance_count"], 1)
        result = check("npt_scr", 1.4, 1.4)
        for stats in result["comparisons"].values():
            self.assertEqual(stats["above_tolerance_count"], 1)
            self.assertAlmostEqual(stats["first_above_tolerance"]["allowed_abs_diff"], 0.3)

    def test_preflight_ranks_from_mpi_abort_stderr(self):
        error = 'category=input message="domain NPT box preflight failed step=3"'
        log = "\n".join([f"DMGMD_ERROR rank=0 {error}", "MPI_ABORT was invoked",
                         f"\x00DMGMD_ERROR rank=1 {error}", f"DMGMD_ERROR rank=0 {error}",
                         'DMGMD_ERROR rank=2 category=input message="other failure"'])
        self.assertEqual(stop_boundary.preflight_error_ranks(log), [0, 1])

    def test_sparse_fixture_preserves_box_and_two_atoms(self):
        model = '3\nbox header\nC 1 2 3 12 1 0 0\nC 2 3 4 12 0 1 0\nC 3 4 5 12 0 0 1\n'
        self.assertEqual(negatives.sparse_model(model).splitlines(),
                         ['2', 'box header', 'C 1 2 3 12 1 0 0', 'C 2 3 4 12 0 1 0'])

    def test_census_rejects_missing_rank(self):
        line = 'DN4_PMPI rank=0 thermo=8 reason=9 bcast2=5 preflight=2 other_allreduce=3 gather=0 gatherv=0 allgather=0 allgatherv=0'
        self.assertEqual(pmpi.census(line, 1)[0]['thermo'], 8)
        with self.assertRaises(ValueError): pmpi.census(line, 2)
        with self.assertRaises(ValueError): pmpi.census(line + '\n' + line, 1)

    def test_fallback_never_counts_as_local(self):
        fallback = 'DMGMD_DOMAIN mode=replicated-full-fallback\nDMGMD_DOMAIN_NPT mode=rebuild\n'
        with self.assertRaises(ValueError):
            domain.check_route(fallback, 2, 'rebuild')
        with self.assertRaises(ValueError):
            domain.check_route('DMGMD_DOMAIN mode=local-domain\n', 2, 'rebuild')
        domain.check_route('DMGMD_DOMAIN mode=local-domain\nDMGMD_DOMAIN_NPT mode=rebuild\n', 2, 'rebuild')

# --- Merged from test_domain_npt_migration.py ---
"""CPU tests of the dynamic-box manager replay and frozen input contracts."""
import json
import unittest
from unittest import mock
import run_domain_npt_contracts as contracts
import run_domain_npt_migration as migration


def frame(length, xs):
    return {'fields': {'Lattice': f'{length} 0 0 0 24 0 0 0 24'},
            'properties': [('species', 'S', 1), ('pos', 'R', 3), ('vel', 'R', 3)],
            'rows': [['C', str(x), '1', '1', '0.1', '0', '0'] for x in xs]}


def layout(step, epoch, rank, count):
    return f'DMGMD_DOMAIN_LAYOUT rank={rank} step={step} epoch={epoch} owned={count}'


def migration_log(step, rank, transitions):
    entries = ','.join(f'{gid}:{old}->{new}' for gid, old, new in transitions)
    return f'DMGMD_DOMAIN_MIGRATION rank={rank} step={step} epoch=1 migrated_in={len(transitions)} transitions="{entries}" truncated=false'


class MigrationOracleTests(unittest.TestCase):
    def test_owner_uses_current_box(self):
        self.assertEqual(migration.owner(40.1, 80, 2), 1)
        self.assertEqual(migration.owner(40.1, 81, 2), 0)
        self.assertEqual(migration.owner(-0.1, 80, 4), 3)

    def test_micro_crossing_keeps_manager_and_epoch(self):
        initial = frame(80, [39.9, 10])
        frames = [frame(80 + step * .01, [40.1, 10]) for step in range(1, 5)]
        log = '\n'.join([layout(0, 1, 0, 2), layout(0, 1, 1, 0)])
        result = migration.verify_replay(initial, frames, log, 2, 'micro', 'affine')
        self.assertGreater(result['geometric_crossings'], 0)
        self.assertEqual(result['transitions'], [])

    def test_rebuild_requires_precise_gid_transition_and_counts(self):
        initial = frame(80, [39.9, 10])
        frames = [frame(80 + step * .01, [40.1, 10]) for step in range(1, 5)]
        initial_log = [layout(0, 1, 0, 2), layout(0, 1, 1, 0)]
        events = [migration_log(1, 0, []), migration_log(1, 1, [(0, 0, 1)]),
                  layout(1, 2, 0, 1), layout(1, 2, 1, 1)]
        self.assertEqual(migration.verify_replay(initial, frames, '\n'.join(initial_log + events),
                                                2, 'synthetic', 'rebuild')['transitions'], [(1, 0, 0, 1)])
        with self.assertRaisesRegex(ValueError, 'transitions differ'):
            migration.verify_replay(initial, frames, '\n'.join(initial_log + [migration_log(1,0,[]),
                migration_log(1,1,[]), layout(1,2,0,1), layout(1,2,1,1)]), 2, 'synthetic', 'rebuild')
        with self.assertRaisesRegex(ValueError, 'owned counts'):
            migration.verify_replay(initial, frames, '\n'.join(initial_log + events[:-2] +
                [layout(1,2,0,2), layout(1,2,1,0)]), 2, 'synthetic', 'rebuild')

    def test_periodic_multislab_repeated_transitions(self):
        initial = frame(80, [75, 70])
        initial['rows'][0][4] = '20'
        initial['rows'][1][4] = '-45'
        normalized = [[15,25], [35,60], [55,15], [75,50]]
        frames = [frame(80 + step * .01, [x * (80 + step * .01) / 80 for x in positions])
                  for step, positions in enumerate(normalized, 1)]
        logs = [layout(0,1,r,2 if r == 3 else 0) for r in range(4)]
        manager = [3,3]
        for step, item in enumerate(frames, 1):
            _, _, geom = migration.frame_state(item, 4)
            changes = [(gid, old, new) for gid,(old,new) in enumerate(zip(manager,geom)) if old != new]
            logs += [migration_log(step, r, [x for x in changes if x[2] == r]) for r in range(4)]
            logs += [layout(step,step+1,r,geom.count(r)) for r in range(4)]
            manager = geom
        result = migration.verify_replay(initial, frames, '\n'.join(logs), 4, 'crossings', 'rebuild')
        self.assertTrue(result['non_neighbor_migration'])
        self.assertEqual(result['periodic_crossings'], [(1, 0)])
        self.assertGreaterEqual(sum(t[1] == 0 for t in result['transitions']), 2)

    def test_quiet_rebuild_without_migration(self):
        initial = frame(80, [10,50])
        frames = [frame(80 + step * .01, [10,50]) for step in range(1,5)]
        logs = [layout(0,1,0,1), layout(0,1,1,1), layout(2,2,0,1), layout(2,2,1,1)]
        result = migration.verify_replay(initial, frames, '\n'.join(logs), 2, 'quiet', 'rebuild')
        self.assertEqual(result['no_migration_rebuilds'], 1)

    def test_snapshot_witness_checks_gid_membership_and_root(self):
        logs = [
            'DMGMD_TEST_OWNED snapshot=1 rank=0 root=0 count=1 gids="1"',
            'DMGMD_TEST_OWNED snapshot=1 rank=1 root=0 count=2 gids="0,2"',
        ]
        self.assertEqual(migration.verify_owned_snapshots('\n'.join(logs), 2, [[1, 0, 1]]),
                         [[[1], [0, 2]]])
        with self.assertRaisesRegex(ValueError, 'owned GIDs'):
            duplicate_gid = logs[1].replace('0,2', '0,1')
            migration.verify_owned_snapshots('\n'.join([logs[0], duplicate_gid]), 2, [[1, 0, 1]])
        with self.assertRaisesRegex(ValueError, 'owned GIDs'):
            swapped = [logs[0].replace('gids="1"', 'gids="0"'),
                       logs[1].replace('gids="0,2"', 'gids="1,2"')]
            migration.verify_owned_snapshots('\n'.join(swapped), 2, [[1, 0, 1]])
        with self.assertRaisesRegex(ValueError, 'owned GIDs'):
            migration.verify_owned_snapshots(logs[0], 2, [[1, 0, 1]])
        with self.assertRaisesRegex(ValueError, 'invalid owned GID witness'):
            migration.verify_owned_snapshots('\n'.join(logs).replace('root=0', 'root=1'), 2, [[1, 0, 1]])
        with self.assertRaisesRegex(ValueError, 'invalid owned GID witness'):
            migration.verify_owned_snapshots('\n'.join(logs + logs[:1]), 2, [[1, 0, 1]])

    def test_binding_checks_expected_physical_gpu_and_backend(self):
        uuids = ['GPU-00000000-0000-0000-0000-000000000001', 'GPU-00000000-0000-0000-0000-000000000002']
        logs = [
            f'DMGMD_MPI rank={rank} world_size=2 local_rank={rank} cuda_device={rank} '
            f'cuda_uuid={uuid[4:].replace("-", "")} cuda_name="NVIDIA L20" backend=CudaAware '
            'cuda_aware_self_test=passed cuda_aware_p2p_self_test=passed'
            for rank, uuid in enumerate(uuids)
        ]
        records = contracts.verify_binding('\n'.join(reversed(logs)), uuids, 'CudaAware')
        self.assertEqual([record['rank'] for record in records], ['0', '1'])
        with self.assertRaisesRegex(ValueError, 'wrong GPU binding'):
            contracts.verify_binding('\n'.join(logs), list(reversed(uuids)), 'CudaAware')
        with self.assertRaisesRegex(ValueError, 'wrong communication backend'):
            contracts.verify_binding('\n'.join(logs).replace('backend=CudaAware', 'backend=HostStaged'),
                                     uuids, 'CudaAware')
        swapped_local = [line.replace(f'local_rank={rank}', f'local_rank={1 - rank}')
                         for rank, line in enumerate(logs)]
        with self.assertRaisesRegex(ValueError, 'wrong GPU binding'):
            contracts.verify_binding('\n'.join(swapped_local), uuids, 'CudaAware')
        with self.assertRaisesRegex(ValueError, 'duplicate or unexpected rank'):
            contracts.verify_binding('\n'.join(logs + logs[:1]), uuids, 'CudaAware')
        with self.assertRaisesRegex(ValueError, 'missing MPI rank'):
            contracts.verify_binding(logs[0], uuids, 'CudaAware')
        with self.assertRaisesRegex(ValueError, 'missing CudaAware self-test'):
            contracts.verify_binding('\n'.join(logs).replace('cuda_aware_p2p_self_test=passed',
                                                               'cuda_aware_p2p_self_test=failed'),
                                     uuids, 'CudaAware')

    def test_device_resolution_preserves_requested_order_and_rejects_aliases(self):
        first = 'GPU-00000000-0000-0000-0000-000000000001'
        second = 'GPU-00000000-0000-0000-0000-000000000002'
        inventory = f'0, {first}\n2, {second}\n'
        with mock.patch.object(contracts.subprocess, 'run', return_value=mock.Mock(stdout=inventory)):
            self.assertEqual(contracts.physical_gpu_uuids([second, '0']), [second, first])
            with self.assertRaisesRegex(ValueError, 'same physical GPU'):
                contracts.physical_gpu_uuids(['0', first])

    def test_frozen_parameters_and_force_noop_thermostat(self):
        spec = json.loads(migration.CASES.read_text())
        self.assertEqual(spec['box_A'], [80, 24, 24])
        self.assertEqual(spec['steps'], 4)
        self.assertLess(spec['dt_fs'] * max(row[3] for row in spec['cases']['micro']['atoms']) * spec['steps'], .5)
        for name in ('npt_ber', 'npt_scr'):
            run = migration.run_text(spec, name)
            self.assertIn('1e+30', run)
            self.assertIn('dump_xyz 1 trajectory.xyz precision double velocity force potential virial', run)

# --- Merged from test_domain_affine_cache_cache_runner.py ---
"""CPU checks for the cache exercise's fixture and decision assertions."""
import tempfile
import unittest
from pathlib import Path
import run_domain_affine_cache as cache_runner


class CacheRunnerTests(unittest.TestCase):
    def test_compression_fixture_has_large_box_and_nonzero_velocity(self):
        model = cache_runner.model_text()
        self.assertIn('128 0 0 0 64 0 0 0 64', model)
        self.assertEqual(int(model.splitlines()[0]), 12)
        self.assertTrue(any(float(line.split()[4]) != 0 for line in model.splitlines()[2:]))
        self.assertIn(' 5100 425 200', cache_runner.input_text(5100))
        self.assertTrue(cache_runner.input_text(5100).endswith('run 20\n'))

    def test_summary_requires_all_ranks_and_consistent_decisions(self):
        def line(rank, reuse):
            return (f'DMGMD_DOMAIN_SUMMARY rank={rank} sequence=0 cache_reuses={reuse} '
                    'cache_rebuilds=2 affine_invalid_rebuilds=0 '
                    'affine_budget_rebuilds=2 box_rebuilds=0\n')
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            log = stage / 'stdout.log'
            log.write_text(line(0, 18) + line(1, 18))
            self.assertEqual(cache_runner.cache_summary(stage, 2)[0]['cache_reuses'], 18)
            log.write_text(line(0, 18))
            with self.assertRaises(AssertionError): cache_runner.cache_summary(stage, 2)
            log.write_text(line(0, 18) + line(1, 17))
            with self.assertRaises(AssertionError): cache_runner.cache_summary(stage, 2)

# --- Merged from test_domain_geometry_oracle.py ---
import math
import random
import struct
import unittest
from domain_geometry_oracle import assert_closure, assert_edge_closure, edges, paths, reusable


class GeometryOracle(unittest.TestCase):
    def test_two_hop_typewise_pbc(self):
        # i→j crosses the periodic face; j→k is a different typewise edge.
        q = [(0, (9.7, 0, 0)), (1, (0.2, 0, 0)), (2, (1.0, 0, 0))]
        f = {(i, j): (0.6 if (i, j) == (0, 1) else 0.1) for i in range(3) for j in range(3)}
        d = {(i, j): (0.9 if (i, j) == (1, 2) else 0.1) for i in range(3) for j in range(3)}
        ef, ed = edges(q, (10, 10, 10), f), edges(q, (10, 10, 10), d)
        self.assertIn((0, 1, 2, (1, 0, 0)), paths(ef, ed))
        self.assertNotIn((0, 1, 2, (1, 0, 0)), paths(ef, set()))
        assert_closure(q, q, (10, 10, 10), 1, f, d, 0.2)

        # Remove only k's dependency edge from the reference cache. The direct
        # i→j force edge remains, so a one-hop-only oracle would accept it.
        ref_f = edges(q, (10, 10, 10), f, 0.2)
        ref_d = edges(q, (10, 10, 10), d, 0.2)
        missing_dependency = (1, 2, (0, 0, 0))
        self.assertIn(missing_dependency, ref_d)
        damaged = ref_d - {missing_dependency}
        self.assertLessEqual(ef, ref_f)
        self.assertNotIn((0, 1, 2, (1, 0, 0)), paths(ref_f, damaged))
        with self.assertRaisesRegex(AssertionError, 'missing reference edge'):
            assert_edge_closure(ref_f, damaged, ef, ed)

    def test_compression_expansion_and_drift(self):
        q = [(0, (1.0, 1, 1)), (0, (2.3, 1, 1)), (0, (3.6, 1, 1))]
        radii = {(0, 0): 1.0}
        for scale, drift in [(0.9, 0.02), (1.1, 0.02), (1.0, 0.0)]:
            self.assertTrue(reusable(scale, drift, 1, .3))
            current = [(t, tuple(scale * (x + (drift if i == 0 and j == 0 else 0))
                                   for j, x in enumerate(p))) for i, (t, p) in enumerate(q)]
            assert_closure(q, current, (12, 12, 12), scale, radii, radii, .3)
        self.assertFalse(reusable(.5, 0, 1, .3))  # negative budget, even though its square is positive
        self.assertFalse(reusable(float('nan'), 0, 1, .3))

    def test_seeded_two_hop_closure_under_deformation(self):
        rng = random.Random(731)
        box = (12.0, 12.0, 12.0)
        radii = {(0, 0): 1.2, (0, 1): 1.8, (1, 0): 1.6, (1, 1): 1.4}
        for scale in (0.92, 0.97, 1.0, 1.08):
            for _ in range(15):
                q = [(rng.randrange(2), tuple(rng.uniform(0, 12) for _ in range(3)))
                     for _ in range(5)]
                drift = [tuple(rng.uniform(-0.015, 0.015) for _ in range(3)) for _ in q]
                delta = max(math.sqrt(sum(x*x for x in u)) for u in drift)
                self.assertTrue(reusable(scale, delta, 1.8, .3))
                x = [(t, tuple(scale * (p[d] + u[d]) for d in range(3)))
                     for (t, p), u in zip(q, drift)]
                assert_closure(q, x, box, scale, radii, radii, .3)

    def test_sequential_box_cycles_and_small_compressions(self):
        # Update the actual binary64 box and lifted positions at every epoch.
        # Rebuild whenever the existing cache's geometric budget expires;
        # check every epoch, including when an atom crosses a periodic face.
        radii = {(0, 0): 1.05, (0, 1): 1.2, (1, 0): 1.1, (1, 1): 1.0}
        box = [10.0, 10.0, 10.0]
        points = [(0, [9.98, 1., 1.]), (1, [0.25, 1., 1.]),
                  (0, [1.1, 1., 1.]), (1, [2.1, 1., 1.])]
        ref = [(t, tuple(p)) for t, p in points]; ref_box = tuple(box)
        rebuilt = 0; crossed = False; active_paths = 0
        factors = ([.9998] * 150 + [1.0002] * 150) * 3 + [.9999] * 1000
        for factor in factors:
            box = [factor * v for v in box]
            points = [(t, [factor * p[d] + (0.0002 if i == 0 and d == 0 else
                                             -0.000025 if i == 1 and d == 1 else 0.)
                           for d in range(3)]) for i, (t, p) in enumerate(points)]
            current = [(t, tuple(p)) for t, p in points]
            crossed |= points[0][1][0] >= box[0]
            scale = box[0] / ref_box[0]
            displacement = max(math.dist(tuple(x / scale for x in p), ref[i][1])
                               for i, (_, p) in enumerate(points))
            if not reusable(scale, displacement, 1.2, .3):
                ref, ref_box = current, tuple(box); scale = 1.; rebuilt += 1
            assert_closure(ref, current, ref_box, scale, radii, radii, .3)
            if paths(edges(current, box, radii), edges(current, box, radii)):
                active_paths += 1
        self.assertTrue(crossed)
        self.assertGreater(rebuilt, 0)
        self.assertEqual(active_paths, len(factors))

    def test_wrapping_and_latest_factor_do_not_prove_cache_safety(self):
        radii = {(0, 0): 1.0}; box = (10., 10., 10.)
        ref = [(0, (1., 1., 1.)), (0, (2., 1., 1.)), (0, (2.8, 1., 1.))]
        # This deliberately violates the runtime's multi-box-step guard. MIC
        # hides the displacement, while explicit lifted image labels reveal it.
        displaced = [(0, (21., 1., 1.)), *ref[1:]]
        wrapped_delta = (displaced[0][1][0] - ref[0][1][0]) % box[0]
        self.assertTrue(reusable(1., wrapped_delta, 1., .2))
        self.assertFalse(reusable(1., 20., 1., .2))
        with self.assertRaisesRegex(AssertionError, 'reference edge'):
            assert_closure(ref, displaced, box, 1., radii, radii, .2)
        # A single tiny compression is safe, but the accumulated compression
        # brings a previously uncached force edge and two-hop path into range.
        ref = [(0, (1., 1., 1.)), (0, (2.15, 1., 1.)), (0, (3.0, 1., 1.))]
        current = [(t, list(p)) for t, p in ref]; current_box = list(box)
        factor = .9998
        for _ in range(1000):
            current_box = [v * factor for v in current_box]
            current = [(t, [v * factor for v in p]) for t, p in current]
        scale = current_box[0] / box[0]
        self.assertTrue(reusable(factor, 0., 1., .1))
        self.assertFalse(reusable(scale, 0., 1., .1))
        with self.assertRaisesRegex(AssertionError, 'reference edge'):
            assert_closure(ref, [(t, tuple(p)) for t, p in current], box, scale, radii, radii, .1)

    def test_cutoff_ulp(self):
        radius = 1.0
        r = {(0, 0): radius}
        for distance, expected in [(math.nextafter(radius, 0), True), (radius, True),
                                   (math.nextafter(radius, math.inf), False)]:
            p = [(0, (0, 0, 0)), (0, (distance, 0, 0))]
            self.assertEqual(any(i == 0 and j == 1 for i, j, _ in edges(p, (10, 10, 10), r)), expected)

    def test_float_mic_axis_error_envelope(self):
        # Emulate RN binary32 at each float operation, independently of CUDA.
        f32 = lambda x: struct.unpack('f', struct.pack('f', x))[0]
        rng = random.Random(173)
        unit = 2.0**-24
        for _ in range(2000):
            length = 10**rng.uniform(-3, 6)
            a, b = rng.uniform(0, length), rng.uniform(0, length)
            delta = b-a
            # Exclude the image-switch ambiguity, as the runtime must.
            if abs(abs(delta) - length/2) < 16*unit*length:
                continue
            wrapped = delta-length if delta > length/2 else delta+length if delta < -length/2 else delta
            flen, fd = f32(length), f32(delta)
            half = f32(flen * .5)
            actual = f32(fd-flen) if fd > half else f32(fd+flen) if fd < -half else fd
            self.assertLessEqual(abs(actual-wrapped), 8*unit*length)

    def test_periodic_cell_folding_near_boundaries(self):
        # Independent 1-D cell enumeration for the ±2 scan, including a
        # partial final bin folded into cell zero and one-ULP bin boundaries.
        h = 4.0
        for length in (math.nextafter(32.0, 0), 32.0,
                       math.nextafter(32.0, math.inf), 35.0):
            n = math.floor(length / h)
            candidates = {0.0, math.nextafter(length, 0.0)}
            for k in range(1, n + 1):
                x = k*h
                if x < length:
                    candidates.update((math.nextafter(x, 0), x, math.nextafter(x, math.inf)))
            for x in candidates:
                for y in candidates:
                    distance = min(abs(x-y), length-abs(x-y))
                    if distance < 2*h - 1e-10:
                        a, b = math.floor(x/h) % n, math.floor(y/h) % n
                        self.assertLessEqual(min((a-b) % n, (b-a) % n), 2,
                                             (length, x, y, a, b))

    def test_missing_zbl_radius_is_detected(self):
        q = [(0, (0, 0, 0)), (1, (1.5, 0, 0))]
        short = {(i, j): 1.0 for i in range(2) for j in range(2)}
        actual = dict(short, **{})
        actual[0, 1] = 1.6  # abstract longer ZBL consumption edge
        self.assertFalse(edges(q, (10, 10, 10), actual) <= edges(q, (10, 10, 10), short, .1))

# --- Merged from test_domain_rounding_cell_oracle.py ---
"""Independent CPU arithmetic/boundary checks for the affine proof.

The fraction oracle treats each stored binary64 input as exact. This checks
selected operations and adversarial boundaries; it is not a CUDA proof.
"""
import math
import random
import unittest
from fractions import Fraction as Q

U = 2.0 ** -53
I32_MAX = 2**31 - 1


def exact(x):
    return Q.from_float(x)


def parameters(length, a, b, radius):
    # Same orthogonal, non-FMA operation tree as Box, with independent exact
    # references below. Zero matrix terms vanish exactly.
    area = math.sqrt((a * b) * (a * b))
    volume = length * (a * b)
    inv = (a * b) / volume
    thickness = volume / area
    h = radius * 0.5
    n = math.floor(thickness / h)
    return inv, thickness, 1.0 / h, n


def cell(x, inv, thickness, reciprocal_h, n):
    return math.floor(((inv * x) * thickness) * reciprocal_h) % n


class CellRoundingOracle(unittest.TestCase):
    def test_counterexample_without_cell_margin(self):
        # A plausible positive one-ULP slope error makes the 0 and 3 bins
        # contain points strictly less than two ideal widths apart. A proof
        # based solely on the exact-cell lemma would miss this pair.
        slope = math.nextafter(0.25, math.inf)
        x = math.nextafter(1.0 / slope, 0.0)
        y = 3.0 / slope
        self.assertEqual((math.floor(x * slope), math.floor(y * slope)), (0, 3))
        self.assertLess(exact(y) - exact(x), Q(8))
        self.assertLess(Q(8) - (exact(y) - exact(x)), exact(128 * U * 32))

    def test_smaller_typewise_radius_under_expansion(self):
        # The old R*-endpoint expression misses force-error consumption for
        # small typewise radii when alpha > 1, even in exact arithmetic.
        alpha, rmax, radius = Q(2), Q(10), Q(1, 100)
        force_error, build_error = Q(1, 5), Q(0)
        twice_delta, skin = Q(49, 50), Q(1)
        old = twice_delta + max(Q(0), (rmax + force_error) / alpha - rmax) + build_error
        required = twice_delta + (radius + force_error) / alpha - radius + build_error
        conservative = (twice_delta + max(Q(0), 1 / alpha - 1) * rmax
                        + force_error / min(alpha, 1) + build_error)
        self.assertLess(old, skin)
        self.assertGreater(required, skin)
        self.assertGreaterEqual(conservative, required)

    def test_int_product_guard_is_not_enough(self):
        nx, ny, nz = 2000, 2000, 536
        count = nx * ny * nz
        self.assertLessEqual(count, I32_MAX)
        self.assertGreater(count - 1 + 2 * nx * ny + 2 * nx + 2, I32_MAX)
        self.assertGreater(count, I32_MAX // 4)

    def test_actual_operation_tree_and_cell_closure(self):
        rng = random.Random(20261106)
        for _ in range(400):
            length = 10 ** rng.uniform(1, 6)
            a, b = (10 ** rng.uniform(-3, 6) for _ in range(2))
            k = rng.randrange(5, 150)
            h = length / k
            h = rng.choice((h, math.nextafter(h, 0), math.nextafter(h, math.inf)))
            radius = h * 2
            inv, thickness, ri, n = parameters(length, a, b, radius)
            self.assertGreaterEqual(n, 4)
            # Full tree errors in physical units. These are looser than the
            # proof's per-operation gamma bounds, not an empirical fit.
            tol = exact(64 * U * length)
            self.assertLessEqual(abs(exact(thickness) - exact(length)), tol)
            self.assertLessEqual(abs(exact(inv) * exact(length) - 1), exact(16 * U))
            candidates = {0.0, length, math.nextafter(length, 0)}
            for j in (1, 2, 3, n // 2, n - 1, n):
                boundary = j * h
                if boundary <= length:
                    candidates.update((boundary, math.nextafter(boundary, 0),
                                       min(length, math.nextafter(boundary, math.inf))))
            for x in candidates:
                z = ((inv * x) * thickness) * ri
                self.assertLessEqual(abs((exact(z) - exact(x) / exact(h)) * exact(h)), tol)
                for y in candidates:
                    dist = min(abs(exact(x) - exact(y)),
                               exact(length) - abs(exact(x) - exact(y)))
                    if dist < exact(radius) - 2 * tol:
                        i, j = cell(x, inv, thickness, ri, n), cell(y, inv, thickness, ri, n)
                        self.assertLessEqual(min((i - j) % n, (j - i) % n), 2)

    def test_slab_rounding_error_near_boundaries(self):
        rng = random.Random(23)
        for _ in range(2000):
            length = 10 ** rng.uniform(-3, 6)
            p = rng.randrange(2, 10000)
            rank = rng.randrange(p)
            lo = (float(rank) / p) * length
            hi = lo + length / p
            ideal_lo = Q(rank, p) * exact(length)
            ideal_hi = Q(rank + 1, p) * exact(length)
            tolerance = exact(8 * U * length)
            self.assertLessEqual(abs(exact(lo) - ideal_lo), tolerance)
            self.assertLessEqual(abs(exact(hi) - ideal_hi), tolerance)

# --- Merged from test_domain_pressure_oracle.py ---
"""CPU checks for units, signs, finite difference and fixture scaling."""
import math
import json
import tempfile
from pathlib import Path
import unittest
import run_domain_pressure_oracle as oracle
import audit_domain_pressure_calibration as audit


class PressureOracleTest(unittest.TestCase):
    def test_pressure_from_owned_atoms(self):
        model = {'natoms': 2, 'properties': [('species','S',1), ('pos','R',3), ('mass','R',1)],
                 'fields': {'Lattice':'2 0 0 0 3 0 0 0 4'},
                 'rows': [['C','0','0','0','2'], ['C','0','0','0','3']]}
        frame = {'natoms': 2, 'properties': [('species','S',1), ('pos','R',3), ('vel','R',3),
                 ('forces','R',3), ('energy_atom','R',1), ('virial','R',9)],
                 'fields': {'Lattice':'2 0 0 0 3 0 0 0 4'},
                 'rows': [['C','0','0','0','1','0','0','0','0','0','-1','1','0','0','0','2','0','0','0','3'],
                          ['C','0','0','0','0','2','0','0','0','0','-2','-1','0','0','0','-2','0','0','0','-3']]}
        two_k = 14 * oracle.TIME_CONVERSION**2
        p = two_k / (3 * 24) * oracle.PRESSURE_CONVERSION
        result = oracle.snapshot(frame, model, [300,0,0,p,p,p])
        self.assertAlmostEqual(result['pressure_GPa'], p)
        self.assertEqual(result['trace_virial_eV'], 0)
        self.assertEqual(result['energy_eV'], -3)
        self.assertTrue(result['thermostat_branch_skipped'])
        self.assertEqual(result['thermostat_formula_factor'], 1.0)
        with self.assertRaises(ValueError):
            oracle.snapshot(frame, model, [300,0,0,-p,-p,-p])

    def test_derivative_and_direction(self):
        # E(x)=a*x^2: pressure at x=0 is zero, slopes have opposite sign.
        # Positive a produces compression pressure > expansion pressure.
        points = {}
        for x in oracle.SCALES:
            volume = 100 * math.exp(3*x)
            points[x] = {'energy_eV': 100*x*x, 'config_pressure_GPa': -200*x/(3*volume)*oracle.PRESSURE_CONVERSION,
                         'volume_A3': volume}
        self.assertTrue(oracle.derivative_check(points)['pass'])
        points[0.0]['config_pressure_GPa'] = 2
        self.assertFalse(oracle.derivative_check(points)['pass'])

    def test_calibration_richardson_and_repeats(self):
        previous = oracle.SCALES
        try:
            oracle.SCALES = oracle.CALIBRATION_SCALES
            volume = 100.0
            factor = oracle.PRESSURE_CONVERSION / (3 * volume)
            points = {x: {'energy_eV': 7 + 2*x + 5*x**3,
                          'volume_A3': volume,
                          'config_pressure_GPa': -2*factor}
                      for x in oracle.SCALES}
            result = oracle.calibration_analysis(points, points)
            self.assertEqual(len(result['raw_central_differences']), 4)
            self.assertEqual(len(result['repeats']), 9)
            for estimate in result['richardson']:
                self.assertAlmostEqual(estimate['pressure_GPa'], -2*factor, places=9)
            self.assertTrue(all(row['energy_difference_eV'] == 0 for row in result['repeats']))
        finally:
            oracle.SCALES = previous

    def test_reference_proof_rejects_wrong_candidate(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            binary = root / 'binary'
            binary.write_bytes(b'candidate')
            report = {'schema': 'dmgmd.domain-pressure-oracle.v1', 'status': 'REFERENCE_PASS',
                      'candidate_sha256': 'wrong', 'fixture_sha256': {}, 'settings': {}}
            proof = root / 'results.json'
            proof.write_text(json.dumps(report))
            with self.assertRaises(ValueError):
                oracle.validate_jitter_proof(proof, binary, {}, '', {})

    def test_virial_work_integral_has_correct_sign(self):
        points = {x: {'energy_eV': 4 + 3*x + 2*x*x,
                      'trace_virial_eV': -3 - 4*x}
                  for x in (0.0, -0.008, -0.016, 0.008, 0.016)}
        for x in (-0.016, 0.016):
            result = audit.integrate_pair(points, x)
            self.assertAlmostEqual(result['residual_eV'], 0.0)

    def test_jitter_reference_preserves_nonposition_fields(self):
        rows = ['C 1 2 3 12 0.1 0.2 0.3'] * 5760
        source = '\n'.join(['5760', 'header', *rows]) + '\n'
        first = oracle.jitter_model(source)
        self.assertEqual(first, oracle.jitter_model(source))
        values = first.splitlines()[2].split()
        self.assertEqual(values[4:], ['12', '0.1', '0.2', '0.3'])
        self.assertTrue(all(abs(float(x) - y) <= .01 for x,y in zip(values[1:4], (1,2,3))))
        self.assertNotEqual(first.splitlines()[2], first.splitlines()[3])

    def test_jitter_three_centers_derivative(self):
        points = {}
        for x in oracle.JITTER_SCALES:
            volume = 100 * math.exp(3*x)
            points[x] = {'energy_eV': 100*x*x, 'config_pressure_GPa': -200*x/(3*volume)*oracle.PRESSURE_CONVERSION,
                         'volume_A3': volume}
        check = oracle.jitter_derivative_checks(points)
        self.assertEqual(len(check['derivatives']), 6)
        self.assertTrue(check['pass'])
        points[0.008]['config_pressure_GPa'] = 100
        self.assertFalse(oracle.jitter_derivative_checks(points)['pass'])

    def test_scales_positions_and_lattice_only(self):
        rows = ['C 1 2 3 12 0.1 0.2 0.3'] * 5760
        source = '\n'.join(['5760', 'pbc="T T T" Lattice="10 0 0 0 20 0 0 0 30" Properties=species:S:1:pos:R:3:mass:R:1:vel:R:3', *rows]) + '\n'
        lines = oracle.scaled_model(source, math.log(2)).splitlines()
        self.assertIn('Lattice="20 0 0 0 40 0 0 0 60"', lines[1])
        self.assertEqual(lines[2], 'C 2 4 6 12 0.1 0.2 0.3')

if __name__ == "__main__":
    unittest.main()
