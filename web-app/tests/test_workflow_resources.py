"""Workflow-level solver-problem pair resources seed new solvers; solvers can reset to them."""
import _bootstrap  # noqa: F401 -- support direct unittest discovery
from pathlib import Path
import unittest

STATIC = Path(__file__).parents[1] / 'slurmy_web'


class WorkflowResourceTests(unittest.TestCase):
    def test_each_solver_resources_section_has_a_reset_button(self):
        template = (STATIC / 'templates/new.html').read_text()
        limits = template[template.index('data-solver-section="limits"'):]
        self.assertIn('data-reset-resources>Reset to workflow solver-problem pair resources</button>', limits[:600])

    def test_builder_creates_saves_and_applies_workflow_resources(self):
        source = (STATIC / 'static/builder.js').read_text()
        template = (STATIC / 'templates/new.html').read_text()
        defaults = template.index('<details id="workflow-defaults"')
        self.assertIn('<summary><span>Workflow Defaults</span>', template[defaults:defaults+200])
        self.assertLess(defaults, template.index('id="workflow-postprocessing"'))
        for text in ("section.id='workflow-resources'", "$('#workflow-postprocessing').before(section)", "function updateWorkflowDefaults(){",
                     "data.pair_resources=workflowResourceValues();", "if(workflowResources)applyWorkflowResources(node);",
                     "const saved=initial.pair_resources;"):
            self.assertIn(text, source)

    def test_builder_has_workflow_certifier_defaults_and_a_reset_per_solver(self):
        source = (STATIC / 'static/builder.js').read_text()
        template = (STATIC / 'templates/new.html').read_text()
        certifier = template[template.index('data-solver-section="certifier"'):]
        self.assertIn('data-reset-certifier>Reset to workflow certifier</button>', certifier[:700])
        for text in ("section.id='workflow-certifier'", "$('#workflow-postprocessing').before(section);", "const saved=initial.certifier_defaults;",
                     "if(workflowCertifier)applyWorkflowCertifier(node);", "data.certifier_defaults=",
                     # Loaded solvers keep exactly their own certifier, or none.
                     "fill(card,{...NO_CERTIFIER,...values,"):
            self.assertIn(text, source)

    def test_shared_certifier_becomes_the_default_of_a_copied_workflow(self):
        import csv, io, shutil, tempfile
        from slurmy_web import workflows
        repository = Path(__file__).parents[2]
        with tempfile.TemporaryDirectory() as folder:
            # The example's relative paths need the repository's layout around it.
            root = Path(folder); (root / 'workflows/example-workflows').mkdir(parents=True)
            (root / 'implementation').symlink_to(repository / 'implementation')
            for name in ('example-solvers', 'example-problems'):
                (root / 'workflows' / name).symlink_to(repository / 'workflows' / name)
            directory = root / 'workflows/example-workflows/example'
            shutil.copytree(repository / 'workflows/example-workflows/example-vampire', directory)
            checker = Path(folder) / 'checker'; checker.mkdir()
            rows = list(csv.DictReader(io.StringIO((directory / 'solvers.csv').read_text())))
            def save(rows):
                (directory / 'solvers.csv').write_text(workflows.csv_text(rows, tuple(c for c in workflows.COLUMNS if c != 'problem')))
            for row in rows:
                row.update(certifier_directory=str(checker), certifier_command='sh check.sh {{certificate}}', certifier_required='true')
            save(rows)
            self.assertEqual(workflows.decisions(directory)['certifier_defaults']['certifier_command'], 'sh check.sh {{certificate}}')
            rows[0]['certifier_command'] = ''; rows[0]['certifier_directory'] = ''
            save(rows)
            self.assertNotIn('certifier_defaults', workflows.decisions(directory))


if __name__ == '__main__':
    unittest.main()
