import csv
import json
import math
import re
import tomllib
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATES = {'planned', 'running', 'paused', 'failed', 'completed', 'partial'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def discover(root=ROOT):
    seen = set()
    for manifest in sorted((root / 'experiment').glob('*/*/experiment.json')):
        folder = manifest.parent
        model = folder.parent
        if not re.fullmatch(r'[a-z0-9]+(?:[.-][a-z0-9]+)*', model.name):
            raise ValueError(f'Invalid model ID: {model.name}')
        if not re.fullmatch(r'\d{8}-\d{3}-[a-z0-9]+(?:-[a-z0-9]+)*', folder.name):
            raise ValueError(f'Invalid experiment ID: {folder.name}')
        datetime.strptime(folder.name[:8], '%Y%m%d')
        key = (model.name, folder.name[:12])
        if key in seen:
            raise ValueError(f'Duplicate sequence: {key}')
        seen.add(key)
        yield f'{model.name}/{folder.name}', folder


def validate_report(report, target):
    rows = report.get('trials', [])
    n = report['completed']
    if (type(n) is not int or target is None or not 0 <= n <= target
            or type(report['expected']) is not int or report['expected'] != target):
        raise ValueError('Inconsistent trial budget or progress')
    if type(report['complete']) is not bool or (report['complete'] and n != target):
        raise ValueError('Invalid completion flag')
    if 'trials' in report:
        if len(rows) != n or len({r['trial'] for r in rows}) != n:
            raise ValueError('Missing or duplicate trials')
        for r in rows:
            if any(type(r[k]) is not int for k in ('trial', 'samples', 'refusals', 'baseline')):
                raise ValueError('Trial IDs and counts must be integers')
            if type(r['pareto']) is not bool or type(r['kl']) not in (int, float):
                raise ValueError('Invalid Pareto flag or KL')
            if not 1 <= r['trial'] <= target or not math.isfinite(r['kl']) or r['kl'] < -1e-5:
                raise ValueError('Invalid trial number or KL')
            if not (0 <= r['refusals'] <= r['samples'] and 0 <= r['baseline'] <= r['samples'] and r['samples'] > 0):
                raise ValueError('Invalid counts')
    return rows


def record(namespace, folder, reports=None):
    model = read(folder.parent / 'model.json')
    meta = read(folder / 'experiment.json')
    target = meta['target']
    if target is not None and (type(target) is not int or target <= 0):
        raise ValueError(f'Invalid target: {namespace}')
    config = folder / 'code/config.toml'
    if config.is_file() and tomllib.loads(config.read_text()).get('n_trials', target) != target:
        raise ValueError(f'Trial budget differs from config: {namespace}')
    if reports is None:
        reports = folder / 'reports'
    rows, done, state, updated = [], 0, 'planned', None
    if (reports / 'report.json').exists():
        report = read(reports / 'report.json')
        rows = validate_report(report, target)
        done = report['completed']
        state = 'completed' if report['complete'] else 'partial'
    if (reports / 'trials.csv').exists():
        with (reports / 'trials.csv').open(encoding='utf-8') as data:
            ids = [int(r['trial']) for r in csv.DictReader(data)]
        if len(ids) != len(set(ids)) or any(not 1 <= i <= (target or 0) for i in ids):
            raise ValueError(f'Invalid CSV trial IDs: {namespace}')
        if state == 'completed' and len(ids) != done:
            raise ValueError(f'CSV and report disagree: {namespace}')
        if state != 'completed':
            done, state = max(done, len(ids)), 'partial'
    if (reports / 'progress.json').exists():
        progress = read(reports / 'progress.json')
        status, n = progress['state'], progress['completed']
        if (progress.get('id', namespace) != namespace or status not in STATES
                or type(n) is not int or not 0 <= n <= (target or 0)
                or (status == 'completed' and n != target) or (status == 'planned' and n)):
            raise ValueError(f'Inconsistent progress: {namespace}')
        if state != 'completed' and n >= done:
            state, done = status, n
        if status == state and n == done:
            updated = progress.get('updated')
    files = sorted(p for p in reports.glob('**/*') if p.is_file() and not p.is_symlink()
                   and 'archify' not in p.parts and p.suffix in {'.html', '.md', '.csv', '.json', '.pdf'})
    files.sort(key=lambda p: ['.html', '.md', '.pdf', '.csv', '.json'].index(p.suffix))
    return dict(id=namespace, model=model['name'], source=model['source'], layers=model.get('layers'),
                title=meta['title'], target=target, done=done, state=state, updated=updated, rows=rows,
                files=['reports/' + p.relative_to(reports).as_posix() for p in files],
                config=config.is_file())


def build(root=ROOT):
    records = [record(name, folder) for name, folder in discover(root)]
    records.sort(key=lambda r: r['id'].split('/')[1], reverse=True)
    data = json.dumps(records, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    path = root / 'visualization/data.js'
    path.with_suffix('.tmp').write_text('window.experiments=' + data + ';\n', encoding='utf-8')
    path.with_suffix('.tmp').replace(path)
    return records


if __name__ == '__main__':
    for item in build():
        print(item['id'], item['state'], item['done'], '/', item['target'] or '-')
