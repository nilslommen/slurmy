"""Certifiers: a command that checks the certificate a solver wrote to {{certificate}}."""
import _bootstrap  # noqa: F401 -- support direct unittest discovery
import csv
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from postprocessing import apply_certifier
from slurmy import COLUMNS, SlurmyError, generate, read_pairs


class ApplyCertifierTests(unittest.TestCase):
    def test_verdict_is_added_to_the_display_and_data(self):
        data = apply_certifier({'status': 'Success', 'display': 'O(n^2)'}, 'certified', cpu=1.5, wall=2, memory_kib='')
        self.assertEqual(data, {'status': 'Success', 'display': 'O(n^2), certified', 'certified': 'yes',
                                'certifier': 'certified', 'certifier_cpu': '1.5', 'certifier_wall': '2'})

    def test_required_certificate_decides_a_success_and_keeps_the_claimed_status(self):
        for result, status in [('certified', 'Theorem'), ('rejected', 'Error'), ('no-certificate', 'Error'),
                               ('timeout', 'Unknown'), ('memory-out', 'Unknown'), ('error', 'Unknown')]:
            with self.subTest(result=result):
                data = apply_certifier({'status': 'Theorem'}, result, required=True)
                self.assertEqual((data['status'], data.get('claimed_status')), (status, None if status == 'Theorem' else 'Theorem'))
        # Without the requirement, the verdict is only shown.
        self.assertEqual(apply_certifier({'status': 'Theorem'}, 'rejected'), {'status': 'Theorem', 'certifier': 'rejected',
                                                                             'certified': 'no', 'display': 'non-certified'})

    def test_no_verdict_without_a_success(self):
        # Nothing proved, or no status at all (e.g. the solver hit a limit or printed nothing).
        for data in [{'status': 'GaveUp', 'display': 'MAYBE'}, {}, {'status': 'custom answer'}]:
            with self.subTest(data=data):
                self.assertEqual(apply_certifier(dict(data), 'no-certificate', required=True), {**data, 'certifier': 'no-certificate'})

    def test_verdict_comes_from_the_certifiers_own_exit_status(self):
        from portable_runtime import certifier_verdict
        for status, verdict in [('0', 'certified'), ('1', 'rejected'), ('126', 'error'), ('127', 'error'), ('137', 'error'),
                                ('', 'error'), ('x', 'error')]:
            with self.subTest(status=status):
                self.assertEqual(certifier_verdict(False, False, False, status), verdict)
        self.assertEqual(certifier_verdict(False, False, True, '0'), 'timeout')
        self.assertEqual(certifier_verdict(False, True, True, ''), 'memory-out')
        self.assertEqual(certifier_verdict(True, False, False, '0'), 'interrupted')


class CertifierPairsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = root = Path(temporary.name)
        self.runtime = root / 'runtime'; self.runtime.mkdir()
        shutil.copy2(Path(__file__).parent.parent / 'build/runsolver/runsolver', self.runtime / 'runsolver')
        self.checker = root / 'lean checker'; self.checker.mkdir()
        (self.checker / 'check.sh').write_text('#!/bin/sh\ngrep -q proved "$1"\n')
        self.problem = root / 'example.ari'; self.problem.touch()

    def pairs(self, **certifier):
        row = dict(solver_name='KoAT', command='./koat {{problem}} --certificate {{certificate}}', solver_directory=str(self.runtime),
                   problem=str(self.problem), wc_limit=60, cpu_limit=120, mem_limit='1GB', cores=2, threads_per_core=1, cpus='auto',
                   exclusive_cpu='false', exclusive_node='false', **certifier)
        with (self.root / 'jobpairs.csv').open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=COLUMNS); writer.writeheader(); writer.writerow(row)
        return self.root / 'jobpairs.csv'

    def test_limits_default_to_the_solvers_and_old_pairs_keep_their_keys(self):
        old, = read_pairs(self.pairs())
        self.assertNotIn('certifier', old)
        task, = read_pairs(self.pairs(certifier_directory=str(self.checker), certifier_command='sh check.sh {{certificate}}',
                                      certifier_wc_limit='300', certifier_required='true'))
        self.assertEqual(task['certifier'], dict(directory=str(self.checker), command='sh check.sh {{certificate}}', wc_limit=300,
                                                 cpu_limit=120, mem_limit=10**9, required=True))
        self.assertNotEqual(task['task_key'], old['task_key'])
        # A cluster: executable is not looked for on this computer.
        cluster, = read_pairs(self.pairs(certifier_directory=str(self.checker), certifier_command='cluster:lean {{certificate}}'))
        self.assertEqual(cluster['certifier']['command'], 'cluster:lean {{certificate}}')
        for broken in [dict(certifier_command='sh check.sh'), dict(certifier_directory=str(self.checker)),
                       dict(certifier_directory=str(self.checker), certifier_command='./missing')]:
            with self.subTest(broken=broken), self.assertRaises(SlurmyError):
                read_pairs(self.pairs(**broken))

    def test_generated_pair_runs_the_certifier_under_the_limiter_with_its_limits(self):
        jobpairs = self.pairs(certifier_directory=str(self.checker), certifier_command='sh check.sh {{certificate}} {{wc_limit}}',
                              certifier_wc_limit='300', certifier_mem_limit='2GB')
        (self.root / 'building.txt').write_text(str(self.runtime) + '\n\n')
        (self.root / 'limiter.txt').write_text(str(self.runtime / 'runsolver') + ' --wall-clock-limit {{wc_limit}} --rss-swap-limit {{mem_limit_mib}}'
                                               ' --watcher-data {{watcher_log}} --var {{var_file}} --solver-data {{solver_log}} {{solver_command}}')
        generate(jobpairs, self.root / 'building.txt', self.root / 'limiter.txt', get_computer_info=False)
        call = self.root / 'submit.sh.files/calls/0'
        self.assertIn('--certificate "$CERTIFICATE_FILE"', (call / 'solver.sh').read_text())
        certify = (call / 'certify.sh').read_text()
        self.assertIn('check.sh "$CERTIFICATE_FILE" 300', certify)
        # It stops if its folder is missing, and records its own exit status.
        self.assertRegex(certify, r'\ncd -- \S+lean.checker\S* \|\| exit 126\n')
        self.assertIn('> "$CERTIFIER_STATUS_FILE"', certify)
        limiter = (call / 'certifier_limiter.sh').read_text()
        self.assertIn('--wall-clock-limit 300 --rss-swap-limit 1908 --watcher-data "${CERTIFIER_WATCHER_LOG}"', limiter)
        self.assertIn('/bin/bash "$CALL_DIR/certify.sh"', limiter)
        self.assertIn('CERTIFIER=1\nCERTIFIER_WC_LIMIT=300\nCERTIFIER_REQUIRED=0\n', (call / 'config.sh').read_text())
        plan = (self.root / 'submit.sh.files/plans/batch_000000.sh').read_text()
        self.assertIn('WALL_SECONDS=515\n', plan)  # 60 + 60 WC + 30 overhead + 30 + 5 postprocessing + 300 + 30 for the certifier
        self.assertIn('MEMORY_MIB=2036\n', plan)  # the certifier's 2 GB, as the larger limit
        paths = (self.root / 'submit.sh.files/archive-paths.txt').read_bytes().decode().split('\0')
        self.assertIn(str(self.checker).lstrip('/'), paths)


