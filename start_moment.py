"""Start Moment independently of a terminal session, or reuse the running app."""
import argparse
import local_config
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import urlopen
import webbrowser

ROOT = Path(__file__).resolve().parent
PORT = local_config.port()
URL = f'http://127.0.0.1:{PORT}'

def running():
    try:
        with urlopen(URL+'/api/health', timeout=2) as response:
            return json.load(response).get('service') == 'moment'
    except (OSError, ValueError):
        return False

def start():
    if running(): return
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1',PORT)) == 0:
            raise RuntimeError(f'Port {PORT} is in use by another server. Set MOMENT_PORT in .env to another local port.')
    python=ROOT/'.venv/bin/python'
    if not python.exists():
        raise RuntimeError('The Python environment is missing. Follow the setup steps in README.md.')
    frontend=ROOT/'frontend'
    build=frontend/'dist/index.html'
    sources=[*frontend.glob('src/**/*'),frontend/'package.json',frontend/'vite.config.ts']
    if not build.exists() or any(p.is_file() and p.stat().st_mtime>build.stat().st_mtime for p in sources):
        npm=shutil.which('npm')
        bundled=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin'
        if not npm and (bundled/'npm').exists():npm=str(bundled/'npm')
        if not npm:raise RuntimeError('Node.js is required to build Moment. Install it, then open Moment again.')
        env=dict(os.environ,PATH=str(Path(npm).parent)+os.pathsep+os.environ.get('PATH',''))
        subprocess.run([npm,'run','build'],cwd=frontend,env=env,check=True)
    logs=ROOT/'.data';logs.mkdir(exist_ok=True)
    log=logs/'server.log'
    with log.open('ab') as output:
        process=subprocess.Popen([str(python),'-u',str(ROOT/'server.py')],cwd=ROOT,
            stdin=subprocess.DEVNULL,stdout=output,stderr=output,start_new_session=True)
    for _ in range(120):
        if running():return
        if process.poll() is not None:break
        time.sleep(.5)
    raise RuntimeError(f'Moment could not start. Details are in {log}.')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--no-open',action='store_true')
    args=parser.parse_args()
    try:
        start()
        print('Moment is running at '+URL)
        if not args.no_open:webbrowser.open(URL)
    except (RuntimeError, subprocess.CalledProcessError) as error:
        print(str(error),file=sys.stderr)
        sys.exit(1)
