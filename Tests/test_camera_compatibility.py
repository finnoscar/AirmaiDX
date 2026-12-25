from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import json
import sys
import tempfile
import tomllib
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'Service'))
import camera_compatibility as camera
import game_identity
from storage import Store


class CameraCompatibilityTests(unittest.TestCase):
    def testOnlyLocalSingleSessionCredentialsAreAccepted(self):
        session='49152:'+'af'*16
        self.assertEqual(camera.checked_session(session),session)
        self.assertIsNone(camera.checked_session(None))
        for value in ('','127.0.0.1:'+session,'65536:'+32*'0','0000:'+32*'0',
                      session[:-1],session+'\n',session.upper(),True,{}):
            with self.assertRaises(ValueError):camera.checked_session(value)

    def testPhotoAndScannerRequireTwoDifferentLocalPorts(self):
        a='65535:'+'ab'*16
        b='49153:'+'cd'*16
        self.assertEqual(camera.checked_session(a+','+b),a+','+b)
        for invalid in (a+','+a,a+','+b.replace('49153','65535'),a+',',','+b,
                        a+','+b+','+a,a+',127.0.0.1:'+b,a+','+b[:-1],a+',1023:'+'ab'*16):
            with self.assertRaises(ValueError):camera.checked_session(invalid)

    def testNativeSourceRestoresChecksAndKeepsOtherMappings(self):
        text=('[GameSystem.CustomCameraId]\r\nPhotoCamera = 2\r\n'
              '[Tweaks.TimeSaving.CheckSkip]\r\nSkipStartupCameraCheck = true\r\n'
              'SkipPowerOnNetworkCheck = true\r\n')
        result=camera.native_camera_config(text)
        expected=tomllib.loads(text)
        expected['GameSystem']['CustomCameraId']['Disabled']=True
        expected['Tweaks']['TimeSaving']['CheckSkip']['SkipStartupCameraCheck']=False
        self.assertEqual(tomllib.loads(result),expected)
        self.assertEqual(camera.native_camera_config(result),result)
        other='#[GameSystem.CustomCameraId]\n#Disabled = false\n'
        self.assertEqual(camera.native_camera_config(other),other)

    def testReformattedSettingsRestoreOnlyTemporaryCameraFieldsAfterRestart(self):
        before=('[GameSystem.CustomCameraId]\r\nPhotoCamera = 2\r\n'
                '[Tweaks.TimeSaving.CheckSkip]\r\nSkipStartupCameraCheck = true\r\n')
        live=('[GameSystem.CustomCameraId]\r\nDisabled = true\r\nPhotoCamera = 4\r\n'
              '[Tweaks.TimeSaving.CheckSkip]\r\nSkipStartupCameraCheck = false # mod\r\n'
              '[GameSystem.ScreenPositionAdjust]\r\nOffset = 12\r\n')
        expected=live.replace('Disabled = true\r\n','').replace('false # mod','true # mod')
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            store=Store(base/'store')
            game=dict(id='a'*32,packagePath=str(base))
            session=store.game_root(game)/'Sessions/test'
            session.mkdir(parents=True)
            config=base/'AquaMai.toml'
            config.write_bytes(before.encode('utf-8-sig'))
            store.apply_launch_configs(game,session,[(config.name,camera.native_camera_config(before).encode('utf-8-sig'))],
                                       camera_enabled=True)
            config.write_bytes(live.encode('utf-8-sig'))
            Store(store.root).restore_launch_configs(game)
            self.assertEqual(config.read_bytes(),expected.encode('utf-8-sig'))
            self.assertFalse((store.game_root(game)/'launch-configs.json').exists())

    def testRecoveryHonorsEditsAndMalformedOrAmbiguousCameraSettings(self):
        before=b'[GameSystem.CustomCameraId]\nDisabled=false\n'
        for live in (b'broken',b'# user removed camera settings\n',before+b'Disabled=true\n',
                     b'[GameSystem.CustomCameraId]\nDisabled = false # user\n',
                     b'[GameSystem.CustomCameraId]\nDisabled = 1\n'):
            self.assertEqual(camera.restore_camera_fields(before,live),live)
        text=b'[GameSystem.CustomCameraId]\nDisabled = true # comment\n'
        self.assertEqual(camera.restore_camera_fields(before,text),text.replace(b'true',b'false'))
        self.assertEqual(camera.restore_camera_fields(text,text),text)

    def testOnlyTheCameraToggleIsChangedAndExactOriginalIsRestored(self):
        text=('# camera settings\r\ncommon:\r\n  dummyLogin:\r\n    enable: false # normal login\r\n'
              '  customCameraId:\r\n    enable: true # physical mapping\r\n    chimeCameraId: 0\r\n'
              'fix:\r\n  enabled: true\r\n')
        raw=text.encode('utf-8-sig')
        expected=text.replace('true # physical mapping','false # physical mapping').encode('utf-8-sig')
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder); package=base/'HDD'; config=package/camera.CONFIG; config.parent.mkdir(parents=True)
            (package/'Mods').mkdir();(package/'Mods/Sinmai-Assist.dll').touch();config.write_bytes(raw)
            store=Store(base/'AirmaiDX');game=dict(id='a'*32,packagePath=str(package))
            root=store.game_root(game);session=root/'Sessions/20261120-220800-000000';session.mkdir(parents=True)
            with patch('camera_compatibility.affected_mod',return_value=True):
                result=camera.launch_override(package)
            self.assertEqual(result,expected)
            with self.assertRaises(ValueError):store.checked_file(game,camera.CONFIG)
            store.apply_launch_configs(game,session,[(camera.CONFIG,result)])
            self.assertEqual(config.read_bytes(),expected)
            store.restore_launch_configs(game)
            self.assertEqual(config.read_bytes(),raw)
            self.assertIn(camera.CONFIG,json.loads((session/'configuration-restored.json').read_text())['restored'])

    def testUnknownModAndLinkedConfigAreNotModified(self):
        with tempfile.TemporaryDirectory() as folder:
            package=Path(folder)/'HDD';config=package/camera.CONFIG;config.parent.mkdir(parents=True)
            (package/'Mods').mkdir();(package/'Mods/Sinmai-Assist.dll').write_bytes(b'not the recognized assembly')
            text='common:\n  customCameraId:\n    enable: true\n'
            config.write_text(text)
            self.assertIsNone(camera.launch_override(package))
            outside=Path(folder)/'outside';outside.write_text(text)
            config.unlink();config.symlink_to(outside)
            self.assertIsNone(camera.launch_override(package))
            store=Store(Path(folder)/'AirmaiDX');game=dict(id='a'*32,packagePath=str(package))
            with self.assertRaises(ValueError):store.checked_file(game,camera.CONFIG,launch=True)

    def testAmbiguousYamlIsNotRewritten(self):
        data=b'common:\n  customCameraId:\n    enable: true\n    enable: false\n'
        self.assertIsNone(camera.disable_camera_override(data))


