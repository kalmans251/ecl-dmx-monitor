import argparse, asyncio, hmac, ipaddress, json, math, os, socket, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from collections import deque
from urllib.parse import urlsplit
from effects import Show, NAMES, LINE_ADDR, ROWS, BLACK, hue, AUTO_MODES, clamp
from audio import Spectrum, volume
from auto_operation import Operation, PersonDetector, AudioOutput
from music_learning import MusicMemory
from rhythm import RHYTHM_NAMES,rhythm_color,classify_phase
from groove import NAMES as GROOVE_NAMES,GROOVE_MODES,groove_color,classify_attack
from rhythm_clock import RhythmClock,MODE as HUMAN_MODE,NAME as HUMAN_NAME,human_color
from eq_groove import MODE as EQ_GROOVE,LEGACY as EQ_LEGACY,eq_pulse,eq207_color,confirmed_age_at
from camera_config import configure_camera
from beat_ai import BeatTracker, AI_NAMES, beat_color, auto_mode, HYBRID_EQ, hybrid_brightness

ROOT=Path(__file__).resolve().parent
EQ_NAMES={101:'10밴드 스펙트럼',102:'중앙 베이스 확장',103:'상하 대칭 EQ',104:'컬러 웨이브',105:'베이스 커튼',106:'고음 스파클',107:'가로 EQ (좌→우)',199:'음악 자동 쇼'}
MODES={**NAMES,**EQ_NAMES,**AI_NAMES,**RHYTHM_NAMES,**GROOVE_NAMES,HUMAN_MODE:HUMAN_NAME,EQ_GROOVE:'AI 하이브리드 EQ · 비트 중심',EQ_LEGACY:'AI 하이브리드 EQ · 기존 207'}
FAST_MODES=GROOVE_MODES|{HUMAN_MODE,EQ_GROOVE}

