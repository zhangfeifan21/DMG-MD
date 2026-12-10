#!/usr/bin/env python3
from __future__ import annotations
"""Consolidated local-domain NPT statistics, integration, proof, and batch unit tests."""

# --- Merged from test_domain_statistics.py ---
import json
import tempfile
import unittest
from pathlib import Path
import domain_statistics as ds
import analyze_domain_statistics as analysis
import random
from unittest.mock import patch
import math


class StatisticsContracts(unittest.TestCase):
    def test_registered_jobs_unique_and_complete(self):
        registration = json.loads((ds.HERE / 'domain-statistics-registration.json').read_text())
        jobs = ds.formal_jobs(registration)
        self.assertEqual(len(jobs), 152)
        self.assertEqual(sum(job['kind'] == 'nvt' for job in jobs.values()), 24)
        self.assertTrue(all(job['mode'] == 'off' for job in jobs.values() if job['ranks'] == 1))

    def test_inventory_refuses_changed_input_or_registration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); reg = root / 'reg.json'; reg.write_text('{}')
            artifact = root / 'x'; artifact.write_text('a')
            ds.write_json(root / 'inventory.json', {'registration_sha256': ds.sha(reg),
                                                    'files': {'x': ds.sha(artifact)}})
            ds.validate_inventory(root, reg)
            artifact.write_text('b')
            with self.assertRaisesRegex(ValueError, 'input changed'): ds.validate_inventory(root, reg)
            artifact.write_text('a'); reg.write_text('{"changed":true}')
            with self.assertRaisesRegex(ValueError, 'registration changed'): ds.validate_inventory(root, reg)

    def test_draft_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); reg = root / 'reg.json'; reg.write_text('{"status":"DRAFT"}')
            class Args: pass
            args = Args(); args.registration=reg; args.inputs=root; args.candidate=Path('/bin/true')
            with self.assertRaisesRegex(ValueError, 'APPROVED'): ds.freeze(args)

    def test_self_reported_proofs_do_not_unlock_freeze(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); rng = root / 'rng.json'; gate = root / 'gate.json'
            ds.write_json(rng, {'schema': 'dmgmd.domain-npt-rng-proof.v1', 'status': 'PASS'})
            ds.write_json(gate, {'schema': 'dmgmd.domain-npt-deterministic-proof.v1', 'status': 'PASS'})
            with self.assertRaisesRegex(ValueError, 'RNG proof identity'):
                ds.validate_gate_proofs(rng, gate, Path('/bin/true'))

    def test_runner_artifact_validation_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); stage = root / 'case'; stage.mkdir()
            files = ('model.xyz', 'nep.txt', 'run.in', 'stdout.log', 'stderr.log')
            for name in files: (stage / name).write_text(name)
            hashes = {name: ds.sha(stage / name) for name in files}
            report = root / 'results.json'
            ds.write_json(report, {'status': 'PASS', 'candidate_sha256': ds.sha(Path('/bin/true')),
                          'records': [{'status': 'PASS', 'stage': 'case', 'command': ['/bin/true'], 'files_sha256': hashes,
                                       'input_sha256': {n: hashes[n] for n in files[:3]}}]})
            descriptor = {'path': str(report), 'sha256': ds.sha(report)}
            ds.validate_report_artifacts(descriptor, Path('/bin/true'))
            (stage / 'stdout.log').write_text('changed')
            with self.assertRaisesRegex(ValueError, 'artifact changed'):
                ds.validate_report_artifacts(descriptor, Path('/bin/true'))

    def test_scalar_proof_checks_rank_stream_and_log_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); binary = Path('/bin/true'); records = []
            stream = ''.join(f'{i} 0x1p+0 0x1p+0 0x1p+0\n' for i in range(12))
            files = {}
            for rank in (1, 2, 4):
                for suffix, content in (('stdout', stream), ('stderr', '')):
                    path = root / f'p{rank}.{suffix}'; path.write_text(content); files[path.name] = ds.sha(path)
                records.append({'command': ['mpiexec', '-n', str(rank), str(binary)], 'status': 'PASS', 'returncode': 0})
            report = root / 'results.json'
            ds.write_json(report, {'status': 'PASS', 'scalar_sha256': ds.sha(binary), 'records': records})
            proof = {'schema': 'dmgmd.domain-npt-rng-proof.v2', 'candidate_sha256': ds.sha(binary),
                     'scalar': {'path': str(report), 'sha256': ds.sha(report), 'files_sha256': files}}
            ds.validate_scalar_proof(proof, binary)
            (root / 'p4.stdout').write_text('changed')
            with self.assertRaisesRegex(ValueError, 'scalar logs'):
                ds.validate_scalar_proof(proof, binary)

    def test_response_fit_rejects_wrong_sign_and_extrapolation(self):
        zero, kappa = analysis.response_fit([99, 100, 101], [1, 0, -1])
        self.assertAlmostEqual(zero, 100)
        self.assertAlmostEqual(kappa, .01)
        with self.assertRaisesRegex(ValueError, 'nonnegative'):
            analysis.response_fit([99, 100, 101], [-1, 0, 1])
        with self.assertRaisesRegex(ValueError, 'outside'):
            analysis.response_fit([99, 100, 101], [4, 3, 2])

    def test_paired_nvt_bootstrap_keeps_volume_alignment(self):
        blocks = [{s: [(1, float(s+i), 0.0) for _ in range(32)] for s in (1, 2)}
                  for i in range(3)]
        values = analysis.paired_response_bootstrap(blocks, [1, 2], random.Random(8))
        self.assertAlmostEqual(values[1]-values[0], 1)
        self.assertAlmostEqual(values[2]-values[1], 1)

    def test_loader_checks_full_artifact_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); inputs = root / 'inputs'; inputs.mkdir()
            inventory = {}
            for name in ('model.xyz', 'nep.txt', 'run.in'):
                (inputs / name).write_text(name); inventory[name] = ds.sha(inputs / name)
            ds.write_json(inputs / 'inventory.json', {'files': inventory})
            job = {'model': 'model.xyz', 'run': 'run.in'}
            freeze = root / 'freeze.json'; ds.write_json(freeze, {'jobs': {'one': job}, 'inputs': str(inputs)})
            evidence = root / 'evidence'; stage = evidence / 'one'; stage.mkdir(parents=True)
            for name in ('model.xyz', 'nep.txt', 'run.in'):
                (stage / name).write_text(name)
            (stage / 'thermo.out').write_text('thermo')
            (stage / 'stdout.log').write_text('out'); (stage / 'stderr.log').write_text('err')
            record = {'job': 'one', 'metadata': job, 'status': 'PASS', 'freeze_sha256': ds.sha(freeze),
                      'input_sha256': inventory, 'thermo_sha256': ds.sha(stage / 'thermo.out'),
                      'log_sha256': {name: ds.sha(stage / name) for name in ('stdout.log', 'stderr.log')}}
            ds.write_json(stage / 'record.json', record)
            self.assertEqual(len(analysis.load_records(freeze, evidence)[1]), 1)
            (stage / 'thermo.out').write_text('tampered')
            with self.assertRaisesRegex(ValueError, 'thermo changed'):
                analysis.load_records(freeze, evidence)

    def test_complete_block_rule(self):
        with self.assertRaisesRegex(ValueError, 'complete block'):
            analysis.summaries([1.0] * 65, 2)

    def test_scientific_response_and_fluctuation_math(self):
        reg = json.loads((ds.HERE / 'domain-statistics-registration.json').read_text())
        reg['analysis_details']['bootstrap_replicates'] = 100
        reg['precision_gates']['pooled_ess_per_condition_per_metric'] = 1
        reg['precision_gates']['pooled_squared_deviation_ess_per_condition'] = 1
        seedset = [401, 402]
        response = {'volumes': [99., 100., 101.], 'seeds': seedset, 'enough': True, 'reg': reg,
                    'pressure_blocks': [{s: [(2, 2*p, 2*p*p)]*32 for s in seedset}
                                        for p in (1., 0., -1.)]}
        predicted = 8.617343e-5 * 300 * 160.21766208 * .01 * 100
        amp = math.sqrt(predicted)
        values = [100 + amp*math.sqrt(1.6), 100 - amp*math.sqrt(1.6),
                  100 + amp*math.sqrt(.4), 100 - amp*math.sqrt(.4)] * 32
        candidate = {'volume_A3': {301: values, 302: values}}
        with patch.object(analysis.stats._statistics, '_integrated_autocorrelation_time', return_value=1.):
            result = analysis.scientific_reference(response, candidate, 4, 2.0)
        self.assertEqual(result['status'], 'PASS')
        self.assertLess(abs(result['relative_volume_difference_ci'][0]), 1e-10)
        self.assertTrue(.99 < result['variance_to_response_prediction_ci'][0] < 1.03)

    def test_half_grid_uses_same_physical_times(self):
        burn_time = 100.0
        half = [burn_time + (i+1)*0.125 for i in range(8)]
        base = [burn_time + (i+1)*0.25 for i in range(4)]
        self.assertEqual(analysis.align_half_grid(half), base)
        with self.assertRaises(ValueError): analysis.align_half_grid(half[:-1])

    def test_numerical_response_pipeline_rejects_biased_variance(self):
        # Exercise the actual thermo parser, pressure fit, ACF, and bootstrap.
        # Each two-row block has the same exact moments, making the expected
        # fluctuation variance deterministic while seed/block resampling is real.
        reg = json.loads((ds.HERE / 'domain-statistics-registration.json').read_text())
        nvt = reg['independent_scientific_reference']
        nvt.update(seeds=list(range(401, 409)), steps=128, burn_steps=0, block_steps=4)
        reg['analysis_details']['bootstrap_replicates'] = 400
        reg['precision_gates'].update(pooled_ess_per_condition_per_metric=1,
                                      pooled_squared_deviation_ess_per_condition=1)
        predicted = 8.617343e-5 * 300 * 160.21766208 * .01 * 100
        header = ('# dump_thermo 1\n# synthetic\n# num_atoms 5760\n# dt_output 0.25 fs\n'
                  '# columns T KE PE sxx syy szz syz sxz sxy ax ay az bx by bz cx cy cz\n')
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); found = {}
            for label, volume, pressure in (('0.99', 99., 1.), ('1.00', 100., 0.), ('1.01', 101., -1.)):
                for seed in nvt['seeds']:
                    key = f'nvt-vol{label}-seed{seed}'
                    stage = root / key; stage.mkdir(); found[key] = stage
                    length = volume ** (1/3)
                    offsets = (.00002, -.00002, .00001, -.00001)
                    rows = [f'{300 + offsets[i%4]} 1 1 {pressure+offsets[i%4]} {pressure+offsets[i%4]} {pressure+offsets[i%4]} 0 0 0 {length:.15g} 0 0 0 {length:.15g} 0 0 0 {length:.15g}\n' for i in range(128)]
                    (stage / 'thermo.out').write_text(header + ''.join(rows))
            response = analysis.prepare_response(found, reg, 2.0)
            self.assertEqual(response['diagnostics']['pressure_precision_status'], 'PASS')
            self.assertAlmostEqual(response['diagnostics']['ols_fit']['zero_pressure_volume_A3'], 100.)
            self.assertAlmostEqual(response['diagnostics']['ols_fit']['compressibility_GPa_inverse'], .01)
            self.assertEqual(response['diagnostics']['points']['0.99']['complete_blocks_per_seed']['401'], 32)
            amplitude = math.sqrt(predicted * (1024-1)/1024)
            def candidate(scale):
                return {'volume_A3': {seed: [100 + scale*amplitude*math.sqrt(1.6), 100 - scale*amplitude*math.sqrt(1.6),
                                             100 + scale*amplitude*math.sqrt(.4), 100 - scale*amplitude*math.sqrt(.4)] * 32
                                      for seed in range(301, 309)}}
            good = analysis.scientific_reference(response, candidate(1), 4, 2.0)
            bad = analysis.scientific_reference(response, candidate(1.4), 4, 2.0)
            self.assertEqual(good['status'], 'PASS')
            self.assertEqual(bad['status'], 'FAIL')
            self.assertGreater(bad['variance_to_response_prediction_ci'][0], 1.15)
            for stage in found.values():
                path = stage / 'thermo.out'
                lines = path.read_text().splitlines()
                path.write_text('\n'.join(line if line.startswith('#') else ' '.join([str(float(line.split()[0])+15), *line.split()[1:]]) for line in lines) + '\n')
            shifted = analysis.prepare_response(found, reg, 2.0)
            self.assertTrue(all(x['status'] == 'FAIL' for x in shifted['temperature_checks'].values()))
            for stage in found.values():
                path = stage / 'thermo.out'
                lines = path.read_text().splitlines(); rows = []
                for i, line in enumerate(lines):
                    if line.startswith('#'): rows.append(line); continue
                    fields = line.split(); value = str((.00002, -.00002, .00001, -.00001)[(i-5)%4])
                    fields[3:6] = [value]*3; rows.append(' '.join(fields))
                path.write_text('\n'.join(rows)+'\n')
            flat = analysis.prepare_response(found, reg, 2.0)
            self.assertEqual(flat['diagnostics']['ols_fit']['status'], 'INVALID')
            self.assertEqual(len(flat['diagnostics']['points']), 3)
            self.assertEqual(analysis.scientific_reference(flat, candidate(1), 4, 2.)['status'], 'INCONCLUSIVE')

    def test_common_temperature_and_pressure_bias_fails_absolute_gates(self):
        reg = json.loads((ds.HERE / 'domain-statistics-registration.json').read_text())
        reg['precision_gates'].update(pooled_ess_per_condition_per_metric=1,
                                      pooled_squared_deviation_ess_per_condition=1)
        seeds = range(301, 309)
        candidate = {'temperature_K': {s: [314., 316., 314.5, 315.5] * 32 for s in seeds},
                     'pressure_GPa': {s: [.29, .31, .295, .305] * 32 for s in seeds},
                     'volume_A3': {s: [99., 101., 99.5, 100.5] * 32 for s in seeds}}
        with patch.object(analysis.stats, 'BOOTSTRAP_REPLICATES', 100):
            self.assertEqual(analysis.compare(candidate, candidate, 4, 2., .25, reg)['status'], 'PASS')
            reg['precision_gates']['pooled_ess_per_condition_per_metric'] = 10**9
            with patch.object(analysis.stats, '_ecdf_distance', return_value=.2):
                self.assertEqual(analysis.compare(candidate, candidate, 4, 2., .25, reg)['status'], 'FAIL')
        reg['precision_gates']['pooled_ess_per_condition_per_metric'] = 1
        self.assertEqual(analysis.absolute_mean(candidate['temperature_K'], 4, 2., 300., 6., reg)['status'], 'FAIL')
        self.assertEqual(analysis.absolute_mean(candidate['pressure_GPa'], 4, 2., 0., .1, reg)['status'], 'FAIL')

    def test_constant_chain_is_not_evidence_of_precision(self):
        reg = json.loads((ds.HERE / 'domain-statistics-registration.json').read_text())
        chain = {s: [300.] * 1024 for s in range(8)}
        result = analysis.absolute_mean(chain, 32, 2., 300., 6., reg)
        self.assertEqual(result['status'], 'INCONCLUSIVE')
        self.assertEqual(result['precision']['effective_samples_mean'], 0)
        self.assertEqual(len(result['precision']['unidentifiable_autocorrelation']), 8)
        alternating = {s: [299., 301.] * 512 for s in range(8)}
        result = analysis.absolute_mean(alternating, 32, 2., 300., 6., reg)
        self.assertEqual(result['status'], 'INCONCLUSIVE')
        self.assertIn('squared deviation', result['precision']['unidentifiable_autocorrelation'][0]['reason'])
        identical = {'temperature_K': chain, 'pressure_GPa': {s: [0.]*1024 for s in range(8)},
                     'volume_A3': {s: [100.]*1024 for s in range(8)}}
        comparison = analysis.compare(identical, identical, 32, 2., .25, reg)
        self.assertEqual(comparison['status'], 'INCONCLUSIVE')
        self.assertFalse(comparison['metrics']['temperature_K']['pass'])

    def test_interval_and_aggregate_result_rules(self):
        self.assertEqual(analysis.interval_status([-.5, .5], -1, 1), 'PASS')
        self.assertEqual(analysis.interval_status([.5, 1.5], -1, 1), 'INCONCLUSIVE')
        self.assertEqual(analysis.interval_status([1.1, 2], -1, 1), 'FAIL')
        self.assertEqual(analysis.interval_status([1.1, 2], -1, 1, False), 'INCONCLUSIVE')
        self.assertEqual(analysis.aggregate(['PASS', 'INCONCLUSIVE', 'FAIL']), 'FAIL')

    def test_incomplete_records_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); freeze = root / 'freeze.json'
            ds.write_json(freeze, {'jobs': {'missing': {}}})
            with self.assertRaisesRegex(ValueError, 'incomplete job matrix'):
                analysis.load_records(freeze, root)

