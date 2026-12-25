"""Opt in with AIRMAIDX_WINE_RUNTIME (assembled runtime) and AIRMAIDX_MINGW."""
from pathlib import Path
import os
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Service'))
from runtime import environment, stop_wine


class Recorder(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        line = self.rfile.readline()
        headers = {}
        while chunk := self.rfile.readline().strip():
            key, value = chunk.split(b':', 1)
            headers[key.lower()] = value.strip()
        self.server.requests.append((line, headers, self.rfile.read(int(headers.get(b'content-length', b'0')))))
        self.wfile.write(b'HTTP/1.1 204 No Content\r\nConnection: close\r\n\r\n')


class WinHttpTests(unittest.TestCase):
    def testOnlyBareVersionChanges(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / 'WinHttpArguments'
            subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', ROOT / 'Tests/Native/WinHttpArguments.c',
                            '-o', binary], check=True)
            subprocess.run([binary], check=True)

    @unittest.skipUnless(os.environ.get('AIRMAIDX_WINE_RUNTIME'), 'Requires a local Wine runtime')
    def testRequestVersions(self):
        runtime = Path(os.environ['AIRMAIDX_WINE_RUNTIME']).resolve()
        cc = os.environ.get('AIRMAIDX_MINGW', 'x86_64-w64-mingw32-gcc')
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder).resolve()
            prefix = work / 'Prefix'
            prefix.mkdir()
            env = environment(runtime, prefix)

            def run(*args, timeout=30):
                proc = subprocess.run([runtime / 'wine/bin/wine', *args], cwd=work, env=env,
                                      capture_output=True, timeout=timeout)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

            try:
                run('wineboot', '-u', timeout=180)
                drive = prefix / 'drive_c'
                plugin = drive / 'AirmaiDX/Package/Sinmai_Data/Plugins/chimelib_dll.dll'
                plugin.parent.mkdir(parents=True)
                bridge = drive / 'AirmaiWinHttp.dll'
                probe = drive / 'Probe.exe'
                common = [cc, '-O2', '-Wall', '-Wextra', '-Werror']
                fixture = ROOT / 'Tests/Native/WinHttpTests.c'
                subprocess.run([*common, '-shared', '-DFIXTURE', fixture, '-o', plugin, '-lwinhttp'], check=True)
                subprocess.run([*common, fixture, '-o', probe, '-lwinhttp'], check=True)
                subprocess.run([*common, '-ffreestanding', '-fno-builtin', '-nostdlib', '-shared',
                                ROOT / 'Native/WinHttpCompatibility.c', '-o', bridge, '-Wl,--entry,DllMain',
                                '-lkernel32', '-lwinhttp'], check=True)
                original = plugin.read_bytes()
                with socketserver.TCPServer(('127.0.0.1', 0), Recorder) as server:
                    server.requests = []
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        run(r'C:\Probe.exe', str(server.server_address[1]))
                    finally:
                        server.shutdown()
                        thread.join()
                self.assertEqual(original, plugin.read_bytes())
                versions = [b'1.1', b'HTTP/1.1', b'HTTP/1.1', b'HTTP/1.1', b'HTTP/1.0', b'1.10']
                self.assertEqual([line for line, _, _ in server.requests],
                                 [b'POST /qrcode/api/alive_check ' + version + b'\r\n' for version in versions])
                for _, headers, body in server.requests:
                    self.assertEqual(headers[b'accept'], b'application/json')
                    self.assertEqual(headers, server.requests[0][1])
                    self.assertEqual(body, b'{}')
            finally:
                stop_wine(runtime, prefix)
