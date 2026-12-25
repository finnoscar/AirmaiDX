"""Run the macOS loopback host and the Unity transport against synthetic frames."""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == 'darwin' and all(shutil.which(name) for name in ('mcs', 'mono', 'swiftc')),
                     'Requires macOS, Swift and Mono')
class CameraStreamTests(unittest.TestCase):
    def testFrameOrientationHandshakeAndFreshness(self):
        with tempfile.TemporaryDirectory() as directory:
            host = Path(directory)/'CameraHost'
            client = Path(directory)/'CameraStreamTests.exe'
            subprocess.run(['swiftc', '-o', host, ROOT/'Sources/AirmaiDX/CameraFeed.swift',
                            ROOT/'Tests/Native/CameraHost.swift'], check=True, timeout=90)
            subprocess.run(['mcs', '-out:'+str(client), ROOT/'Native/AirmaiCameraStream.cs',
                            ROOT/'Tests/Native/CameraStreamTests.cs'], check=True, timeout=30)
            for args in ([host], [host, '--dual']):
                with self.subTest(dual=len(args)>1), subprocess.Popen(args, stdout=subprocess.PIPE, text=True) as process:
                    try:
                        session = process.stdout.readline().strip()
                        port = int(session.split(':')[0])
                        with socket.create_connection(('127.0.0.1',port), timeout=5) as wrong:
                            wrong.sendall(b'AC01'+b'?'*32)
                            self.assertFalse(wrong.recv(1))
                        result = subprocess.run(['mono', client],timeout=15,
                                                env=dict(os.environ, AIRMAIDX_CAMERA_SESSION=session))
                        self.assertEqual(result.returncode,0)
                        self.assertEqual(process.wait(timeout=5),0)
                    finally:
                        if process.poll() is None:process.kill()
