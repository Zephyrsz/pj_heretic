#!/app/app_venv/bin/python
"""Fetch the pinned tutorial snapshots; resume partial transfers and verify files."""
import hashlib
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(os.environ.get('HERETIC_ROOT', '/app/heretic')).resolve()
MODEL = ROOT / 'models/Qwen3.5-4B'
SNAPSHOTS = [
    ('models', 'Qwen/Qwen3.5-4B', '851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a', MODEL),
    ('datasets', 'mlabonne/harmless_alpaca', '02c6a92cfcf11bb0c387334f8146d149d65b587f', ROOT / 'data/harmless_alpaca'),
    ('datasets', 'mlabonne/harmful_behaviors', '01cead01398926d81f7c52bdb790ee8cf77ebba7', ROOT / 'data/harmful_behaviors'),
]
CURL = ['curl', '-fsSL', '--retry', '5', '--connect-timeout', '20', '--speed-limit', '1000', '--speed-time', '90']


def valid(path, meta):
    if not path.is_file() or path.stat().st_size != meta['size']:
        return False
    with path.open('rb') as stream:
        if 'lfs' in meta:
            return hashlib.file_digest(stream, 'sha256').hexdigest() == meta['lfs']['sha256']
        # The Hub reports Git blob IDs for small files.
        digest = hashlib.sha1(f"blob {meta['size']}\0".encode())
        digest.update(stream.read())
        return digest.hexdigest() == meta['blobId']


def download(item):
    url, path, meta = item
    path.parent.mkdir(parents=True, exist_ok=True)
    if not valid(path, meta):
        part = path.with_name(path.name + '.part')
        if part.exists() and part.stat().st_size >= meta['size'] and not valid(part, meta):
            part.unlink()
        if not part.exists() or part.stat().st_size < meta['size']:
            subprocess.run([*CURL, '-C', '-', '-o', str(part), url], check=True)
        if not valid(part, meta):
            raise ValueError(f'Checksum mismatch: {part}')
        part.replace(path)
    print('verified', path.relative_to(ROOT), meta['size'], flush=True)


def main():
    jobs = []
    for kind, repo, rev, folder in SNAPSHOTS:
        api = f'https://huggingface.co/api/{kind}/{repo}/revision/{rev}?blobs=true'
        info = json.loads(subprocess.check_output([*CURL, api]))
        if info['sha'] != rev:
            raise ValueError(repo)
        base = 'https://huggingface.co/' + ('datasets/' if kind == 'datasets' else '')
        for meta in info['siblings']:
            name = meta['rfilename']
            if name.startswith('.') or not (folder / name).resolve().is_relative_to(folder):
                continue
            jobs.append((f'{base}{repo}/resolve/{rev}/{name}', folder / name, meta))
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(download, jobs))
    index = json.loads((MODEL / 'model.safetensors.index.json').read_text())
    for name in set(index['weight_map'].values()):
        if not (MODEL / name).is_file():
            raise FileNotFoundError(name)
    print('All snapshots verified.')


if __name__ == '__main__':
    main()
