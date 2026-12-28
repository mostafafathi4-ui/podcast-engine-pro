"""Build a private Windows x64 offline backup using Git HEAD and fresh caches."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from windows_offline import EXTRAS

HERE = Path(__file__).resolve().parent


def prepare(root):
    source = root / 'source'
    subprocess.run(['git', 'archive', '--format=zip', '-o', root / 'source.zip', 'HEAD',
                    'apps/api', 'apps/web', 'README.md', 'LICENSE', 'docs/windows-install.md'],
                   cwd=HERE.parent, check=True)
    with zipfile.ZipFile(root / 'source.zip') as archive:
        archive.extractall(source)
    api, web = source / 'apps/api', source / 'apps/web'
    env = dict(os.environ, UV_CACHE_DIR=str(root / 'uv'), UV_PROJECT_ENVIRONMENT=str(root / 'warm'),
               UV_PYTHON_DOWNLOADS='never', UV_OFFLINE='0', npm_config_offline='false')
    subprocess.run(['uv', 'sync', '--frozen', '--python', sys.executable, *EXTRAS],
                   cwd=api, env=env, check=True)
    subprocess.run([shutil.which('npm'), 'ci', '--ignore-scripts', '--no-audit', '--no-fund',
                    '--cache', root / 'npm'], cwd=web, env=env, check=True)
    shutil.rmtree(web / 'node_modules')


def write_kit(destination, cache, model, redist):
    python = Path(sys.base_prefix)
    node = Path(shutil.which('node')).parent
    with zipfile.ZipFile(destination, 'x', zipfile.ZIP_DEFLATED, compresslevel=3) as kit:
        def tree(path, prefix, skip=()):
            for folder, dirs, files in os.walk(path):
                dirs[:] = [d for d in dirs if d not in skip and d != '__pycache__']
                for name in files:
                    item = Path(folder) / name
                    kit.write(item, Path(prefix) / item.relative_to(path))

        tree(cache / 'source', 'source')
        tree(cache / 'uv', 'uv', ('interpreter-v4', 'sdists-v10'))
        tree(cache / 'npm/_cacache', 'npm/_cacache')
        tree(python / 'Lib', 'python/Lib', ('site-packages',))
        tree(python / 'DLLs', 'python/DLLs')
        for name in ('python.exe', 'LICENSE.txt', 'python312.dll', 'python3.dll',
                     'vcruntime140.dll', 'vcruntime140_1.dll'):
            kit.write(python / name, 'python/' + name)
        tree(node / 'node_modules/npm', 'bin/node_modules/npm')
        for tool in ('node', 'uv', 'ffmpeg', 'ffprobe'):
            kit.write(shutil.which(tool), f'bin/{tool}.exe')
        kit.write(model, 'voice.onnx')
        kit.write(str(model) + '.json', 'voice.onnx.json')
        kit.write(redist, 'vc_redist.x64.exe')
        kit.write(HERE / 'windows_offline.py', 'windows_offline.py')
        for mode in ('install', 'start'):
            kit.writestr(mode + '.cmd', '@echo off\r\ncd /d "%~dp0" || exit /b 1\r\n'
                         f'python\\python.exe -I windows_offline.py {mode}\r\n'
                         'if errorlevel 1 (pause & exit /b 1)\r\npause\r\n')
    with destination.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    destination.with_suffix('.zip.sha256').write_text(f'{digest}  {destination.name}\n', 'ascii')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('destination', 'model', 'redist'):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    if sys.prefix != sys.base_prefix or sys.version_info[:2] != (3, 12) or sys.platform != 'win32':
        parser.error('Use a standard Windows installation of 64-bit Python 3.12.')
    if args.destination.exists():
        parser.error('Choose a new ZIP file.')
    with tempfile.TemporaryDirectory(dir=args.destination.resolve().parent) as tmp:
        prepare(Path(tmp))
        write_kit(args.destination, Path(tmp), args.model, args.redist)