@unittest.skipUnless(os.name == 'posix', 'The portable runtime requires POSIX')
class PortableCertifierTests(unittest.TestCase):
    def run_pair(self, certificate_text, required, status='Theorem', check='grep -q proved "$1"'):
        import portable_runtime as runtime
        import local_backend as local
        sys.path.insert(0, str(local.REPO / 'web-app'))
        from slurmy_web import workflows
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        with patch.dict(os.environ, SLURMY_LOCAL_ROOT=str(root / 'state')):
            directory = root / 'workflow'; directory.mkdir(); solver = root / 'solver'; solver.mkdir(); checker = root / 'checker'; checker.mkdir()
            (solver / 'solver').write_text(f'#!/bin/sh\necho "% SZS status {status}"\nprintf {certificate_text} > "$1"\n'); (solver / 'solver').chmod(0o755)
            (checker / 'check.sh').write_text(f'#!/bin/sh\necho checking "$1"\n{check}\n')
            problem = root / 'SET+1.p'; problem.write_text('cnf(a,axiom,p).')
            row = dict(solver_name='Example', solver_directory=str(solver), command='./solver {{certificate}}', problem=str(problem), cores=1,
                       threads_per_core=1, cpu_limit=5, wc_limit=5, mem_limit='64MiB', cpus='auto', exclusive_cpu='false', exclusive_node='false',
                       certifier_directory=str(checker), certifier_command='/bin/sh check.sh {{certificate}}', certifier_required=str(required).lower())
            (directory / 'solver-problem-pairs.csv').write_text(workflows.csv_text([row]))
            bundled = local.REPO / 'implementation/build/runsolver'
            (directory / 'building.json').write_text(json.dumps([dict(root=str(solver), recipe=''), dict(root=str(bundled), recipe=str(bundled / 'build.sh'), artifact='runsolver')]))
            (directory / 'resource-limiter.txt').write_text(str(bundled / 'runsolver') + ' --cpu-limit {{cpu_limit}} --wall-clock-limit {{wc_limit}} --rss-swap-limit {{mem_limit_mib}} --solver-data {{solver_log}} {{solver_command}}')
            (directory / 'Makefile').write_text('BATCH_SIZE := 1\nGET_COMPUTER_INFO := false\n')
            with patch.object(local.platform, 'system', return_value='Darwin'):
                local.prepare(directory)
            job = root / 'job'; shutil.copytree(directory / 'submit.sh.files', job)
            for source in (solver, checker):
                shutil.copytree(source, job / 'rootfs' / str(source).lstrip('/'))
            shutil.copy2(problem, job / 'rootfs' / str(problem).lstrip('/'))
            for sub in ['progress', 'results/index']:
                (job / sub).mkdir(parents=True, exist_ok=True)
            self.assertTrue(runtime.run_pair(job, json.loads((job / 'manifest.jsonl').read_text().strip()), 0))
            result = local.results(job)[0]
            import tarfile
            with tarfile.open(job / 'results' / result['archive']) as archive:
                names = [member.name for member in archive]
            return result, json.loads(result['postprocess_data']), names

    def test_checked_certificate(self):
        result, data, names = self.run_pair('proved', required=True)
        self.assertEqual((result['szs_status'], data['certified'], data['certifier'], data['display']), ('Theorem', 'yes', 'certified', 'certified'))
        self.assertTrue(any(name.endswith('.certifier.log') for name in names))
        self.assertTrue(any(name.endswith('.certificate') for name in names))

    def test_rejected_certificate_is_an_error_when_required(self):
        result, data, _ = self.run_pair('wrong', required=True)
        self.assertEqual((result['szs_status'], data['certified'], data['display']), ('Error', 'no', 'non-certified'))
        result, data, _ = self.run_pair('wrong', required=False)
        self.assertEqual((result['szs_status'], data['certified']), ('Theorem', 'no'))

    def test_certifier_that_cannot_run_leaves_the_certificate_unchecked(self):
        result, data, _ = self.run_pair('proved', required=True, check='exec ./missing-lean "$1"')
        self.assertEqual((result['szs_status'], data['certifier'], data['claimed_status']), ('Unknown', 'error', 'Theorem'))
        self.assertIn(data['certifier_return_code'], {'126', '127'})  # by shell: not executable, or not found

    def test_certifier_runs_only_for_a_success(self):
        result, data, names = self.run_pair('proved', required=True, status='GaveUp')
        self.assertEqual(result['szs_status'], 'GaveUp'); self.assertNotIn('certifier', data)
        self.assertFalse(any('.certifier' in name for name in names))


if __name__ == '__main__':
    unittest.main()
