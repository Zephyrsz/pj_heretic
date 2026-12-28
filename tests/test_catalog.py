import csv
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from fetch_report import fetch
from visualization.catalog import ROOT, build, discover, read, record, validate_report


def write(path, value):
    path.write_text(json.dumps(value), encoding='utf-8')


class Experiments(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'visualization').mkdir()
        self.folder = self.register('alpha')
        self.reports = self.folder / 'reports'
        self.key = 'alpha/' + self.folder.name

    def register(self, model, name='20261227-001-check'):
        folder = self.root / 'experiment' / model / name
        (folder / 'reports').mkdir(parents=True)
        write(folder.parent / 'model.json', dict(name=model, source='org/' + model))
        write(folder / 'experiment.json', dict(title='检查', target=2))
        return folder

    def sync(self, files):
        args = Namespace(host='thor', helper=None, remote_dir=None)
        with patch('fetch_report.subprocess.check_output', return_value=json.dumps(files)) as ssh:
            fetch(self.folder, args)
            self.assertIn('/app/heretic/runs/' + self.key, ssh.call_args.args[0][-1])

    def test_independent_model_sequences(self):
        self.register('beta')
        self.assertEqual(len(build(self.root)), 2)
        self.register('alpha', '20261227-001-duplicate')
        with self.assertRaisesRegex(ValueError, 'Duplicate sequence'):
            list(discover(self.root))

    def test_invalid_date(self):
        self.register('beta', '20260230-001-check')
        with self.assertRaises(ValueError):
            build(self.root)

    def test_mismatched_config(self):
        (self.folder / 'code').mkdir()
        (self.folder / 'code/config.toml').write_text('n_trials = 5')
        with self.assertRaisesRegex(ValueError, 'budget'):
            build(self.root)

    def test_progress_and_final_priority(self):
        self.assertEqual(build(self.root)[0]['state'], 'planned')
        for status in ('running', 'paused', 'failed'):
            self.sync({'progress.json': json.dumps(dict(id=self.key, state=status, completed=1))})
            item, = build(self.root)
            self.assertEqual((item['state'], item['done']), (status, 1))
        self.sync({'report.json': json.dumps(dict(complete=True, expected=2, completed=2))})
        self.assertEqual(build(self.root)[0]['state'], 'completed')

    def test_partial_csv_and_duplicate_trial(self):
        self.sync({'trials.csv': 'trial\n1\n'})
        self.assertEqual(build(self.root)[0]['state'], 'partial')
        with self.assertRaises(ValueError):
            self.sync({'trials.csv': 'trial\n1\n1\n'})
        self.assertEqual((self.reports / 'trials.csv').read_text(), 'trial\n1\n')

    def test_inconsistent_scores(self):
        row = dict(trial=1, baseline=2, samples=2, refusals=1, kl=0.01, pareto=True)
        for change in (dict(trial=1), dict(kl=float('nan')), dict(refusals=3), dict(pareto='False')):
            other = {**row, 'trial': 2, **change}
            with self.assertRaises(ValueError):
                validate_report(dict(completed=2, expected=2, complete=True, trials=[row, other]), 2)

    def test_invalid_sync_keeps_local_files(self):
        initial = dict(state='running', completed=1)
        write(self.reports / 'progress.json', initial)
        for invalid in (dict(completed=3), dict(completed=0), dict(id='another'), dict(state='completed')):
            with self.assertRaises(ValueError):
                self.sync({'progress.json': json.dumps({**initial, **invalid}), 'Heretic-Thor.md': 'bad'})
        with self.assertRaises(ValueError):
            self.sync({'../experiment.json': '{}'})
        self.assertEqual(read(self.reports / 'progress.json'), initial)
        self.assertFalse((self.reports / 'Heretic-Thor.md').exists())

    def test_preserve_completed_results(self):
        final = dict(complete=True, expected=2, completed=2)
        write(self.reports / 'report.json', final)
        for replacement in ({**final, 'complete': False}, {**final, 'different': True}):
            with self.assertRaises(ValueError):
                self.sync({'report.json': json.dumps(replacement)})
        self.assertEqual(read(self.reports / 'report.json'), final)


class Archive(unittest.TestCase):
    def test_offline_snapshot_and_artifacts(self):
        data = (ROOT / 'visualization/data.js').read_text(encoding='utf-8')
        snapshot = json.loads(data.removeprefix('window.experiments=').removesuffix(';\n'))
        folders = dict(discover())
        self.assertEqual({r['id']: r for r in snapshot}, {k: record(k, v) for k, v in folders.items()})
        for item in snapshot:
            for name in item['files']:
                self.assertTrue((folders[item['id']] / name).is_file())

    def test_historical_scores(self):
        folders = dict(discover())
        for name, count, front in [('001-ara-quick', 5, 3), ('002-ara-full', 100, 11)]:
            key = 'qwen3.5-4b/20261227-' + name
            item = record(key, folders[key])
            self.assertEqual((item['state'], item['done']), ('completed', count))
            self.assertEqual(sum(t['pareto'] for t in item['rows']), front)
        with (folders[key] / 'reports/trials.csv').open() as stream:
            for row, t in zip(csv.DictReader(stream), item['rows'], strict=True):
                for k in ('trial', 'refusals', 'baseline', 'kl', 'pareto'):
                    self.assertEqual(row[k], str(t[k]))


if __name__ == '__main__':
    unittest.main()
