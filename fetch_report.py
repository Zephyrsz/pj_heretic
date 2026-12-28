"""Refresh one experiment from an SSH host without running the model."""
import argparse
import importlib.util
import json
import re
import shlex
import subprocess
import tempfile
from pathlib import Path

from visualization.catalog import build, discover, read, record


def fetch(folder, args):
    meta = read(folder / 'experiment.json')
    namespace = f'{folder.parent.name}/{folder.name}'
    directory = args.remote_dir or meta.get('remote', f'/app/heretic/runs/{namespace}')
    if not directory or not re.fullmatch('/[A-Za-z0-9_./-]+', directory) or '..' in Path(directory).parts:
        raise ValueError('Choose a registered remote run or specify --remote-dir')
    names = ['report.json', 'trials.csv', 'Heretic-Thor.html', 'Heretic-Thor.md', 'progress.json']
    code = f'''from pathlib import Path
import json
print(json.dumps({{f: Path(f).read_text() for f in {names!r} if Path(f).is_file() and not Path(f).is_symlink()}}))'''
    command = f'cd {shlex.quote(directory)} && python3 -c {shlex.quote(code)}'
    if args.helper:
        spec = importlib.util.spec_from_file_location('thor_remote', args.helper.resolve())
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        data = helper.run(command, capture=True, check=True, timeout=60).stdout
    else:
        data = subprocess.check_output(['ssh', '--', args.host, command], text=True, timeout=60)
    files = json.loads(data)
    if not isinstance(files, dict) or not files or not set(files) <= set(names):
        raise ValueError('No supported report files')
    reports = folder / 'reports'
    if reports.is_symlink():
        raise ValueError('Refusing to write through a reports symlink')
    reports.mkdir(exist_ok=True)
    current = record(namespace, folder)
    # Validate the merged snapshot before touching any existing report.
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        pending = Path(staging)
        for name in names:
            if name in files:
                (pending / name).write_text(files[name], encoding='utf-8')
            elif (reports / name).is_file():
                (pending / name).write_bytes((reports / name).read_bytes())
        if current['state'] == 'completed' and (reports / 'report.json').exists():
            if 'report.json' not in files or read(pending / 'report.json') != read(reports / 'report.json'):
                raise ValueError('Finished results are immutable; register a new experiment')
        updated = record(namespace, folder, pending)
        if updated['done'] < current['done']:
            raise ValueError('Refusing to roll back progress')
        for name in files:
            (pending / name).replace(reports / name)


if __name__ == '__main__':
    registry = dict(discover())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('experiment', choices=registry)
    connection = parser.add_mutually_exclusive_group(required=True)
    connection.add_argument('--host', help='SSH host alias')
    connection.add_argument('--helper', type=Path, help='Trusted local Thor remote.py')
    parser.add_argument('--remote-dir', help='Override remote run directory')
    args = parser.parse_args()
    fetch(registry[args.experiment], args)
    build()
    print('Updated:', args.experiment)
