import json, unittest
from pathlib import Path
import numpy as np
from effects import Show,NAMES,LINE_ADDR
from audio import Spectrum
from server import Engine,EQ_NAMES
from camera_config import camera_url
from melon import validate_request, allowed_page, CHARTS, normalize_rows, cover_url
class Test(unittest.TestCase):
    def setUp(self):
        self.cfg=json.loads(Path('config.example.json').read_text()); self.cfg['dmx_enabled']=False; self.a=Spectrum(); self.e=Engine(self.cfg,self.a)
    def tearDown(self): self.e.close()
    def test_melon_requests(self):
        self.assertEqual(validate_request({'chart':'top100','action':'shuffle'}),('top100','shuffle'))
        for chart in CHARTS:
            self.assertTrue(allowed_page(CHARTS[chart][1]))
        for data in ({'chart':'other','action':'open'},{'chart':'my','action':'all'},{'chart':[],'action':'all'},{'chart':'top100','action':'click','url':'https://example.com'}):
            with self.assertRaises(ValueError): validate_request(data)
        self.assertFalse(allowed_page('https://www.melon.com.example.org/chart/'))
    def test_catalog(self):
        catalog='a'*32
        self.assertEqual(validate_request({'chart':'top100','action':'track','song_id':'123','catalog':catalog}),('top100','track'))
        self.assertEqual(validate_request({'chart':'top100','action':'search','query':'가수'}),('top100','search'))
        for data in ({'chart':'top100','action':'track','song_id':'1;2','catalog':catalog},{'chart':'top100','action':'track','song_id':'123','catalog':'bad'},{'chart':'top100','action':'search','query':' '}):
            with self.assertRaises(ValueError): validate_request(data)
        rows=[{'song_id':'123','title':'곡','artist':'가수','rank':'1','cover':'https://cdnimg.melon.co.kr/a.jpg','playable':True},{'song_id':'123','title':'중복'},{'song_id':'bad','title':'잘못된 ID'}]
        songs=normalize_rows(rows)
        self.assertEqual(len(songs),1)
        self.assertEqual(songs[0]['rank'],1)
        self.assertTrue(songs[0]['playable'])
        self.assertEqual(cover_url('https://cdnimg.melon.co.kr.example.org/a.jpg'),'')
        self.assertEqual(cover_url('javascript:alert(1)'),'')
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
