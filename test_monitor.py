import json, unittest
from pathlib import Path
import numpy as np
from effects import Show,NAMES,LINE_ADDR
from audio import Spectrum
from server import Engine,EQ_NAMES,eq_color
from camera_config import camera_url
from beat_ai import BeatTracker, AI_NAMES, beat_color, recent_peaks, auto_mode, stable_period, render_timing, auto_lead_ms, phase_correct, scheduled_timing, hybrid_brightness
from ytmusic import validate_request, allowed_page, CHARTS, normalize_rows, cover_url, music_link, clean_state, YouTubeMusic
class Test(unittest.TestCase):
    def setUp(self):
        self.cfg=json.loads(Path('config.example.json').read_text()); self.cfg['dmx_enabled']=False; self.a=Spectrum(); self.e=Engine(self.cfg,self.a)
    def tearDown(self): self.e.close()
    def test_youtube_music_requests(self):
        self.assertEqual(validate_request({'chart':'charts','action':'shuffle'}),('charts','shuffle'))
        self.assertEqual(validate_request({'chart':'charts','action':'current'}),('charts','current'))
        self.assertTrue(all(allowed_page(url) for _,url in CHARTS.values()))
        self.assertFalse(allowed_page('https://music.youtube.com.example.org/'))
        self.assertEqual(music_link('https://music.youtube.com/playlist?list=PLexample&si=abc'),'https://music.youtube.com/playlist?list=PLexample')
        self.assertEqual(music_link('/watch?v=abcdefghijk'),'https://music.youtube.com/watch?v=abcdefghijk')
        self.assertEqual(music_link('https://example.com/watch?v=abcdefghijk'),'')
        self.assertEqual(music_link('https://music.youtube.com/watch?v=bad'),'')
        for data in ({'chart':'other','action':'open'},{'chart':'charts','action':'playlist','url':'https://example.com'},{'chart':'charts','action':'track','song_id':'bad','catalog':'a'*32},{'chart':'charts','action':'search','query':' '}):
            with self.assertRaises(ValueError): validate_request(data)
    def test_music_bridge(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            bridge=YouTubeMusic(root)
            self.assertFalse(bridge.state()['bridge_connected'])
            self.assertEqual(bridge.poll({'state':{'title':'곡','state':'PLAYING','position':2}}),{'command':None})
            self.assertTrue(bridge.state()['bridge_connected'])
            self.assertEqual(bridge.state()['title'],'곡')
            self.assertTrue(bridge.state()['tab_ready'])
            bridge.poll({'state':{'error':'탭 없음','tab_ready':False}})
            self.assertTrue(bridge.state()['bridge_connected'])
            self.assertFalse(bridge.state()['tab_ready'])
            self.assertEqual(bridge.complete({'id':'unknown','result':{}}),{'accepted':False})
            self.assertEqual(YouTubeMusic(root).token,bridge.token)
            bridge.close()
        self.assertEqual(clean_state({'position':float('nan')})['position'],0)
        s=clean_state({'shuffle':True,'repeat':'one','capabilities':{'shuffle_toggle':True,'repeat_one':True}})
        self.assertIs(s['shuffle'],True); self.assertEqual(s['repeat'],'one')
        self.assertTrue(s['capabilities']['shuffle_toggle']); self.assertTrue(s['capabilities']['repeat_one'])
        self.assertIsNone(clean_state({'shuffle':'true','repeat':'unknown'})['shuffle'])
        self.assertIsNone(clean_state({'repeat':'unknown'})['repeat'])
    def test_bridge_command_delivery(self):
        import tempfile, threading, time
        with tempfile.TemporaryDirectory() as root:
            bridge=YouTubeMusic(root)
            bridge.poll({'state':{'tab_ready':True}})
            results=[]
            th=threading.Thread(target=lambda:results.append(bridge.submit({'chart':'charts','action':'current'})))
            th.start()
            for _ in range(100):
                if bridge.state()['request']['stage']=='queued': break
                time.sleep(.01)
            self.assertEqual(bridge.state()['request']['stage'],'queued')
            cmd=bridge.poll({'state':{'tab_ready':True,'extension_version':'1.2.2'}})['command']
            self.assertEqual(cmd['action'],'current')
            self.assertEqual(bridge.state()['request']['stage'],'executing')
            self.assertIsNone(bridge.poll({'state':{'tab_ready':True}})['command'])
            self.assertTrue(bridge.complete({'id':cmd['id'],'result':{'ok':True,'message':'연결'}})['accepted'])
            th.join(2)
            self.assertFalse(th.is_alive())
            self.assertEqual(results[0]['status'],'connected')
            self.assertEqual(bridge.state()['request']['stage'],'idle')
            bridge.close()
    def test_catalog(self):
        rows=[{'href':'/watch?v=abcdefghijk','title':'곡','cover':'https://i.ytimg.com/a.jpg'},{'href':'/watch?v=abcdefghijk','title':'중복'},{'href':'/playlist?list=PLtest','title':'목록'},{'href':'https://example.com','title':'잘못된 주소'}]
        songs=normalize_rows(rows)
        self.assertEqual(len(songs),2)
        self.assertEqual([s['kind'] for s in songs],['track','playlist'])
        self.assertEqual(validate_request({'chart':'charts','action':'track','song_id':songs[0]['song_id'],'catalog':'a'*32}),('charts','track'))
        self.assertEqual(cover_url('https://i.ytimg.com.example.org/a.jpg'),'')
    def test_ai_modes(self):
        from beat_ai import BLACK
        for m in AI_NAMES:
            self.assertEqual(self.e.frame(m,0,.35,'RGBW',[False]*10),bytes(512))
            self.assertEqual(beat_color(m,0,0,{'fresh':False},[1]*10),BLACK)
        s={'fresh':True,'count':1,'bars':1,'age_ms':0,'downbeat':True}
        self.assertNotEqual(beat_color(201,0,0,s,[1]*10),BLACK)
        self.assertEqual(beat_color(201,9,0,s,[1]*10),BLACK)
        s['age_ms']=221
        self.assertEqual(beat_color(201,0,0,s,[1]*10),BLACK)
        self.assertEqual(auto_mode({'bars':9,'count':33}),202)
    def test_predictive_timing(self):
        self.assertIsNone(stable_period([.5,.5]))
        self.assertIsNone(stable_period([.5,.8,.5,.5]))
        self.assertEqual(stable_period([.5,.5,.5]),.5)
        self.assertEqual(render_timing(4,10.,10.1,.5,10.45,40),(4,350.,False))
        self.assertEqual(render_timing(4,10.,10.1,.5,10.46,40),(5,0.,True))
        self.assertEqual(render_timing(4,10.,10.1,.5,11.5,40)[0],5)
        self.assertEqual(render_timing(4,10.,10.1,None,10.5,40)[0],4)
        self.assertEqual(render_timing(4,10.,10.1,.5,10.55,-100)[0],4)
        self.assertEqual(render_timing(4,10.,10.1,.5,10.61,-100)[0],5)
        tracker=BeatTracker()
        tracker.timing_settings(80,False)
        self.assertEqual(tracker.get()['lead_ms'],80)
        self.assertFalse(tracker.get()['predict_enabled'])
        self.assertFalse(tracker.get()['fresh'])
    def test_auto_timing_and_new_modes(self):
        self.assertEqual(auto_lead_ms(40,10,20),50)
        self.assertEqual(auto_lead_ms(40,100,20),80)
        phase,ok=phase_correct(10.52,10.5,.5)
        self.assertTrue(ok); self.assertAlmostEqual(phase,10.513)
        self.assertEqual(phase_correct(10.8,10.5,.5),(10.8,False))
        self.assertEqual(scheduled_timing(4,10.,10.45,10.45),(5,0.,True))
        self.assertEqual(scheduled_timing(4,10.,10.45,11.5)[0],5)
        tracker=BeatTracker()
        tracker.report_capture(.01); tracker.timing_settings(80,True,False)
        self.assertEqual(tracker.get()['effective_lead_ms'],80)
        tracker.timing_settings(auto=True)
        self.assertEqual(tracker.get()['effective_lead_ms'],47)
        s={'fresh':True,'count':1,'bars':1,'age_ms':0}
        for x in range(10):
            for y in range(5):
                self.assertEqual(beat_color(208,x,y,s,[1]*10),(0.,0.,0.,1.))
        s['age_ms']=221
        self.assertEqual(beat_color(208,0,0,s,[1]*10),(0.,0.,0.,0.))
        bands=[.3,.2]+[0]*8
        self.assertTrue(all(any(eq_color(107,x,0,0,bands))==(x>=7) for x in range(10)))
        self.assertTrue(all(not any(eq_color(107,x,1,0,bands)) for x in range(10)))
        self.assertTrue(all(not any(eq_color(107,x,y,0,[0]*10)) for x in range(10) for y in range(5)))
    def test_fft_ai_brightness_hybrid(self):
        from unittest.mock import Mock
        self.assertEqual(hybrid_brightness({}),.30)
        peak={'fresh':True,'count':1,'bars':1,'age_ms':0}
        mid=dict(peak,age_ms=110)
        idle=dict(peak,age_ms=220)
        self.assertEqual(hybrid_brightness(peak),1.)
        self.assertGreater(hybrid_brightness(mid),.30)
        self.assertLess(hybrid_brightness(mid),1.)
        self.assertEqual(hybrid_brightness(idle),.30)
        self.assertEqual(hybrid_brightness(dict(peak,fresh=False)),.30)
        self.a.beat=Mock()
        self.a.levels=[.6,.4,.8,.2,.1,.5,.3,.7,.9,.2]
        import time
        self.a.updated=time.monotonic()
        for mode,base in ((209,101),(210,107)):
            self.a.beat.get.return_value=peak
            full=self.e.frame(mode,0,.6,'RGBW',[False]*10)
            original=self.e.frame(base,0,.6,'RGBW',[False]*10)
            self.assertEqual(full,original)
            self.a.beat.get.return_value=idle
            dim=self.e.frame(mode,0,.6,'RGBW',[False]*10)
            self.assertTrue(any(dim))
            self.assertEqual([v>0 for v in full],[v>0 for v in dim])
            self.assertTrue(all(abs(d-.30*b)<=1 for d,b in zip(dim,full)))
            self.a.beat.get.return_value={'fresh':False}
            self.assertEqual(self.e.frame(mode,0,.6,'RGBW',[False]*10),dim)
            self.assertEqual(self.e.frame(mode,0,0.,'RGBW',[False]*10),bytes(512))
        self.a.levels=[0]*10
        self.a.beat.get.return_value=peak
        for mode in (209,210):
            self.assertEqual(self.e.frame(mode,0,.6,'RGBW',[False]*10),bytes(512))
        self.assertEqual(auto_mode({'bars':65,'count':257}),209)
        self.assertEqual(auto_mode({'bars':73,'count':289}),210)
    def test_neural_peak_decoding(self):
        b=np.zeros(150); d=np.zeros(150); b[141]=.92; d[141]=.8; b[149]=1
        self.assertEqual(recent_peaks(b,d,.65,1),[(142,.92,.8,True)])
    def test_camera_url(self):
        cfg=self.cfg.copy()
        self.assertEqual(camera_url(cfg,{}),'')
        cfg['camera_password']='a@b:c'
        self.assertEqual(camera_url(cfg,{}),'rtsp://admin:a%40b%3Ac@192.168.1.60:554/stream1')
        cfg['camera_stream']='stream2'
        self.assertEqual(camera_url(cfg,{'ECL_CAMERA_PASSWORD':'test'}),'rtsp://admin:test@192.168.1.60:554/stream2')
        cfg['camera_url']='rtsp://example/custom'
        self.assertEqual(camera_url(cfg,{}),cfg['camera_url'])
    def test_v10(self):
        original=Show(self.cfg['artnet_ip'],0)
        try:
            for m in NAMES:
                for t in [0,.3,1.1,4.5,12.3,77.1]: self.assertEqual(self.e.frame(m,t,.35,'RGBW',[False]*10),original.frame(m,t,.35,'RGBW',[False]*10))
        finally: original.sock.close()
    def test_silence(self):
        for m in EQ_NAMES: self.assertEqual(self.e.frame(m,1,1,'RGBW',[False]*10),bytes(512))
    def test_fft(self):
        rate=48000; t=np.arange(4096)/rate; v=self.a.analyze(.2*np.sin(2*np.pi*1000*t),rate); self.assertGreater(max(v[4:6]),.8); self.assertEqual(self.a.analyze(np.zeros(4096),rate),[0]*10)
    def test_packet(self):
        p=self.e.packet(bytes(512)); self.assertEqual(len(p),530); self.assertEqual(p[:8],b'Art-Net\0')
    def test_control(self):
        self.e.apply({'mode':101,'speed':2,'brightness':50}); self.assertEqual(self.e.mode,101); self.assertEqual(self.e.brightness,.5)
        with self.assertRaises(ValueError): self.e.apply({'mode':500})
        with self.assertRaises(ValueError): self.e.apply({'speed':float('nan')})
        self.e.apply({'mode':0}); self.assertEqual(self.e.latest,bytes(512))
if __name__=='__main__': unittest.main()
