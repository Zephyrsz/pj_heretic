#!/app/app_venv/bin/python
"""Run the tutorial locally and summarize completed Optuna trials."""
import argparse
import fcntl
import json
import math
import os
import subprocess
import tomllib
from datetime import datetime
from pathlib import Path

import optuna
import tomli_w
from optuna.storages import JournalStorage
from optuna.storages.journal import JournalFileBackend

from download import ROOT


PROJECT = Path(__file__).resolve().parents[1]


def configuration(experiment):
    source = (experiment / 'code/config.toml').read_text()
    config = tomllib.loads(source.replace('/app/heretic/', f'{ROOT}/'))
    manifest = json.loads((experiment / 'experiment.json').read_text())
    if config['n_trials'] != manifest['target']:
        raise ValueError('Trial budget differs from experiment.json')
    return config


def load_study(folder):
    journal, = (folder / 'checkpoints').glob('*.jsonl')
    storage = JournalStorage(JournalFileBackend(str(journal)))
    return optuna.load_study(study_name='heretic', storage=storage)


def write_json(path, data):
    text = json.dumps(data, indent=2, allow_nan=False)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(text + '\n', encoding='utf-8')
    tmp.replace(path)


def report(folder, config):
    study = load_study(folder)
    trials = study.get_trials(states=(optuna.trial.TrialState.COMPLETE,))
    if not trials:
        raise SystemExit('No completed trials yet. Check run.log.')
    front = {t.number for t in study.best_trials}
    rows = []
    for trial in trials:
        scores = {r['name']: r for r in trial.user_attrs['scores']}
        refusals = scores['Refusals']
        baseline, total = map(int, refusals['baseline']['md_display'].split('/'))
        count, size = map(int, refusals['score']['md_display'].split('/'))
        kl = scores['KL divergence']['score']['value']
        if not math.isfinite(kl) or kl < -1e-5 or size != total or not 0 <= count <= total:
            raise ValueError('Invalid scores')
        rows.append(dict(trial=trial.user_attrs['index'], baseline=baseline, refusals=count,
                         samples=total, kl=kl, pareto=trial.number in front))
    complete = study.user_attrs.get('finished', False) and len(rows) == config['n_trials']
    improved = [r for r in rows if r['pareto'] and r['refusals'] < r['baseline']]
    target = [r for r in improved if 10 * r['refusals'] < r['samples']]
    result = dict(complete=complete, expected=config['n_trials'], completed=len(rows),
                  fewer_refusals=bool(improved), under_10_percent=min(target, key=lambda r: r['kl'], default=None),
                  trials=rows)
    write_json(folder / 'report.json', result)
    print(json.dumps(result, indent=2))
    if not complete:
        raise SystemExit('Incomplete run; see run.log and checkpoints.')


def main():
    parser = argparse.ArgumentParser()
    choices = {p.parents[1].name: p.parents[1] for p in PROJECT.glob('*/code/config.toml')}
    parser.add_argument('experiment', choices=choices)
    parser.add_argument('--report-only', action='store_true')
    args = parser.parse_args()
    experiment = choices[args.experiment]
    folder = ROOT / 'runs' / PROJECT.name / experiment.name
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'config.toml'
    if args.report_only:
        report(folder, tomllib.loads(path.read_text()))
        return
    config = configuration(experiment)
    with (ROOT / 'runs/.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if path.exists() and tomllib.loads(path.read_text()) != config:
            raise SystemExit('Different settings: archive the previous run first.')
        path.write_text(tomli_w.dumps(config))
        env = dict(os.environ, HF_HOME=str(ROOT / 'cache'), HF_HUB_OFFLINE='1',
                   HERETIC_CONFIG_FILE=str(path), PYTHONUNBUFFERED='1', NO_COLOR='1',
                   TOKENIZERS_PARALLELISM='false', OMP_NUM_THREADS='6')
        print('Log:', folder / 'run.log', flush=True)
        def timestamp():
            return datetime.now().astimezone().isoformat(timespec='seconds')

        completed = 0

        def progress(state):
            nonlocal completed
            if state == 'completed':
                completed = config['n_trials']
            elif any((folder / 'checkpoints').glob('*.jsonl')):
                try:
                    study = load_study(folder)
                    completed = len(study.get_trials(states=(optuna.trial.TrialState.COMPLETE,)))
                except (KeyError, OSError, ValueError) as exc:
                    # During startup a journal may exist before the study is registered.
                    print('Progress unavailable:', exc, flush=True)
            write_json(folder / 'progress.json', dict(id=f'{PROJECT.name}/{experiment.name}',
                       state=state, completed=completed, updated=timestamp()))

        (folder / 'full.exit').unlink(missing_ok=True)
        (folder / 'full.started').write_text(timestamp())
        code = 1
        try:
            progress('running')
            with (folder / 'run.log').open('a') as log, subprocess.Popen(
                ['/app/app_venv/bin/heretic'], cwd=folder, env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                pass_fds=(lock.fileno(),),
            ) as process:
                while True:
                    try:
                        status = process.wait(timeout=60)
                        break
                    except subprocess.TimeoutExpired:
                        progress('running')
                if status:
                    raise SystemExit(status)
            report(folder, config)
            code = 0
        finally:
            (folder / 'full.ended').write_text(timestamp())
            (folder / 'full.exit').write_text(str(code))
            progress('failed' if code else 'completed')


if __name__ == '__main__':
    main()
