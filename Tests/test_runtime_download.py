"""Offline tests for separately installed, checksum-pinned Wine and DXMT."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Service'))
import runtime_download as rd
from storage import digest


class RuntimeDownloadTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = SimpleNamespace(root=self.root)
        self.bundle = self.root / 'bundle'
        (self.bundle / 'Licenses').mkdir(parents=True)
        shutil.copyfile(ROOT / 'Resources/Runtime' / rd.LOCK, self.bundle / rd.LOCK)
        (self.bundle / 'manifest.json').write_text('{"critical_sha256":{}}')
        self.downloads = []
        self.module = b'Wine 11 PE fixture'
        lock = json.loads((self.bundle / rd.LOCK).read_text())
        certificate = lock['archives']['certificate-policy.tar.xz']
        self.assertRegex(certificate['crypt32_sha256'], r'^[a-f0-9]{64}$')
        certificate['crypt32_sha256'] = hashlib.sha256(self.module).hexdigest()
        (self.bundle / rd.LOCK).write_text(json.dumps(lock))

    def fetch(self, receipt, target):
        self.assertRegex(receipt['sha256'], r'^[a-f0-9]{64}$')
        self.assertGreater(receipt['bytes'], 0)
        self.downloads.append(target.name)
        if target.name == 'certificate-policy.tar.xz':
            with tarfile.open(target, 'w:xz') as archive:
                for name in (rd.CRYPT32, 'bin/wine', 'lib/wine/x86_64-unix/crypt32.so'):
                    member = tarfile.TarInfo('wswine.bundle/' + name)
                    member.size = len(self.module)
                    archive.addfile(member, io.BytesIO(self.module))
        else:
            target.write_text(receipt['url'])

    def extract(self, archive, target):
        def write(name):
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)

        if target.name == 'engine':
            for name in ('bin/wine', 'bin/wineserver', 'lib/wine/x86_64-unix/ntdll.so', 'lib/wine/x86_64-unix/crypt32.so',
                         'lib/wine/x86_64-windows/crypt32.dll', 'lib/wine/x86_64-windows/winhttp.dll'):
                write('wswine.bundle/' + name)
        else:
            app = Path(archive.read_text()).name.removesuffix('.tar.xz') + '.app/Contents/'
            for name in ('GStreamer.framework/GStreamer', 'SikarugirSdk.framework/SikarugirSdk', 'libsample.dylib'):
                write(app + 'Frameworks/' + name)
            for name in ('LICENSE', 'wine/x86_64-unix/winemetal.so',
                         *('wine/x86_64-windows/' + n + '.dll' for n in ('dxgi','d3d10core','d3d11','winemetal'))):
                write(app + 'SharedSupport/renderer/dxmt/' + name)
            write(app + 'SharedSupport/renderer/other/unused.dll')

    def testDownloadNoticeMatchesManifestInEachLanguage(self):
        archives = json.loads((self.bundle / rd.LOCK).read_text())['archives']
        size = round(sum(item['bytes'] for item in archives.values()) / 1_000_000)
        for language in ('en', 'ja', 'zh-Hans'):
            table = ROOT / f'Sources/AirmaiCore/Resources/{language}.lproj/Localizable.strings'
            key = json.dumps(rd.MISSING, ensure_ascii=False) + ' = '
            notice = next(line[len(key):] for line in table.read_text().splitlines() if line.startswith(key))
            for detail in (f'{size} MB', 'GitHub', 'Microsoft'):
                self.assertIn(detail, notice, language)

    def testSingleTemplateIsUsedAndInstallIsIdempotent(self):
        with patch.object(rd, '_extract', self.extract):
            for _ in range(2):
                rd.install(self.bundle, self.store, lambda *args: None, self.fetch)
        self.assertEqual(self.downloads, ['engine.tar.xz', 'certificate-policy.tar.xz',
                                          'template.tar.xz', 'vcredist2012_x64.exe'])
        result = rd.resolve(self.bundle, self.root)
        self.assertNotEqual(result, self.bundle)
        self.assertTrue((result / 'Licenses/DXMT-LICENSE.txt').is_file())
        self.assertFalse(list(result.rglob('unused.dll')))
        self.assertEqual((result / 'wine' / rd.CRYPT32).read_bytes(), self.module)
        for name in ('bin/wine', 'lib/wine/x86_64-unix/crypt32.so'):
            self.assertEqual((result / 'wine' / name).read_text(), 'wswine.bundle/' + name)
        self.assertTrue((result / 'dependencies/libsample.dylib').is_file())
        hashes = json.loads((result / 'manifest.json').read_text())['critical_sha256']
        for name in ('wine/lib/wine/x86_64-windows/crypt32.dll', 'graphics/d3d11.dll'):
            self.assertEqual(hashes[name], digest(result / name))

    def testPolicyUpdateKeepsPreviousRuntimeAndRejectsWrongDLL(self):
        with patch.object(rd, '_extract', self.extract):
            rd.install(self.bundle, self.store, lambda *args: None, self.fetch)
            previous = rd.resolve(self.bundle, self.root)
            old_manifest = (previous / 'manifest.json').read_bytes()
            lock = json.loads((self.bundle / rd.LOCK).read_text())
            new_module = b'next version'
            lock['archives']['certificate-policy.tar.xz']['crypt32_sha256'] = hashlib.sha256(new_module).hexdigest()
            (self.bundle / rd.LOCK).write_text(json.dumps(lock))
            self.assertEqual(rd.resolve(self.bundle, self.root), self.bundle)
            with self.assertRaisesRegex(ValueError, 'Wine 证书模块校验失败'):
                rd.install(self.bundle, self.store, lambda *args: None, self.fetch)
            self.assertEqual(list(previous.parent.iterdir()), [previous])
            self.module = new_module
            rd.install(self.bundle, self.store, lambda *args: None, self.fetch)
            updated = rd.resolve(self.bundle, self.root)
        self.assertNotEqual(previous, updated)
        self.assertEqual((previous / 'manifest.json').read_bytes(), old_manifest)
        self.assertNotEqual((updated / 'manifest.json').read_bytes(), old_manifest)
        self.assertEqual((updated / 'wine' / rd.CRYPT32).read_bytes(), new_module)

    def testIncompleteTemplatePreservesPreviousInstallation(self):
        previous = self.root / 'Runtime/previous'
        previous.mkdir(parents=True)
        marker = previous / 'manifest.json'
        marker.write_text('original')

        def missing_template(archive, target):
            if target.name == 'engine':
                self.extract(archive, target)
            else:
                target.mkdir()

        with patch.object(rd, '_extract', missing_template):
            with self.assertRaises(OSError):
                rd.install(self.bundle, self.store, lambda *args: None, self.fetch)
        self.assertEqual(rd.resolve(self.bundle, self.root), self.bundle)
        self.assertEqual(marker.read_text(), 'original')
        self.assertEqual(list(previous.parent.iterdir()), [previous])
