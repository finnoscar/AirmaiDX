"""Exercise the installed Wine certificate policy using only loopback TLS."""
from pathlib import Path
import argparse
import http.server
import json
import ssl
import struct
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Service'))
from runtime import environment, stop_wine, validate_runtime
from runtime_download import CRYPT32, LOCK
from storage import digest


def identity(module):
    # A pre-existing Prefix can retain a placeholder with the old file hash.
    # Compare the mapped PE header with the module from the verified archive.
    pe = module.read_bytes()
    nt = struct.unpack_from('<I', pe, 60)[0]
    stamp = struct.unpack_from('<I', pe, nt + 8)[0]
    size = struct.unpack_from('<I', pe, nt + 80)[0]
    return f'crypt32_stamp={stamp:08x} size={size:08x}'


def run(runtime, prefix, work, args):
    env = environment(runtime, prefix)
    env['WINEDEBUG'] = '-all,+winhttp' if args[0] != 'wineboot' else '-all'
    try:
        return subprocess.run([runtime / 'wine/bin/wine', *args], env=env, cwd=work,
                              timeout=180, capture_output=True, text=True, errors='replace')
    finally:
        stop_wine(runtime, prefix)


def verify(runtime, prefix, work, port, previous=False):
    result = run(runtime, prefix, work, [work / 'policy.exe', str(port)])
    print(result.stdout, end='', flush=True)
    if identity(runtime / 'wine' / CRYPT32) not in result.stdout:
        raise RuntimeError('Wine did not load the expected certificate module.')
    if 'cert verify failed: 12045' not in result.stderr:
        raise RuntimeError('The self-signed HTTPS server did not trigger INVALID_CA.')
    if previous:
        if result.returncode != 1 or 'errors=01000000 flags=00000f00 policy=800b010e' not in result.stdout:
            raise RuntimeError('The previous runtime did not reproduce the revocation error.')
    else:
        result.check_returncode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--previous-runtime', type=Path)
    parser.add_argument('--mingw', default='x86_64-w64-mingw32-gcc')
    args = parser.parse_args()
    runtime = args.runtime.resolve()
    validate_runtime(runtime)
    lock = json.loads((ROOT / 'Resources/Runtime' / LOCK).read_text())
    if digest(runtime / 'wine' / CRYPT32) != lock['archives']['certificate-policy.tar.xz']['crypt32_sha256']:
        raise RuntimeError('Unexpected certificate module checksum.')
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory).resolve()
        subprocess.run([args.mingw, ROOT / 'Tests/Native/CertificatePolicyTests.c',
                        '-lcrypt32', '-lwinhttp', '-o', work / 'policy.exe'], check=True)
        key, cert = work / 'key.pem', work / 'cert.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-subj', '/CN=localhost', '-keyout', key, '-out', cert], check=True,
                       stderr=subprocess.PIPE)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        with http.server.HTTPServer(('127.0.0.1', 0), http.server.BaseHTTPRequestHandler) as server:
            server.socket = context.wrap_socket(server.socket, server_side=True)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                clean = work / 'clean'
                run(runtime, clean, work, ['wineboot', '-u']).check_returncode()
                verify(runtime, clean, work, server.server_port)
                if args.previous_runtime:
                    previous = args.previous_runtime.resolve()
                    validate_runtime(previous)
                    upgrade = work / 'upgrade'
                    run(previous, upgrade, work, ['wineboot', '-u']).check_returncode()
                    verify(previous, upgrade, work, server.server_port, previous=True)
                    verify(runtime, upgrade, work, server.server_port)
            finally:
                server.shutdown()


if __name__ == '__main__':
    main()