# --- Merged from test_domain_statistics_integration.py ---
"""Small synthetic orchestration test, never a scientific result."""
import json
import os
import shutil
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import domain_statistics as ds
import analyze_domain_statistics as analyzer


class SyntheticPipeline(unittest.TestCase):
    def test_freeze_run_analyze_and_reject_tamper(self):
        environment_patch = patch.dict(os.environ)
        environment_patch.start(); self.addCleanup(environment_patch.stop)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); inputs = root / 'inputs'; inputs.mkdir()
            claim_patch = patch.object(ds, 'CLAIM_ROOT', root / 'claims')
            claim_patch.start(); self.addCleanup(claim_patch.stop)
            reg = json.loads((ds.HERE / 'domain-statistics-registration.json').read_text())
            reg['status'] = 'APPROVED'; reg['seeds'] = [301, 302]
            reg['independent_scientific_reference']['seeds'] = [401, 402]
            reg['independent_scientific_reference']['steps'] = 64
            for i, profile in enumerate(reg['profiles']):
                profile.update(steps=64 * (i+1), burn_steps=0, block_steps=2*(i+1))
            reg['conditions'] = [c for c in reg['conditions'] if c['mode'] == 'off'] + [c for c in reg['profiles'][1]['conditions'] if c['mode'] == 'affine']
            reg['analysis_details'].update(interval_count=97, bootstrap_replicates=10)
            registration = root/'registration.json'; ds.write_json(registration, reg)
            names = {'nep.txt', 'nvt.in'} | {f'model-{x}.xyz' for x in reg['seeds']}
            names |= {f"scr-{x['name']}.in" for x in reg['profiles']}
            names |= {f'nvt-model-{x}-{v}.xyz' for x in (401,402) for v in ('0.99','1.00','1.01')}
            for name in names:
                text = ('time_step 0.125\nrun 128\n' if name == 'scr-half.in' else 'time_step 0.25\nrun 64\n')
                (inputs/name).write_text(text)
            reg['potential_sha256'] = ds.sha(inputs/'nep.txt'); ds.write_json(registration, reg)
            ds.write_json(inputs/'inventory.json', {'registration_sha256': ds.sha(registration),
                          'files': {name: ds.sha(inputs/name) for name in names}})
            exe = root/'candidate'; exe.write_text('candidate'); exe.chmod(0o755)
            acf = root/'acf'; acf.write_text('#!/bin/sh\necho 1\n'); acf.chmod(0o755)
            mpiexec = root/'fake-mpiexec'
            mpiexec.write_text('''#!/usr/bin/env python3
import os
from pathlib import Path
text=Path('run.in').read_text().splitlines()
dt=float(text[0].split()[1]); steps=int(text[1].split()[1])
mode=os.environ['DMGMD_DOMAIN_NPT']
print('DMGMD_DOMAIN mode='+('replicated-full' if mode=='off' else 'local-domain'))
if mode!='off': print('DMGMD_DOMAIN_NPT mode='+mode)
header=('# dump_thermo 1\\n# synthetic\\n# num_atoms 5760\\n'
        +f'# dt_output {dt} fs\\n'
        +'# columns T KE PE sxx syy szz syz sxz sxy ax ay az bx by bz cx cy cz\\n')
row='300 1 1 0 0 0 0 0 0 70 0 0 0 20 0 0 0 20\\n'
Path('thermo.out').write_text(header+row*steps)
'''); mpiexec.chmod(0o755)
            devices = ['0','1','2','3']; gpu = {x:{'uuid':x} for x in devices}
            proof=root/'proof.json'; ds.write_json(proof, {'schema':'dmgmd.npt-b3-environment-proof.v1',
                'status':'PASS', 'candidate_sha256':ds.sha(exe),'gate_ranks':4,
                'supported_runtime_backends':['HostStaged','CudaAware'],'physical_devices':devices,
                'environment_fingerprint':{'mock':True},'gpu_identity':gpu,'mpiexec_path':str(mpiexec)})
            rng=root/'rng.json'; ds.write_json(rng, {'schema':'dmgmd.domain-npt-rng-proof.v1','status':'PASS','candidate_sha256':ds.sha(exe)})
            gate=root/'gate.json'; cases=json.loads((ds.HERE/'domain-manifest.json').read_text())['required_cases']
            ds.write_json(gate, {'schema':'dmgmd.domain-npt-deterministic-proof.v1','status':'PASS',
                                 'candidate_sha256':ds.sha(exe),'passed_cases':cases})
            freeze=root/'freeze.json'
            class Args: pass
            args=Args(); args.registration=registration; args.inputs=inputs; args.candidate=exe
            args.environment_proof=proof; args.rng_proof=rng; args.deterministic_proof=gate
            args.acf_helper=acf; args.output=freeze
            library_patch = patch.object(ds, 'linked_library_hashes', return_value={'/mock/lib': 'mock'})
            library_patch.start(); self.addCleanup(library_patch.stop)
            # This test exercises orchestration only; fabricated proof is not
            # accepted by the actual formal freeze gate.
            proof_patch = patch.object(ds, 'validate_gate_proofs')
            proof_patch.start(); self.addCleanup(proof_patch.stop)
            ds.freeze(args)
            args.output = root/'second-freeze.json'
            with self.assertRaises(FileExistsError): ds.freeze(args)
            jobs=json.loads(freeze.read_text())['jobs']; evidence=root/'evidence'; evidence.mkdir()
            args.freeze=freeze; args.devices=','.join(devices); args.timeout=30
            with patch.object(ds.capture_environment_proof, 'environment_fingerprint', return_value={'mock':True}), \
                 patch.object(ds.capture_environment_proof, 'gpu_inventory', return_value=gpu):
                for key in jobs:
                    args.job=key; args.output=evidence/key; ds.formal_run(args)
                args.job=next(iter(jobs)); args.output=root/'duplicate-job'
                with self.assertRaises(FileExistsError): ds.formal_run(args)
            self.assertEqual(len(analyzer.load_records(freeze, evidence)[1]), len(jobs))
            output=root/'analysis.json'
            cli=['analyze', '--freeze',str(freeze), '--evidence',str(evidence), '--registration',str(registration),
                 '--inputs',str(inputs), '--candidate',str(exe), '--environment-proof',str(proof),
                 '--rng-proof',str(rng),'--deterministic-proof',str(gate),'--acf-helper',str(acf),'--output',str(output)]
            # Exercise real loader/orchestration; statistics are intentionally stubbed here.
            with patch.dict(os.environ), patch.object(sys, 'argv', cli), patch.object(analyzer, 'prepare_response', return_value={'diagnostics': {}, 'temperature_checks': {'0.99': {'status':'PASS'}, '1.00': {'status':'PASS'}, '1.01': {'status':'PASS'}}}), \
                 patch.object(analyzer, 'scientific_reference', return_value={'status':'PASS'}), \
                 patch.object(analyzer, 'compare', return_value={'status':'PASS'}), \
                 patch.object(analyzer, 'absolute_mean', return_value={'status':'PASS'}):
                analyzer.main()
            self.assertEqual(json.loads(output.read_text())['status'], 'PASS')
            with patch.object(sys, 'argv', cli):
                with self.assertRaisesRegex(ValueError, 'already exists'): analyzer.main()
            second_cli = cli[:-1] + [str(root/'second-analysis.json')]
            with patch.object(sys, 'argv', second_cli):
                with self.assertRaises(FileExistsError): analyzer.main()
            copied_evidence=root/'copied-evidence'; shutil.copytree(evidence, copied_evidence)
            copied_cli=cli.copy(); copied_cli[copied_cli.index('--evidence')+1]=str(copied_evidence)
            copied_cli[-1]=str(root/'copied-analysis.json')
            with patch.object(sys, 'argv', copied_cli):
                with self.assertRaisesRegex(ValueError, 'ledger job evidence mismatch'): analyzer.main()
            copied_freeze=root/'copied-freeze.json'; shutil.copyfile(freeze, copied_freeze)
            copied_cli=cli.copy(); copied_cli[copied_cli.index('--freeze')+1]=str(copied_freeze)
            copied_cli[-1]=str(root/'other-analysis.json')
            with patch.object(sys, 'argv', copied_cli):
                with self.assertRaisesRegex(ValueError, 'freeze ledger identity'): analyzer.main()
            stage=evidence/next(iter(jobs)); (stage/'thermo.out').write_text('tampered')
            with self.assertRaisesRegex(ValueError, 'thermo changed'): analyzer.load_records(freeze,evidence)
            (stage/'record.json').unlink()
            with self.assertRaisesRegex(ValueError, 'incomplete'): analyzer.load_records(freeze,evidence)

