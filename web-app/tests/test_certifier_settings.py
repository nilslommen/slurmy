"""Certifier settings in imported CSVs and commands, and problem paths shown from their git clone."""
import _bootstrap  # noqa: F401 -- support direct unittest discovery
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest

from slurmy_web import workflows
from slurmy_web.app import shown_paths


class CertifierSettingsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_imported_certifier_folder_is_relative_to_the_csv(self):
        (self.root / 'solver').mkdir(); (self.root / 'checker').mkdir()
        row = dict(solver_name='KoAT', command='./koat', solver_directory='solver', wc_limit=1, cpu_limit=1, mem_limit='1GB', cores=1,
                   certifier_directory='checker', certifier_command='sh check.sh {{certificate}}')
        (self.root / 'solvers.csv').write_text(workflows.csv_text([row], tuple(row)))
        for check_paths in (True, False):
            imported, = workflows.imported_rows(self.root / 'solvers.csv', configurations=True, check_paths=check_paths)
            self.assertEqual(Path(imported['certifier_directory']).resolve(), (self.root / 'checker').resolve())

    def test_postprocessor_may_read_the_certificate(self):
        (self.root / 'parse.py').write_text('print()')
        workflows.validate_postprocessor_command('python3 parse.py {{stdout}} {{certificate}}', str(self.root), allow_external=True)

    def test_problem_paths_behind_a_symlink_start_in_their_clone(self):
        clone = self.root / 'TPDB-ARI'; (clone / 'ITS').mkdir(parents=True)
        link = self.root / 'link'; link.symlink_to(clone)
        job = NS(metadata={'git_versions': [dict(kind='problems', folder=os.path.realpath(clone))]})
        self.assertEqual(shown_paths(job, [str(link / 'ITS/01.ari')]), {str(link / 'ITS/01.ari'): 'ITS/01.ari'})


if __name__ == '__main__':
    unittest.main()
