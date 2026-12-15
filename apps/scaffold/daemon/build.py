"""Build the local learning consumer against the Chronos monorepo Go SDK.

Invoke with the owner-approved canonical Python. Build artifacts are written
strictly under <chronos_root>/.local/build/apps/scaffold-daemon.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
DEFAULT_CHRONOS_ROOT = ROOT.parents[2]


def run(args, **kw):
    return subprocess.run([str(a) for a in args], check=True, cwd=ROOT, **kw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chronos', '--ni2', dest='chronos', default=DEFAULT_CHRONOS_ROOT, type=Path)
    parser.add_argument('--strict-lock', action='store_true')
    parser.add_argument('--sanitize', action='store_true')
    parser.add_argument('--test', action='store_true')
    args = parser.parse_args()
    source = args.chronos.resolve()
    lock = json.loads((ROOT / 'sdk-source.json').read_text(encoding='utf-8'))
    if args.strict_lock:
        revision = run(['git', '-C', source, 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
        if revision != lock['revision']:
            raise SystemExit('Chronos source revision does not match sdk-source.json')
        if run(['git', '-C', source, 'status', '--porcelain'], capture_output=True, text=True).stdout:
            raise SystemExit('Chronos source checkout must be clean')
    contract = source / 'contracts' / 'version_contract.v1.json'
    if hashlib.sha256(contract.read_bytes()).hexdigest() != lock['contract_sha256']:
        raise SystemExit('scaffold/SDK version contract mismatch')
    build = source / '.local' / 'build' / 'apps' / 'scaffold-daemon' / ('sanitize' if args.sanitize else 'release')
    native = build / 'native'
    build.mkdir(parents=True, exist_ok=True)
    run(['cmake', '-S', source / 'core/native/runtime', '-B', native,
         '-DCMAKE_BUILD_TYPE=' + ('RelWithDebInfo' if args.sanitize else 'Release'),
         '-DV9_ENABLE_OPENVINO=OFF', '-DV9_SANITIZE=' + ('ASAN_UBSAN' if args.sanitize else 'OFF')])
    run(['cmake', '--build', native, '--parallel', '4'])
    modfile = build / 'consumer.mod'
    modfile.write_bytes((ROOT / 'go.mod').read_bytes())
    env = dict(os.environ, GOTOOLCHAIN='local', GOPROXY='off', GOSUMDB='off', GOWORK='off', CGO_ENABLED='1')
    env['CGO_CFLAGS'] = '-fsanitize=address,undefined -fno-omit-frame-pointer' if args.sanitize else ''
    env['CGO_LDFLAGS'] = '-L' + shlex.quote(str(native)) + (' -fsanitize=address,undefined' if args.sanitize else '')
    env['ASAN_OPTIONS'] = 'detect_leaks=0:halt_on_error=1'
    env['UBSAN_OPTIONS'] = 'halt_on_error=1'
    env['GOEXPERIMENT'] = 'cgocheck2'
    run(['go', 'mod', 'edit', '-modfile=' + str(modfile),
         '-replace=' + lock['module'] + '=' + str(source / 'core/sdks/go')], env=env)
    flags = ['-modfile=' + str(modfile), '-mod=readonly']
    binary = build / 'edge-node'
    run(['go', 'build', *flags, '-o', binary, './cmd/edge-node'], env=env)
    if args.test:
        run(['go', 'test', *flags, '-count=1', *([] if args.sanitize else ['-race']), './...'], env=env)
        run(['go', 'vet', *flags, './...'], env=env)
        run([sys.executable, ROOT / 'smoke.py', '--binary', binary,
             '--contract', contract, '--output', build / 'smoke.json'], env=env)
    print('Built local learning node; device deployment acceptance remains OPEN.')


if __name__ == '__main__':
    main()
