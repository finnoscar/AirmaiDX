from pathlib import Path
import copy,json,subprocess,sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'Service'))
from display_geometry import output_size,match_monitor,window_coordinates,validate_display_settings
from storage import Store

class DisplayGeometryTests(unittest.TestCase):
    def fixture(self,scale=2):
        screens=[dict(main=True,CG_frame=dict(x=0,y=0,width=1357,height=935)),
                 dict(main=False,CG_frame=dict(x=1357,y=-235,width=1080,height=1920),current_mode=dict(pixel_width=2160,pixel_height=3840))]
        monitors=[]
        for i,d in enumerate(screens):
            b=d['CG_frame'];monitors.append(dict(index=i,primary=d['main'],bounds=dict(left=b['x']*scale,top=b['y']*scale,right=(b['x']+b['width'])*scale,bottom=(b['y']+b['height'])*scale)))
        return screens,monitors
    def testRetinaPhysicalOutputAndIndependentLowerScene(self):
        displays,_=self.fixture()
        for scene in [(720,1280),(1080,1920),(2160,3840)]:
            self.assertEqual(output_size(displays[1],dict(fillDisplay=True,width=scene[0],height=scene[1])),(2160,3840))
    def testWindowedSizeFitsAndConvertsPointsToPixels(self):
        displays,_=self.fixture()
        width,height=output_size(displays[1],dict(fillDisplay=False,width=2160,height=3840))
        self.assertLess(width,2160);self.assertLess(height,3840);self.assertAlmostEqual(width/height,9/16,places=3)
    def testWindowScaleIsInPixelsNotPoints(self):
        for scale in (1,2):
            displays,monitors=self.fixture(scale)
            d=displays[1]
            for w,h,factor,expected in [(1200,800,1.25,(1500,1000)),(1001,777,.75,(751,583)),
                                        (1080,1920,.5,(540,960)),(901,901,.5,(450,450))]:
                pixels=output_size(d,dict(fillDisplay=False,width=w,height=h,windowScale=factor))
                self.assertEqual(pixels,expected)
                self.assertEqual(window_coordinates(d,monitors[1],pixels),tuple(round(v*scale/2) for v in expected))
    def testVisibleFrameLimitsBothAxesWithoutUpscaling(self):
        d=self.fixture()[0][1];d['visible_frame']=dict(width=1008,height=1532)
        for w,h,factor,expected in [(2400,800,1,(2000,667)),(800,2400,2,(1000,3000)),
                                    (900,900,1,(900,900)),(90,120,1e250,(2000,2667))]:
            self.assertEqual(output_size(d,dict(width=w,height=h,windowScale=factor,fillDisplay=False)),expected)
    def testRejectMalformedInputsAndExcessiveSceneAllocation(self):
        valid=dict(width=7680,height=4320,windowScale=1.25)
        validate_display_settings(valid)
        for key,value in [('width',True),('height',0),('height',4321),('width',7681),('width',1024.0),
                          ('windowScale',False),('windowScale',0),('windowScale',-1),('windowScale','2'),
                          ('windowScale',float('inf')),('windowScale',float('nan'))]:
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                validate_display_settings({**valid,key:value})
    def testWorkerMigratesOldLibraryAndRequiresExactSettingsKeys(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder)/'library');game_id='a'*32
            pkg=store.root/'Games'/game_id/'HDD/Package'
            store.update(dict(id=game_id,packagePath=str(pkg),settings=dict(fillDisplay=False,width=720,height=1280,hdxEnabled=False)))
            settings=store.get(game_id)['settings']
            self.assertEqual(settings['windowScale'],1)
            self.assertFalse(settings['hdxEnabled']);self.assertFalse(settings['fillDisplay'])
            def save(values):
                return subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/'Service/service.py'),
                                       'settings','--runtime',folder,'--root',str(store.root)],
                                      input=json.dumps(dict(id=game_id,settings=values)),text=True,capture_output=True,timeout=10)
            settings.update(width=1080,height=1080,windowScale=.625)
            result=save(settings)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual(store.get(game_id)['settings'],settings)
            for malformed in [dict(settings,unknown=True),dict(settings,windowScale=True),
                              {k:v for k,v in settings.items() if k!='windowScale'}]:
                self.assertNotEqual(save(malformed).returncode,0)
                self.assertEqual(store.get(game_id)['settings'],settings)
    def testGeometryUsesBothOneAndTwoTimesWineCoordinates(self):
        for scale in (1,2):
            displays,monitors=self.fixture(scale)
            self.assertEqual(match_monitor(displays,displays[1],list(reversed(monitors)))['index'],1)
    def testNegativeOriginsAndMixedBackingScales(self):
        displays,monitors=self.fixture()
        displays[1]['CG_frame']['x']=-1080
        monitors[1]['bounds'].update(left=-2160,right=0)
        displays[0]['current_mode']=dict(pixel_width=1357,pixel_height=935)
        self.assertEqual(match_monitor(displays,displays[1],monitors)['index'],1)
        self.assertEqual(output_size(displays[0],dict(fillDisplay=True)),(1357,935))
    def testUnknownAndMirroredAmbiguousGeometryDoesNotPickWrongMonitor(self):
        displays,monitors=self.fixture()
        self.assertIsNone(match_monitor(displays,displays[1],monitors[:1]))
        self.assertIsNone(match_monitor(displays,displays[1],monitors+[copy.deepcopy(monitors[1])]))
    def testLegacyInventoryFallsBackToItsUnscaledBounds(self):
        self.assertEqual(output_size(dict(CG_frame=dict(width=1920,height=1080)),dict(fillDisplay=True)),(1920,1080))
if __name__=='__main__':unittest.main()