# --- Merged from test_domain_statistics_proofs.py ---
"""Full synthetic evidence matrix exercises the actual proof gate, without GPUs."""
import itertools
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import domain_statistics as ds

RANKS = (2, 4)
BACKENDS = ('HostStaged', 'CudaAware')
MODES = ('off', 'rebuild', 'affine')


class ProofMatrix(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.evidence = self.root / 'evidence'; self.evidence.mkdir()
        self.exe = Path('/bin/true').resolve(); self.digest = ds.sha(self.exe)
        self.build_matrix()

    def report(self, name, records, **extra):
        path = self.evidence / name / 'results.json'
        ds.write_json(path, {'status': 'PASS', 'candidate_sha256': self.digest, 'records': records, **extra})

    def stage(self, directory, name, ensemble='npt_ber', **extra):
        stage = self.evidence / directory / name; stage.mkdir(parents=True)
        data = {'model.xyz': 'model', 'nep.txt': 'potential', 'run.in': f'ensemble {ensemble} 300 300 40 0 425 200\n',
                'stdout.log': 'stdout', 'stderr.log': 'stderr', 'thermo.out': 'thermo', 'trajectory.xyz': 'xyz',
                'restart.xyz': 'restart'}
        for key, value in data.items(): (stage / key).write_text(value)
        files = {key: ds.sha(stage / key) for key in data}
        return {'stage': name, 'status': 'PASS', 'command': ['mpiexec', '-n', '2', str(self.exe)],
                'input_sha256': {k: files[k] for k in ('model.xyz', 'nep.txt', 'run.in')},
                'files_sha256': files, 'comparison': {'test': True}, **extra}

    def build_matrix(self):
        self.fixture = self.root / 'pressure-fixture'; self.fixture.mkdir()
        for name in ('model.xyz', 'nep.txt', 'run.in'): (self.fixture / name).write_text(name)
        inventory = {name: ds.sha(self.fixture / name) for name in ('model.xyz', 'nep.txt', 'run.in')}
        records = []
        reference_records = []
        for i in range(15):
            for repeat in (0, 1):
                records.append(self.stage('pressure', f's{i}-p1-HostStaged-off-r{repeat}',
                    ranks=1, backend='HostStaged', mode='off', repeat=repeat, scale=ds.pressure_oracle.JITTER_SCALES[i],
                    metrics={'thermostat_branch_skipped': True, 'thermostat_formula_factor': 1., 'thermostat_coupling': 1.0 / 1e30}))
                reference_records.append(self.stage('pressure-jitter-reference', f's{i}-p1-HostStaged-off-r{repeat}',
                    ranks=1, backend='HostStaged', mode='off', repeat=repeat, scale=ds.pressure_oracle.JITTER_SCALES[i]))
            for p, b, m in itertools.product(RANKS, BACKENDS, ('rebuild', 'affine')):
                records.append(self.stage('pressure', f's{i}-p{p}-{b}-{m}-r0',
                    ranks=p, backend=b, mode=m, repeat=0, scale=ds.pressure_oracle.JITTER_SCALES[i],
                    metrics={'thermostat_branch_skipped': True, 'thermostat_formula_factor': 1., 'thermostat_coupling': 1.0 / 1e30}))
        fd = {'pass': True, 'direction': {'pass': True}, 'derivatives':
              [{'center_log_scale': c, 'h_log_scale': h, 'pass': True} for c, h in itertools.product((-.008, 0., .008), (.001, .0005))]}
        self.report('pressure-jitter-reference', reference_records, schema='dmgmd.domain-pressure-oracle.v1',
                    fixture_sha256=inventory, checks={'finite_difference': fd})
        reference_path = self.evidence/'pressure-jitter-reference'/'results.json'
        reference = json.loads(reference_path.read_text()); reference['status'] = 'REFERENCE_PASS'; ds.write_json(reference_path, reference)
        self.reference_proof = {'path': str(reference_path), 'sha256': ds.sha(reference_path), 'status': 'VERIFIED',
                                'records': 30, 'finite_difference': fd}
        self.report('pressure', records, schema='dmgmd.domain-pressure-oracle.v1', fixture_sha256=inventory,
            reference_proof=self.reference_proof,
            settings={'scales': list(ds.pressure_oracle.JITTER_SCALES), 'dt_fs': 1e-8, 'bulk_modulus_GPa': 2001,
                      'reference_only': False, 'jitter_full': True, 'jitter_reference': False, 'calibration': False,
                      'jitter': {'seed': 20261106, 'distribution': 'independent uniform per atom and axis',
                                 'amplitude_A': .01, 'centers': [-.008, 0., .008], 'h': [.001, .0005]},
                      'temperature_damping_steps': 1e30, 'finite_difference': {'atol_GPa': .01, 'rtol': .002}},
            checks={'reference_repeat': {'status': 'PASS', 'count': 15}, 'finite_difference': fd,
                    'local_finite_difference': [{'ranks': p, 'backend': b, 'mode': m, **fd}
                        for p, b, m in itertools.product(RANKS, BACKENDS, ('rebuild', 'affine'))]})
        for ensemble in ('ber', 'scr'):
            records = []
            for p, b, m in itertools.product(RANKS, BACKENDS, MODES):
                rec = self.stage('differential-'+ensemble, f'p{p}-{b}-{m}', 'npt_'+ensemble)
                rec.update(ranks=p, backend=b, mode=m, output_sha256=rec.pop('files_sha256'))
                records.append(rec)
            self.report('differential-'+ensemble, records)
            records = []
            for fixture, p, b, m in itertools.product(('nep4', 'typewise', 'zbl', 'flexible-zbl', 'typewise-zbl'), RANKS, BACKENDS, MODES):
                records.append(self.stage('variants-'+ensemble, f'{fixture}-p{p}-{b}-{m}', 'npt_'+ensemble))
            self.report('variants-'+ensemble, records)
        records = [self.stage('affine-cache', f'p{p}-{b}-{scenario}-{m}', cache_summary=[{'rank': 0}])
                   for p, b, scenario, m in itertools.product(RANKS, BACKENDS, ('weak', 'expansion', 'compression'), MODES)]
        self.report('affine-cache', records)
        records = []
        for p, b, ensemble, scenario in itertools.product(RANKS, BACKENDS, ('npt_ber', 'npt_scr'), ('single', 'segments', 'late-unwrapped', 'fixed-box')):
            if ensemble == 'npt_ber' and scenario == 'fixed-box': continue
            prefix = f'p{p}-{b}-{ensemble}-{scenario}'
            for m in MODES: records.append(self.stage('contracts', prefix+'-'+m, ensemble, unwrapped_semantics={'coordinates_checked': 1, 'comparison': {'test': True}}))
            if ensemble == 'npt_scr':
                for m in ('rebuild', 'affine'): records.append(self.stage('contracts', prefix+'-'+m+'-repeat', ensemble, unwrapped_semantics={'coordinates_checked': 1, 'comparison': {'test': True}}))
        for b in BACKENDS:
            for source, destination in itertools.product((1, 2, 4), RANKS):
                for m in ('source', *MODES): records.append(self.stage('contracts', f'restart-{b}-from{source}-to{destination}-{m}', 'npt_scr'))
            for source in RANKS:
                for m in ('source', *MODES): records.append(self.stage('contracts', f'restart-{b}-from{source}-to1-{m}', 'npt_scr'))
        self.report('contracts', records)
        negative_names = ('invalid-mode', 'mismatched-mode', 'partition-overlap-invalid', 'partition-mismatch',
                          'partition-npt', 'initial-fallback', 'runtime-geometry', 'multi-box-displacement',
                          'empty-off', 'empty-rebuild', 'empty-affine')
        for b in BACKENDS:
            records = [self.stage('negatives-'+b, name, environment={'DMGMD_COMM_BACKEND': b}) for name in negative_names]
            self.report('negatives-'+b, records)
        for ensemble, p, b, m in itertools.product(('npt_ber', 'npt_scr'), RANKS, BACKENDS, ('rebuild', 'affine')):
            directory = f'pmpi/{ensemble}-P{p}-{b}-{m}'; records = []
            delta = {'thermo': 2, 'reason': 4, 'bcast2': 4 if ensemble == 'npt_scr' else 2, 'preflight': 0,
                     'other_allreduce': 0, 'gather': 0, 'gatherv': 0, 'allgather': 0, 'allgatherv': 0}
            for steps in (4, 6):
                rec = self.stage(directory, f'steps-{steps}', ensemble, steps=steps,
                    environment={'DMGMD_COMM_BACKEND': b, 'DMGMD_DOMAIN_NPT': m})
                rec['command'] = ['mpiexec', '-n', str(p), str(self.exe)]
                if steps == 6: rec['delta_by_rank'] = {str(i): delta for i in range(p)}
                records.append(rec)
            self.report(directory, records)
        directory = self.evidence / 'scalar'; directory.mkdir()
        stream = ''.join(f'{i} 0x1p+0 0x1p+0 0x1p+0\n' for i in range(12))
        records = []
        for p in (1, 2, 4):
            (directory / f'p{p}.stdout').write_text(stream); (directory / f'p{p}.stderr').write_text('')
            records.append({'command': ['mpiexec', '-n', str(p), str(self.exe)], 'status': 'PASS', 'returncode': 0})
        self.report('scalar', records, scalar_sha256=self.digest)

    def generate(self, name='proof'):
        class Args: pass
        args = Args(); args.evidence = self.evidence; args.candidate = self.exe; args.output = self.root / name
        args.pressure_fixture = self.fixture
        with patch.object(ds.pressure_oracle, 'jitter_model', return_value='mock'), \
             patch.object(ds.pressure_oracle, 'jitter_derivative_checks', return_value=self.reference_proof['finite_difference']), \
             patch.object(ds.pressure_oracle, 'validate_jitter_proof', return_value=self.reference_proof):
            ds.generate_gate_proofs(args)
        return args.output

    def test_full_matrix_and_mutations(self):
        proof = self.generate()
        ds.validate_gate_proofs(proof/'rng-proof.json', proof/'deterministic-proof.json', self.exe, deep=False)
        path = self.evidence/'contracts'/'results.json'; original = path.read_text()
        report = json.loads(original); report['records'].pop(); ds.write_json(path, report)
        with self.assertRaisesRegex(ValueError, 'report identity'): ds.validate_gate_proofs(proof/'rng-proof.json', proof/'deterministic-proof.json', self.exe, deep=False)
        with self.assertRaisesRegex(ValueError, 'contracts matrix'): self.generate('missing')
        path.write_text(original)
        stage = self.evidence/'pressure'/'s0-p1-HostStaged-off-r0'/'stdout.log'; stage.write_text('altered')
        with self.assertRaisesRegex(ValueError, 'artifact changed'): self.generate('tamper')
        stage.write_text('stdout')
        path = self.evidence/'pmpi'/'npt_scr-P4-CudaAware-affine'/'results.json'
        report = json.loads(path.read_text()); report['records'][1]['delta_by_rank']['0']['bcast2'] = 999; ds.write_json(path, report)
        with self.assertRaisesRegex(ValueError, 'PMPI counts'): self.generate('bad-combination')

    def test_missing_pmpi_and_wrong_backend_are_rejected(self):
        path = self.evidence/'pmpi'/'npt_scr-P4-CudaAware-affine'/'results.json'
        original = path.read_text(); path.unlink()
        with self.assertRaisesRegex(ValueError, 'incomplete PMPI'): self.generate('missing-pmpi')
        path.write_text(original)
        path = self.evidence/'negatives-CudaAware'/'results.json'
        report = json.loads(path.read_text()); report['records'][0]['environment']['DMGMD_COMM_BACKEND'] = 'HostStaged'
        ds.write_json(path, report)
        with self.assertRaisesRegex(ValueError, 'negative matrix'): self.generate('bad-backend')

    def test_rng_and_unwrapped_evidence_are_required(self):
        path = self.evidence/'scalar'/'p4.stdout'; original = path.read_text()
        path.write_text(original.replace('11 0x1p+0', '11 0x2p+0'))
        with self.assertRaisesRegex(ValueError, 'streams differ'): self.generate('bad-rng')
        path.write_text(original)
        path = self.evidence/'contracts'/'results.json'; report = json.loads(path.read_text())
        record = next(r for r in report['records'] if '-late-unwrapped-' in r['stage'])
        del record['unwrapped_semantics']; ds.write_json(path, report)
        with self.assertRaisesRegex(ValueError, 'late unwrapped'): self.generate('bad-unwrapped')

    def test_pressure_requires_reference_and_all_six_differences(self):
        path = self.evidence/'pressure'/'results.json'; original = path.read_text()
        report = json.loads(original); report['records'].pop(); ds.write_json(path, report)
        with self.assertRaisesRegex(ValueError, 'pressure oracle matrix'): self.generate('pressure-missing')
        path.write_text(original)
        report = json.loads(original); report['checks']['finite_difference']['derivatives'].pop(); ds.write_json(path, report)
        with self.assertRaisesRegex(ValueError, 'pressure oracle checks'): self.generate('pressure-fd-missing')
        path.write_text(original)
        report = json.loads(original); report['reference_proof']['sha256'] = '0' * 64; ds.write_json(path, report)
        with self.assertRaisesRegex(ValueError, 'reference proof mismatch'): self.generate('pressure-wrong-reference')
        path.write_text(original)
        report = json.loads(original); report['checks']['local_finite_difference'][0]['derivatives'][0]['pass'] = False
        ds.write_json(path, report)
        with self.assertRaisesRegex(ValueError, 'local pressure finite difference'): self.generate('pressure-local-fd')

# --- Merged from test_domain_statistics_batch.py ---
"""Serial batch orchestration with real synthetic child processes, never MD."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import domain_statistics as ds


FAKE_RUNNER = '''import argparse, hashlib, json, shutil, sys
from pathlib import Path
p=argparse.ArgumentParser(); p.add_argument('action'); p.add_argument('--job'); p.add_argument('--output'); p.add_argument('--inputs'); p.add_argument('--freeze'); a,_=p.parse_known_args()
if a.job == 'bad': sys.exit(7)
out=Path(a.output); out.mkdir(); inputs=Path(a.inputs); frozen=Path(a.freeze)
job=json.loads(frozen.read_text())['jobs'][a.job]
for src,dst in ((job['model'],'model.xyz'),(job['run'],'run.in'),('nep.txt','nep.txt')): shutil.copyfile(inputs/src,out/dst)
for n in ('thermo.out','stdout.log','stderr.log'): (out/n).write_text(n)
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
record={'status':'PASS','job':a.job,'metadata':job,'freeze_sha256':sha(frozen),
 'input_sha256':{n:sha(out/n) for n in ('model.xyz','run.in','nep.txt')},
 'thermo_sha256':sha(out/'thermo.out'),'log_sha256':{n:sha(out/n) for n in ('stdout.log','stderr.log')}}
(out/'record.json').write_text(json.dumps(record))
if a.job == 'tamper': (out/'thermo.out').write_text('altered after record')
'''
FAKE_ANALYZER = '''import argparse, json, os
from pathlib import Path
p=argparse.ArgumentParser(); p.add_argument('--output'); p.add_argument('--evidence'); a,_=p.parse_known_args()
fd=os.open(Path(a.evidence)/'.domain-npt-analysis-started',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o644); os.close(fd)
Path(a.output).write_text(json.dumps({'status':'PASS'}))
'''


class BatchTests(unittest.TestCase):
    def run_batch(self, root, names, output):
        scripts = root/'scripts'; scripts.mkdir(exist_ok=True)
        (scripts/'domain_statistics.py').write_text(FAKE_RUNNER)
        (scripts/'analyze_domain_statistics.py').write_text(FAKE_ANALYZER)
        inputs = root/'inputs'; inputs.mkdir(exist_ok=True)
        for name in ('model', 'run', 'nep.txt'): (inputs/name).write_text(name)
        ds.write_json(inputs/'inventory.json', {'files': {n: ds.sha(inputs/n) for n in ('model','run','nep.txt')}})
        jobs = {n: {'model':'model','run':'run'} for n in names}
        freeze = root/'freeze.json'; ds.write_json(freeze, {'jobs':jobs})
        class Args: pass
        a=Args(); a.inputs=inputs; a.freeze=freeze; a.output=output
        a.registration=a.candidate=a.environment_proof=a.rng_proof=a.deterministic_proof=a.acf_helper=freeze
        a.devices='0,1,2,3'; a.timeout=30
        with patch.object(ds, 'HERE', scripts), patch.object(ds, 'validate_freeze', return_value={'jobs':jobs}):
            ds.formal_batch(a)

    def test_stops_at_failed_child_and_refuses_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); output=root/'batch'
            with self.assertRaisesRegex(RuntimeError, 'job failed: bad'): self.run_batch(root, ['one','bad','third'], output)
            progress=json.loads((output/'progress.json').read_text())
            self.assertEqual(progress['status'], 'STOPPED')
            self.assertEqual(progress['jobs']['one']['status'], 'PASS')
            self.assertEqual(progress['jobs']['bad']['returncode'], 7)
            self.assertEqual(progress['jobs']['bad']['status'], 'FAIL')
            self.assertNotIn('third', progress['jobs'])
            self.assertIsNone(progress['analysis'])
            before=ds.sha(output/'evidence'/'one'/'record.json')
            with self.assertRaises(FileExistsError): self.run_batch(root, ['one','bad','third'], output)
            self.assertEqual(ds.sha(output/'evidence'/'one'/'record.json'), before)

    def test_complete_batch_analyzes_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); output=root/'batch'
            self.run_batch(root, ['one','two'], output)
            progress=json.loads((output/'progress.json').read_text())
            self.assertEqual(progress['status'], 'COMPLETE')
            self.assertEqual(progress['analysis']['status'], 'PASS')
            self.assertTrue((output/'evidence'/'.domain-npt-analysis-started').is_file())
            with self.assertRaises(FileExistsError): self.run_batch(root, ['one','two'], output)
            self.assertEqual(len(list((output/'batch-logs').glob('analysis.stdout'))), 1)

    def test_exit_zero_does_not_hide_changed_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); output=root/'batch'
            with self.assertRaisesRegex(ValueError, 'thermo changed'):
                self.run_batch(root, ['one','tamper','third'], output)
            progress=json.loads((output/'progress.json').read_text())
            self.assertEqual(progress['jobs']['tamper']['returncode'], 0)
            self.assertEqual(progress['jobs']['tamper']['status'], 'FAIL')
            self.assertNotIn('third', progress['jobs'])
            self.assertIsNone(progress['analysis'])

if __name__ == "__main__":
    unittest.main()