class GameIdentityTests(unittest.TestCase):
    def testReadsOnlyLiteralRuntimeIdentityFieldsWithoutRunningTheAssembly(self):
        def field(name):return SimpleNamespace(Name=name,Flags=SimpleNamespace(fdLiteral=True))
        def constant(row,kind,data):
            return SimpleNamespace(Parent=SimpleNamespace(row=row),Type=kind,Value=SimpleNamespace(value=data))
        gid=field('GameIDStr');version=field('NowGameVersion')
        owner=SimpleNamespace(TypeName='ConstParameter',TypeNamespace='MAI2System',
                              FieldList=[SimpleNamespace(row=x) for x in [gid,version]])
        constants=[constant(gid,14,'SDGB'.encode('utf-16-le')),constant(version,9,(25500).to_bytes(4,'little'))]
        image=SimpleNamespace(net=SimpleNamespace(mdtables=SimpleNamespace(TypeDef=[owner],Constant=SimpleNamespace(rows=constants))))
        with tempfile.TemporaryDirectory() as folder,patch('game_identity.dnfile.dnPE') as pe:
            pkg=Path(folder);assembly=pkg/'Sinmai_Data/Managed/Assembly-CSharp.dll';assembly.parent.mkdir(parents=True);assembly.write_bytes(b'data')
            pe.return_value.__enter__.return_value=image
            self.assertEqual(game_identity.identity(pkg),('SDGB','2.55.00'))