def eq_color(mode,x,y,t,bands):
    if max(bands)<.04: return BLACK
    if mode==199: mode=101+int(t//12)%7
    level=bands[x]; bass=max(bands[:3]); high=max(bands[7:]);
    if mode==101: on=y<int(level*5+.25); h=.37-y*.075
    elif mode==102: on=abs(x-4.5)<bass*5 and abs(y-2)<1+2*bass; h=.55+y*.045
    elif mode==103: on=abs(y-2)<level*2.6; h=.55+x*.055
    elif mode==104: on=level>.12 and (.5+.5*math.sin(x*.8+y*.9-t*5))<level; h=x*.1+t*.15
    elif mode==105: on=4-y<int(bass*5+.25); h=.03+y*.05
    elif mode==106: on=high>.15 and math.sin(x*97+y*31+int(t*8)*17)>1-high*.85; h=.58+x*.04
    elif mode==107:
        # x=9 leftmost, x=0 rightmost; y=0 bottom, low to high.
        level=max(bands[2*y:2*y+2]); width=int(clamp(level)*10+.5) if level>=.04 else 0
        on=(9-x)<width; h=.03+y*.12
    else: return BLACK
    return hue(h,1.,.9) if on else BLACK

class Engine(Show):
    def __init__(self,cfg,audio):
        super().__init__(cfg['artnet_ip'],int(cfg['universe'])); self.audio=audio; self.mode=0; self.brightness=cfg['initial_brightness']/100; self.enabled=cfg['dmx_enabled']; self.latest=bytes(512); self.last_send=0.; self.error=None; self.tx_lock=threading.Lock(); self.sleep_blackout=False; self.output_enabled=True; self.frame_seq=0; self.live_cv=threading.Condition(); self.live_snapshot=None
        self.clock=RhythmClock();self.history=deque(maxlen=160);self.clock_state={'locked':False}
        self.confirmed_beats=deque(maxlen=32);self.confirmed_age=None;self.eq_last_pulse=0.;self.route_identity=None
        self.eq_extra_bass=bool(cfg.get('eq207_extra_bass',False))
        self.output_lead_ms=int(cfg.get('buffer_led_lead_ms',20))
        if not 0<=self.output_lead_ms<=80:raise ValueError('buffer_led_lead_ms 0~80')
        self.groove_fps=int(cfg.get('groove_dmx_fps',40))
        if self.groove_fps not in (30,40):raise ValueError('groove_dmx_fps must be 30 or 40')
    def send(self,data):
        if self.enabled: super().send(data)
    def sample_context(self,now=None):
        now=time.monotonic() if now is None else now
        bands=self.audio.get()['bands']
        beat=self.audio.beat.get(now=now,visual=True) if self.audio.beat is not None else {}
        onset=self.audio.onset.get(now);fast=self.audio.groove.get(now)
        level=max(bands,default=0.)
        self.clock.observe(beat,now,level>=.04)
        route=self.audio.route
        identity=(id(route),route.underruns,route.overruns) if route is not None else None
        if identity!=self.route_identity:
            self.history.clear();self.confirmed_beats.clear();self.route_identity=identity
        confirmed=beat.get('confirmed_age_ms')
        if beat.get('fresh') and confirmed is not None and 0<=confirmed<=700:
            stamp=now-confirmed/1000
            if not self.confirmed_beats or stamp-self.confirmed_beats[-1]>.18:self.confirmed_beats.append(stamp)
        sample=(now,bands,beat,onset,fast)
        if self.audio.buffered:
            self.history.append(sample)
            # The source timestamp comes from the PCM actually scheduled for
            # the speaker, not an assumed fixed sleep or capture timestamp.
            target=self.audio.source_at(now+self.output_lead_ms/1000)
            if target is None:target=self.audio.source_at(now)
            if target is None:
                self.clock_state={'locked':False};return None
            sample=next((r for r in reversed(self.history) if r[0]<=target),None)
            if sample is None or target-sample[0]>.10:
                self.clock_state={'locked':False};return None
        else:target=now
        stamp,bands,beat,onset,fast=sample
        self.clock_state=self.clock.sample(target,max(bands,default=0.)>=.04)
        # Correct the age of the historical snapshots to the selected audio time.
        dt=max(0.,target-stamp)
        if dt and fast.get('fresh'):
            fast={**fast,'ages':[None if v is None else v+dt for v in fast['ages']]}
        self.confirmed_age=confirmed_age_at(self.confirmed_beats,target) if self.audio.buffered else None
        return bands,beat,onset,fast,self.clock_state
    def frame(self,mode,t,brightness,order,flip,context=None):
        if mode not in EQ_NAMES and mode not in AI_NAMES and mode not in RHYTHM_NAMES and mode not in FAST_MODES and mode!=EQ_LEGACY:return super().frame(mode,t,brightness,order,flip)
        if context is None:context=self.sample_context()
        if context is None:
            self.eq_last_pulse=0.
            return bytes(512)
        bands,beat,onset,fast,clock=context
        data=bytearray(512)
        active=auto_mode(beat) if mode==299 else mode
        hybrid=HYBRID_EQ.get(active)
        # Freeze the envelope for the entire DMX frame so every lit pixel
        # pulses together. FFT still decides which pixels are lit and their hue.
        pulse=hybrid_brightness(beat) if hybrid is not None else 1.
        # In buffered mode use the confirmed source-time beat, not an older
        # snapshot's forecast (which would otherwise add a second accent).
        eqbeat=beat if not self.audio.buffered else {}
        eqpulse=eq_pulse(eqbeat,fast,clock,self.confirmed_age,self.eq_extra_bass) if active==EQ_GROOVE and mode==EQ_GROOVE else 0.
        self.eq_last_pulse=eqpulse
        for x,base in enumerate(LINE_ADDR):
            for y in range(ROWS):
                if active==EQ_GROOVE and mode==EQ_GROOVE:
                    c=eq207_color(x,y,bands,eqpulse)
                elif active==EQ_LEGACY:
                    c=beat_color(207,x,y,beat,bands)
                elif active==HUMAN_MODE:
                    c=human_color(x,y,clock,groove_color(220,x,y,beat,fast,eq_color(101,x,y,t,bands)),max(bands))
                elif active in GROOVE_MODES:
                    c=groove_color(active,x,y,beat,fast,eq_color(101,x,y,t,bands))
                elif active in RHYTHM_NAMES:
                    c=rhythm_color(active,x,y,beat,onset,eq_color(101,x,y,t,bands))
                elif hybrid is not None:
                    c=tuple(v*pulse for v in eq_color(hybrid,x,y,t,bands))
                elif active in AI_NAMES:
                    c=beat_color(active,x,y,beat,bands)
                else:
                    c=eq_color(active,x,y,t,bands)
                a=base-1+(4-y if flip[x] else y)*4
                for j,ch in enumerate(order): data[a+j]=round(255*brightness*clamp(c['RGBW'.index(ch)]))
        return bytes(data)
    def publish(self,data,order,flip):
        # Called while holding tx_lock, after the exact DMX payload has been sent.
        pixels=[[[data[base-1+(4-y if flip[x] else y)*4+order.index(ch)] for ch in 'RGBW'] for y in range(5)] for x,base in enumerate(LINE_ADDR)]
        with self.live_cv:
            self.frame_seq+=1
            self.live_snapshot={'seq':self.frame_seq,'pixels':pixels,'simulated':not self.enabled,'send_error':bool(self.error)}
            self.live_cv.notify_all()
    def wait_frame(self,seq):
        with self.live_cv:
            self.live_cv.wait_for(lambda: self.stop.is_set() or (self.live_snapshot is not None and self.live_snapshot['seq']!=seq),timeout=1.)
            return self.live_snapshot if not self.stop.is_set() else None
    def run(self):
        last=time.monotonic()
        while not self.stop.is_set():
            now=time.monotonic()
            with self.tx_lock:
                with self.lock:
                    self.phase+=min(.2,now-last)*self.speed; mode,t,b,order,flip=self.mode,self.phase,self.brightness,self.order,self.flip[:]
                context=self.sample_context(now)
                data=bytes(512) if self.sleep_blackout or not self.output_enabled or (self.audio.buffered and context is None and mode>=100) else self.frame(mode,t,b,order,flip,context)
                if self.sleep_blackout or not self.output_enabled or context is None or mode!=EQ_GROOVE:self.eq_last_pulse=0.
                try: self.send(data); self.error=None; self.last_send=time.monotonic()
                except OSError as e: self.error=str(e)
                self.latest=data
                self.publish(data,order,flip)
            if self.audio.beat is not None: self.audio.beat.report_frame(now-last)
            last=now; fps=self.groove_fps if mode in FAST_MODES else 30
            self.stop.wait(max(0,1/fps-(time.monotonic()-now)))
    def state(self):
        with self.tx_lock, self.lock:
            data=self.latest; order=self.order
            pixels=[[ [data[base-1+(4-y if self.flip[x] else y)*4+order.index(ch)] for ch in 'RGBW'] for y in range(5)] for x,base in enumerate(LINE_ADDR)]
            return {'mode':self.mode,'output_enabled':self.output_enabled,'sleep_blackout':self.sleep_blackout,'universe':self.universe,'target_fps':self.groove_fps if self.mode in FAST_MODES else 30,'rhythm_clock':self.clock_state.copy(),'eq207_extra_bass':self.eq_extra_bass,'eq207_pulse':round(self.eq_last_pulse,3) if self.mode==EQ_GROOVE and self.output_enabled and not self.sleep_blackout and not self.error else 0.,'buffer_led_lead_ms':self.output_lead_ms,'speed':self.speed,'brightness':round(self.brightness*100),'pixels':pixels,'dmx_error':self.error,'dmx_enabled':self.enabled,'output_recent':time.monotonic()-self.last_send<1,'active_mode':0 if self.sleep_blackout or not self.output_enabled else AUTO_MODES[int(self.phase//12)%len(AUTO_MODES)] if self.mode==99 else 101+int(self.phase//12)%7 if self.mode==199 else auto_mode(self.audio.beat.get(visual=True)) if self.mode==299 and self.audio.beat is not None else self.mode}
    def apply(self,p):
        if not isinstance(p,dict) or not p or set(p)-{'mode','speed','brightness','gain','beat_lead_ms','beat_predict','beat_auto_sync','output_enabled','onset_sensitivity','buffer_led_lead_ms','eq207_extra_bass'}: raise ValueError('잘못된 설정')
        limits={'speed':(.1,5),'brightness':(0,100),'gain':(.3,3),'onset_sensitivity':(.5,2)}
        for k,(lo,hi) in limits.items():
            if k in p and (type(p[k]) not in (int,float) or not math.isfinite(p[k]) or not lo<=p[k]<=hi): raise ValueError(k+' 범위 오류')
        if 'eq207_extra_bass' in p and type(p['eq207_extra_bass']) is not bool:raise ValueError('207 반박자 설정 오류')
        if 'buffer_led_lead_ms' in p and (type(p['buffer_led_lead_ms']) is not int or not 0<=p['buffer_led_lead_ms']<=80):raise ValueError('LED 선행 0~80 ms')
        if 'beat_lead_ms' in p and (type(p['beat_lead_ms']) is not int or not -100<=p['beat_lead_ms']<=150): raise ValueError('AI 타이밍 -100~150 ms')
        if 'beat_predict' in p and type(p['beat_predict']) is not bool: raise ValueError('AI 예측 설정 오류')
        if 'beat_auto_sync' in p and type(p['beat_auto_sync']) is not bool: raise ValueError('AI 자동 동기화 설정 오류')
        if any(k in p for k in ('beat_lead_ms','beat_predict','beat_auto_sync')) and self.audio.beat is None: raise ValueError('AI 추적기 없음')
        if 'mode' in p and (type(p['mode']) is not int or p['mode'] not in MODES): raise ValueError('모드 오류')
        if 'output_enabled' in p and type(p['output_enabled']) is not bool: raise ValueError('출력 설정 오류')
        with self.tx_lock,self.lock:
            if 'eq207_extra_bass' in p:self.eq_extra_bass=p['eq207_extra_bass']
            if 'buffer_led_lead_ms' in p:self.output_lead_ms=p['buffer_led_lead_ms']
            if 'output_enabled' in p: self.output_enabled=p['output_enabled']
            if 'mode' in p: self.mode=p['mode']; self.phase=0.
            if 'speed' in p: self.speed=p['speed']
            if 'brightness' in p: self.brightness=p['brightness']/100
            if 'gain' in p: self.audio.gain=p['gain']
            if 'onset_sensitivity' in p:
                self.audio.onset.set_sensitivity(p['onset_sensitivity']);self.audio.groove.set_sensitivity(p['onset_sensitivity'])
            if any(k in p for k in ('beat_lead_ms','beat_predict','beat_auto_sync')): self.audio.beat.timing_settings(p.get('beat_lead_ms'),p.get('beat_predict'),p.get('beat_auto_sync'))
            if self.mode==0 or not self.output_enabled:
                self.latest=bytes(512); self.send(self.latest); self.publish(self.latest,self.order,self.flip)
    def set_sleep(self,off):
        with self.tx_lock:
            self.sleep_blackout=bool(off)
    def close(self):
        self.stop.set()
        with self.live_cv:self.live_cv.notify_all()
        with self.tx_lock:
            for _ in range(3):
                try: self.send(bytes(512))
                except OSError: pass
            self.sock.close()

class Camera:
    def __init__(self,url):
        self.url=url; self.lock=threading.Lock(); self.jpeg=None; self.updated=0.; self.width=0; self.height=0; self.fps=0.; self.error='CCTV 비밀번호 설정 필요: python server.py --camera-setup' if not url else '연결 대기'; self.stop=threading.Event()
    def status(self):
        with self.lock: return {'fresh':time.monotonic()-self.updated<3,'error':self.error,'width':self.width,'height':self.height,'fps':round(self.fps,1)}
    def run(self):
        if not self.url: return
        import cv2
        os.environ.setdefault('OPENCV_FFMPEG_CAPTURE_OPTIONS','rtsp_transport;tcp')
        while not self.stop.is_set():
            cap=None
            try:
                cap=cv2.VideoCapture(self.url,cv2.CAP_FFMPEG,[cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,5000,cv2.CAP_PROP_READ_TIMEOUT_MSEC,5000])
                if not cap.isOpened(): raise RuntimeError('카메라 연결 실패: RTSP 경로/계정 확인')
                next_frame=0.
                while not self.stop.is_set():
                    ok,frame=cap.read()
                    if not ok: raise RuntimeError('영상 수신 중단')
                    now=time.monotonic()
                    if now<next_frame: continue
                    next_frame=now+.1
                    h,w=frame.shape[:2]
                    if w>1280: frame=cv2.resize(frame,(1280,round(h*1280/w)))
                    ok,jpg=cv2.imencode('.jpg',frame,[cv2.IMWRITE_JPEG_QUALITY,75])
                    if ok:
                        with self.lock:
                            dt=now-self.updated
                            self.fps=(.8*self.fps+.2/dt) if 0<dt<1 and self.fps else (1/dt if 0<dt<1 else 0.)
                            self.width=w; self.height=h; self.jpeg=jpg.tobytes(); self.updated=now; self.error=''
            except Exception:
                with self.lock: self.jpeg=None; self.updated=0; self.error='카메라 연결 실패: 주소/경로/계정 확인'
            finally:
                if cap is not None: cap.release()
            self.stop.wait(2)

class App:
    def __init__(self,cfg):
        self.cfg=cfg; self.beat=BeatTracker(cfg); self.memory=MusicMemory(cfg); self.beat.memory=self.memory; self.audio=Spectrum(self.beat,cfg)
        self.engine=Engine(cfg,self.audio); self.camera=Camera(cfg['camera_url'])
        self.stop=threading.Event(); self.operation=Operation(cfg.get('operation',{}))
        self.detector=PersonDetector(self.camera); self.output=AudioOutput()
        self.output_lock=threading.Lock(); self.output_state=self.output.last.copy()
        self.operation_thread=None; self.memory_thread=None; self.threads=[]; self.live_slots=threading.BoundedSemaphore(4)
    def run_operation(self):
        # All endpoint mute ownership lives on this COM-initialized worker.
        com=None
        try:
            if os.name=='nt':
                import comtypes
                comtypes.CoInitialize()
                com=comtypes
        except Exception: pass
        try:
            while not self.stop.is_set():
                op=self.operation.tick(self.detector.state())
                self.engine.set_sleep(op['blackout_requested'])
                out=self.output.update(op['mute_requested'])
                with self.output_lock:self.output_state=out
                self.stop.wait(.5)
        finally:
            try:self.output.restore()
            except Exception:pass
            if com is not None:com.CoUninitialize()
    def state(self):
        with self.output_lock: out=self.output_state.copy()
        return {**self.engine.state(),'audio':self.audio.get(),'beat_ai':self.beat.get(),'gain':self.audio.gain,
                'audio_route':self.audio.route_state(),'learning':self.memory.state(),'rhythm':self.audio.onset.get(),'groove':self.audio.groove.get(),'output':out,'operation':self.operation.snapshot(),'detection':self.detector.state(),
                'camera':self.camera.status(),'camera_ip':self.cfg['camera_ip'],'artnet_ip':self.cfg['artnet_ip']}
    def start(self):
        for target in (self.engine.run,self.audio.run,self.beat.run,self.camera.run,self.detector.run,self.run_operation,self.memory.run):
            t=threading.Thread(target=target,daemon=True);t.start();self.threads.append(t)
            if target==self.run_operation:self.operation_thread=t
            if target==self.memory.run:self.memory_thread=t
    def close(self):
        self.stop.set();self.detector.stop.set();self.audio.stop.set();self.beat.stop.set();self.camera.stop.set()
        if self.operation_thread is not None:self.operation_thread.join(timeout=3)
        self.engine.close()
        self.memory.stop.set()
        if self.memory_thread is not None:self.memory_thread.join(timeout=4)

def handler(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def reply(self,status,body,kind='application/json; charset=utf-8'):
            if not isinstance(body,bytes): body=json.dumps(body,ensure_ascii=False).encode()
            self.send_response(status); self.send_header('Content-Type',kind); self.send_header('Content-Length',str(len(body))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.end_headers(); self.wfile.write(body)
        def allowed(self):
            # Local by default; for LAN access a shared token is mandatory. Never expose via WAN.
            token=app.cfg['access_token']; supplied=self.headers.get('X-Access-Token','')
            if token and not hmac.compare_digest(token,supplied): self.reply(401,{'error':'접근 토큰 필요'}); return False
            if not token and not ipaddress.ip_address(self.client_address[0]).is_loopback: self.reply(403,{'error':'로컬 접속 전용'}); return False
            origin=self.headers.get('Origin')
            if origin and urlsplit(origin).netloc != self.headers.get('Host'): self.reply(403,{'error':'외부 origin 거부'}); return False
            return True
        def live_stream(self):
            if not app.live_slots.acquire(blocking=False): return self.reply(503,{'error':'실시간 모니터 연결 수 초과'})
            try:
                self.connection.settimeout(3.)
                self.send_response(200); self.send_header('Content-Type','application/x-ndjson; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Connection','close'); self.end_headers(); self.close_connection=True
                seq=-1
                while not app.stop.is_set():
                    frame=app.engine.wait_frame(seq)
                    if frame is None: continue
                    if frame['seq']==seq: continue
                    seq=frame['seq']; audio=app.audio.live(); beat=app.beat.get(); onset=app.audio.onset.get()
                    onset['phase']=classify_phase(beat,onset)
                    fast=app.audio.groove.get();fast['phase']=classify_attack(beat,fast['ages'][0])
                    payload={**frame,'fft':audio,'rhythm':onset,'groove':fast,'beat':{k:beat.get(k) for k in ('fresh','visual_age_ms','visual_predicted','downbeat')}}
                    self.wfile.write((json.dumps(payload,separators=(',',':'))+'\n').encode('utf-8')); self.wfile.flush()
            except (OSError,ConnectionError): pass
            finally: app.live_slots.release()
        def do_GET(self):
            path=urlsplit(self.path).path
            static={'/':('index.html','text/html'),'/app.js':('app.js','application/javascript'),'/style.css':('style.css','text/css')}
            if path in static:
                name,typ=static[path]; return self.reply(200,(ROOT/'static'/name).read_bytes(),typ+'; charset=utf-8')
            if not self.allowed(): return
            if path=='/api/live': return self.live_stream()
            if path=='/api/state': return self.reply(200,app.state())
            if path=='/api/modes': return self.reply(200,MODES)
            if path=='/api/camera':
                with app.camera.lock: jpg=app.camera.jpeg if time.monotonic()-app.camera.updated<3 else None
                return self.reply(200,jpg,'image/jpeg') if jpg else self.reply(503,{'error':'영상 없음'})
            self.reply(404,{'error':'not found'})
        def do_POST(self):
            path=urlsplit(self.path).path
            if not self.allowed(): return
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=4096 or self.headers.get_content_type()!='application/json': raise ValueError('JSON 요청 필요')
                p=json.loads(self.rfile.read(n)); path=urlsplit(self.path).path
                if path=='/api/control': app.engine.apply(p)
                elif path=='/api/operation': app.operation.apply(p)
                elif path=='/api/learning':
                    if not isinstance(p,dict) or set(p)!={'enabled'}:raise ValueError('학습 설정 오류')
                    app.memory.set_enabled(p['enabled'])
                elif path=='/api/volume':
                    if not isinstance(p,dict) or set(p)!={'value'} or type(p['value']) is not int or not 0<=p['value']<=100: raise ValueError('볼륨 오류')
                    # Existing PC master volume control; no player-specific API.
                    if os.name=='nt':
                        import comtypes
                        comtypes.CoInitialize()
                        try: volume(p['value'])
                        finally: comtypes.CoUninitialize()
                    else: volume(p['value'])
                else: return self.reply(404,{'error':'not found'})
                self.reply(200,{'ok':True})
            except (ValueError,TypeError,KeyError) as e: self.reply(400,{'error':str(e)[:160]})
            except Exception as e: self.reply(503,{'error':str(e)[:160]})
    return Handler

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--config',default=str(ROOT/'config.json')); parser.add_argument('--simulate',action='store_true'); parser.add_argument('--camera-setup',action='store_true'); parser.add_argument('--buffered-audio',action='store_true'); parser.add_argument('--audio-delay-ms',type=int); args=parser.parse_args()
    cfg=json.loads((ROOT/'config.example.json').read_text()); path=Path(args.config)
    if path.exists(): cfg.update(json.loads(path.read_text(encoding='utf-8')))
    if args.buffered_audio:cfg['buffered_audio']=True
    if args.audio_delay_ms is not None:cfg['audio_delay_ms']=args.audio_delay_ms
    configure_camera(cfg, path, force=args.camera_setup, simulate=args.simulate)
    if args.simulate: cfg['dmx_enabled']=False
    if cfg['host'] not in ('127.0.0.1','localhost') and len(cfg['access_token'])<24: raise SystemExit('LAN 접속 시 access_token 24자 이상 필요')
    if not 0<=cfg['initial_brightness']<=100 or not 0<=cfg['universe']<=32767: raise SystemExit('설정 범위 오류')
    checkpoint=Path(cfg.get('beat_ai_checkpoint','models/beat_this_live.ckpt'))
    cfg['beat_ai_checkpoint']=str(checkpoint if checkpoint.is_absolute() else ROOT/checkpoint)
    memory_path=Path(cfg.get('music_learning_db','learning/music_memory.sqlite3'))
    cfg['music_learning_db']=str(memory_path if memory_path.is_absolute() else ROOT/memory_path)
    app=App(cfg); server=ThreadingHTTPServer((cfg['host'],cfg['port']),handler(app)); app.start()
    print(f"ECL DMX Monitor: http://{cfg['host']}:{cfg['port']} / DMX {'ON' if cfg['dmx_enabled'] else 'SIMULATION'}",flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); app.close()
if __name__=='__main__': main()
