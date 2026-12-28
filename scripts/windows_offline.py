"""Install or start a fresh Windows offline kit in place."""

import os
import subprocess
import sys
import time
from pathlib import Path

EXTRAS = ['--extra', 'tts-kokoro', '--extra', 'tts-piper', '--extra', 'mcp']
ROOT = Path(__file__).resolve().parent
API = ROOT / 'source/apps/api'
WEB = ROOT / 'source/apps/web'
BIN = ROOT / 'bin'
DATA = ROOT / 'local'
PIPER = API / '.venv/Scripts/piper.exe'


def environment():
    DATA.mkdir(exist_ok=True)
    (DATA / 'empty.env').touch(exist_ok=True)
    system = Path(os.environ['SystemRoot'])
    env = {k: os.environ[k] for k in ('SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT',
           'PROCESSOR_ARCHITECTURE', 'NUMBER_OF_PROCESSORS') if k in os.environ}
    env.update(PATH=os.pathsep.join(map(str, [BIN, ROOT / 'python', system / 'System32', system])),
               USERPROFILE=str(DATA), APPDATA=str(DATA), LOCALAPPDATA=str(DATA), TEMP=str(DATA), TMP=str(DATA),
               UV_CACHE_DIR=str(ROOT / 'uv'), UV_OFFLINE='1', UV_PYTHON_DOWNLOADS='never', UV_LINK_MODE='copy',
               npm_config_cache=str(ROOT / 'npm'), npm_config_offline='true', npm_config_audit='false',
               npm_config_fund='false', PYTHONUTF8='1', PYTHONNOUSERSITE='1', GOMAXPROCS='2', RAYON_NUM_THREADS='2',
               HTTP_PROXY='http://127.0.0.1:1', HTTPS_PROXY='http://127.0.0.1:1', NO_PROXY='127.0.0.1,localhost')
    settings = {
        'ENV_FILE': DATA / 'empty.env', 'DB': DATA / 'jobs.db', 'ROOT': DATA / 'root', 'MEDIA': DATA / 'media',
        'CONTENT_INPUT': DATA / 'input', 'CONTENT_OUTPUT': DATA / 'runs', 'CONTENT_TTS_ENGINE': 'piper',
        'CONTENT_TTS_STATE': 'local', 'CONTENT_LANGUAGE': 'fa', 'CONTENT_AUDIO_FORMAT': 'wav',
        'CONTENT_DRY_RUN_VOICE': 'false', 'CONTENT_PIPER_MODEL': ROOT / 'voice.onnx', 'CONTENT_PIPER_BINARY': PIPER,
    }
    env.update({'VOZONDA_' + k: str(v) for k, v in settings.items()})
    return env


def install(env):
    if any(p.exists() for p in (API / '.venv', WEB / 'node_modules', DATA / 'jobs.db')):
        raise SystemExit('Use a new empty folder or start.cmd for an existing install.')
    npm = [BIN / 'node.exe', BIN / 'node_modules/npm/bin/npm-cli.js', '--offline']
    subprocess.run([BIN / 'uv.exe', 'sync', '--frozen', '--offline', '--python', sys.executable, *EXTRAS],
                   cwd=API, env=env, check=True)
    subprocess.run([*npm, 'ci'], cwd=WEB, env=env, check=True)
    subprocess.run([*npm, 'run', 'build'], cwd=WEB, env=env, check=True)
    sample = DATA / 'sample-fa.wav'
    subprocess.run([PIPER, '-m', ROOT / 'voice.onnx', '-f', sample],
                   input='سلام، این یک آزمایش صدای فارسی برای پادکست سازیتو است.'.encode(),
                   cwd=API, env=env, check=True, timeout=180)
    subprocess.run([BIN / 'ffmpeg.exe', '-v', 'error', '-xerror', '-i', sample, '-f', 'null', '-'],
                   env=env, check=True, timeout=30)
    print('Installed. Play local/sample-fa.wav and run start.cmd.')


def start(env):
    children = []
    try:
        for folder, cmd, port in [(API, [API / '.venv/Scripts/python.exe', '-c',
                                        'from vozonda_api.main import serve; serve()'], 8787),
                                  (WEB, [BIN / 'node.exe', 'node_modules/vite/bin/vite.js',
                                         'preview', '--strictPort'], 4173)]:
            children.append(subprocess.Popen([*cmd, '--host', '127.0.0.1', '--port', str(port)],
                                             cwd=folder, env=env))
        print('Open http://127.0.0.1:4173/ when ready. Press Ctrl+C to stop.', flush=True)
        while all(proc.poll() is None for proc in children):
            time.sleep(1)
        raise SystemExit('A service stopped. Check ports 8787 and 4173.')
    except KeyboardInterrupt:
        pass
    finally:
        for proc in reversed(children):
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)


if __name__ == '__main__':
    if (ROOT / 'python/python.exe').resolve() != Path(sys.executable).resolve():
        raise SystemExit('Use install.cmd or start.cmd from the extracted kit.')
    action = {'install': install, 'start': start}[sys.argv[1]]
    action(environment())
