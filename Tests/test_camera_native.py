"""Compile and exercise both Unity camera layouts using synthetic frames."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CameraNativeTests(unittest.TestCase):
    def testCameraAdapterWithAndWithoutScanner(self):
        dotnet = Path(os.environ.get('AIRMAIDX_DOTNET', shutil.which('dotnet') or 'dotnet')).resolve()
        if not dotnet.is_file():
            self.skipTest('Development .NET SDK unavailable')
        sdks = subprocess.check_output([dotnet, '--list-sdks'], text=True).splitlines()
        if not sdks:
            self.skipTest('Development .NET SDK unavailable')
        version, folder = sdks[-1].split(' [', 1)
        compiler = Path(folder.rstrip(']')) / version / 'Roslyn/bincore/csc.dll'
        major = version.split('.')[0]
        refs = next((dotnet.parent / 'packs/Microsoft.NETCore.App.Ref').glob(f'{major}.*/ref/net*'))
        runtime = next((dotnet.parent / 'shared/Microsoft.NETCore.App').glob(f'{major}.*')).name
        for scanner in (False, True):
            with self.subTest(scanner=scanner), tempfile.TemporaryDirectory() as temp:
                work = Path(temp)
                output = work / 'CameraTests.dll'
                args = [dotnet, compiler, '/nologo', '/target:exe', '/nostdlib+', '/out:' + str(output)]
                if scanner:
                    args.append('/define:SCANNER')
                args.extend('/reference:' + str(p) for p in refs.glob('*.dll'))
                args.extend([ROOT / 'Native/AirmaiCameraBridge.cs', ROOT / 'Native/AirmaiCameraStream.cs',
                             ROOT / 'Tests/Native/CameraStubs.cs',
                             ROOT / 'Tests/Native/CameraTests.cs'])
                build = subprocess.run(args, cwd=work, capture_output=True, text=True, timeout=30)
                self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
                (work / 'CameraTests.runtimeconfig.json').write_text(json.dumps({
                    'runtimeOptions': {'framework': {'name': 'Microsoft.NETCore.App', 'version': runtime}}}))
                result = subprocess.run([dotnet, output], cwd=work, capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('Camera checks passed', result.stdout)
