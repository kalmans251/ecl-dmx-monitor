import argparse, asyncio, hmac, ipaddress, json, math, os, socket, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from effects import Show, NAMES, LINE_ADDR, ROWS, BLACK, hue, AUTO_MODES, clamp
from speaker import Speaker
from audio import Spectrum, volume
from auto_operation import Operation, PersonDetector, AudioOutput
from sleep_player import SleepPlayer
from audio_guard import AudioGuard
from operation_controller import guard_target,transition_state
from light_fade import LightFade
from bass_beat import MODE as BASS_MODE,bass_pulse
from camera_config import configure_camera
from beat_ai import BeatTracker, AI_NAMES, beat_color, auto_mode, HYBRID_EQ, hybrid_brightness

ROOT=Path(__file__).resolve().parent
EQ_NAMES={101:'10밴드 스펙트럼',102:'중앙 베이스 확장',103:'상하 대칭 EQ',104:'컬러 웨이브',105:'베이스 커튼',106:'고음 스파클',107:'가로 EQ (좌→우)',199:'음악 자동 쇼'}
MODES={**NAMES,**EQ_NAMES,**AI_NAMES,BASS_MODE:'Bass Beat EQ · 저음 반박자'}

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
        super().__init__(cfg['artnet_ip'],int(cfg['universe'])); self.audio=audio; self.mode=0; self.brightness=cfg['initial_brightness']/100; self.enabled=cfg['dmx_enabled']; self.latest=bytes(512); self.last_send=0.; self.error=None; self.tx_lock=threading.Lock(); self.sleep_blackout=False; self.sleep_fade=LightFade(); self.sleep_gain=1.; self.sleep_fade_phase='active'; self.output_enabled=True; self.frame_seq=0; self.live_cv=threading.Condition(); self.live_snapshot=None;self.bass_extra=False
    def send(self,data):
        if self.enabled: super().send(data)
    def frame(self,mode,t,brightness,order,flip):
        if mode not in EQ_NAMES and mode not in AI_NAMES and mode!=BASS_MODE: return super().frame(mode,t,brightness,order,flip)
        bands=self.audio.get()['bands']; data=bytearray(512)
        beat=self.audio.beat.get(visual=True) if (mode in AI_NAMES or mode==BASS_MODE) and self.audio.beat is not None else {}
        active=auto_mode(beat) if mode==299 else mode
        hybrid=HYBRID_EQ.get(active)
        bass_level,self.bass_extra=bass_pulse(beat,self.audio.bass.get()) if active==BASS_MODE else (0.,False)
        # Freeze the envelope for the entire DMX frame so every lit pixel
        # pulses together. FFT still decides which pixels are lit and their hue.
        pulse=hybrid_brightness(beat) if hybrid is not None else 1.
        for x,base in enumerate(LINE_ADDR):
            for y in range(ROWS):
                if active==BASS_MODE:
                    # Same ten-column RGB geometry as original 207.
                    c=tuple(v*bass_level for v in beat_color(207,x,y,{'fresh':True,'count':1,'age_ms':0},bands))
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
            self.live_snapshot={'seq':self.frame_seq,'pixels':pixels,'simulated':not self.enabled,'send_error':bool(self.error),'bass_extra':self.bass_extra and not self.sleep_blackout and self.output_enabled and self.mode==BASS_MODE}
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
                # Apply only an outer master-brightness envelope. The selected
                # effect, beat timing, channel mapping and preset stay unchanged.
                self.sleep_gain=self.sleep_fade.sample(now)
                self.sleep_fade_phase=self.sleep_fade.phase(now)
                self.sleep_blackout=self.sleep_gain<=0.
                data=bytes(512) if self.sleep_blackout or not self.output_enabled else self.frame(mode,t,b*self.sleep_gain,order,flip)
                if self.sleep_blackout or not self.output_enabled or mode!=BASS_MODE:self.bass_extra=False
                try: self.send(data); self.error=None; self.last_send=time.monotonic()
                except OSError as e: self.error=str(e)
                self.latest=data
                self.publish(data,order,flip)
            if self.audio.beat is not None: self.audio.beat.report_frame(now-last)
            last=now; self.stop.wait(max(0,1/30-(time.monotonic()-now)))
    def state(self):
        with self.tx_lock, self.lock:
            data=self.latest; order=self.order
            pixels=[[ [data[base-1+(4-y if self.flip[x] else y)*4+order.index(ch)] for ch in 'RGBW'] for y in range(5)] for x,base in enumerate(LINE_ADDR)]
            return {'mode':self.mode,'output_enabled':self.output_enabled,'sleep_blackout':self.sleep_blackout,'bass_extra':self.bass_extra and not self.sleep_blackout and self.output_enabled and self.mode==BASS_MODE,'led_fade_phase':self.sleep_fade_phase,'led_fade_percent':round(self.sleep_gain*100),'effective_brightness':round(self.brightness*self.sleep_gain*100) if self.output_enabled and self.mode!=0 and self.enabled and not self.error else 0,'universe':self.universe,'speed':self.speed,'brightness':round(self.brightness*100),'pixels':pixels,'dmx_error':self.error,'dmx_enabled':self.enabled,'output_recent':time.monotonic()-self.last_send<1,'active_mode':0 if self.sleep_blackout or not self.output_enabled else AUTO_MODES[int(self.phase//12)%len(AUTO_MODES)] if self.mode==99 else 101+int(self.phase//12)%7 if self.mode==199 else auto_mode(self.audio.beat.get(visual=True)) if self.mode==299 and self.audio.beat is not None else self.mode}
    def apply(self,p):
        if not isinstance(p,dict) or not p or set(p)-{'mode','speed','brightness','gain','beat_lead_ms','beat_predict','beat_auto_sync','output_enabled','bass_sensitivity'}: raise ValueError('잘못된 설정')
        limits={'speed':(.1,5),'brightness':(0,100),'gain':(.3,3),'bass_sensitivity':(.6,1.6)}
        for k,(lo,hi) in limits.items():
            if k in p and (type(p[k]) not in (int,float) or not math.isfinite(p[k]) or not lo<=p[k]<=hi): raise ValueError(k+' 범위 오류')
        if 'beat_lead_ms' in p and (type(p['beat_lead_ms']) is not int or not -100<=p['beat_lead_ms']<=150): raise ValueError('AI 타이밍 -100~150 ms')
        if 'beat_predict' in p and type(p['beat_predict']) is not bool: raise ValueError('AI 예측 설정 오류')
        if 'beat_auto_sync' in p and type(p['beat_auto_sync']) is not bool: raise ValueError('AI 자동 동기화 설정 오류')
        if any(k in p for k in ('beat_lead_ms','beat_predict','beat_auto_sync')) and self.audio.beat is None: raise ValueError('AI 추적기 없음')
        if 'mode' in p and (type(p['mode']) is not int or p['mode'] not in MODES): raise ValueError('모드 오류')
        if 'output_enabled' in p and type(p['output_enabled']) is not bool: raise ValueError('출력 설정 오류')
        with self.tx_lock,self.lock:
            if 'output_enabled' in p: self.output_enabled=p['output_enabled']
            if 'mode' in p: self.mode=p['mode']; self.phase=0.
            if 'speed' in p: self.speed=p['speed']
            if 'brightness' in p: self.brightness=p['brightness']/100
            if 'gain' in p: self.audio.gain=p['gain']
            if 'bass_sensitivity' in p:self.audio.bass.set_sensitivity(p['bass_sensitivity'])
            if any(k in p for k in ('beat_lead_ms','beat_predict','beat_auto_sync')): self.audio.beat.timing_settings(p.get('beat_lead_ms'),p.get('beat_predict'),p.get('beat_auto_sync'))
            if self.mode==0 or not self.output_enabled:
                self.latest=bytes(512); self.send(self.latest); self.publish(self.latest,self.order,self.flip)
    def set_sleep(self,off,fade_out=3,fade_in=3,now=None):
        with self.tx_lock:
            self.sleep_fade.request(bool(off),fade_out,fade_in,time.monotonic() if now is None else now)
    def close(self):
        self.stop.set()
        with self.live_cv:self.live_cv.notify_all()
        with self.tx_lock:
            for _ in range(3):
                try: self.send(bytes(512))
                except OSError: pass
            self.sock.close()

class Camera:
    def __init__(self,url,fps=20):
        self.capture_fps=max(5,min(30,int(fps)));self.url=url; self.lock=threading.Lock(); self.jpeg=None; self.updated=0.; self.width=0; self.height=0; self.fps=0.; self.error='CCTV 비밀번호 설정 필요: python server.py --camera-setup' if not url else '연결 대기'; self.stop=threading.Event()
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
                    next_frame=now+1/self.capture_fps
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
    def __init__(self,cfg,schedule_path=None,melon_state_path=None):
        self.cfg=cfg; self.beat=BeatTracker(cfg); self.audio=Spectrum(self.beat)
        self.speaker=Speaker(cfg)
        self.audio.speaker=self.speaker
        self.engine=Engine(cfg,self.audio); self.camera=Camera(cfg['camera_url'],cfg.get('camera_capture_fps',20))
        self.stop=threading.Event(); self.operation=Operation(cfg.get('operation',{}),schedule_path=schedule_path)
        self.detector=PersonDetector(self.camera,cfg); self.output=AudioOutput();self.player=SleepPlayer(bool(cfg.get('sleep_pause_melon',True)),**({'journal_path':melon_state_path} if melon_state_path is not None else {}))
        self.guard=AudioGuard(enabled=bool(cfg.get('sleep_melon_session_guard',True)) and os.name=='nt')
        self.guard_thread=None
        self.output_lock=threading.Lock(); self.output_state=self.output.last.copy()
        # Prevent any LED flash if the server starts outside the allowed window.
        if not self.operation.snapshot()['schedule_allowed'] or (self.player.enabled and self.player.resume_check):
            self.engine.sleep_fade.request(True,0,0,time.monotonic())
            self.engine.sleep_gain=0.;self.engine.sleep_blackout=True;self.engine.sleep_fade_phase='sleep'
        self.operation_thread=None; self.threads=[]; self.live_slots=threading.BoundedSemaphore(4)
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
                with self.output_lock:
                    previous=self.output_state
                    # A failed endpoint must not prevent an actual pause request.
                    silent=previous.get('phase')=='sleep' or (op['mute_requested'] and previous.get('phase')=='error')
                    hold=self.player.tick(op['mute_requested'],silent,prepare=op['schedule_enabled'] or (op['auto'] and op['sleep_enabled'] and op['mute_sleep']))
                    # Keep the master endpoint muted until the independent session
                    # guard has released its owned mutes after verified playback.
                    self.guard.request(guard_target(op['mute_requested'],hold,previous))
                    releasing=not (op['mute_requested'] or hold) and not self.guard.released()
                    # Initial inactive scan is not a reason to mute a playing PC.
                    releasing=releasing and (previous.get('phase') in ('sleep','fading_out') or previous.get('guard',{}).get('requested',False))
                    fade_now=time.monotonic()
                    out=self.output.update(op['mute_requested'] or hold or releasing,op['fade_out'],op['fade_in'],now=fade_now)
                    self.guard.request(guard_target(op['mute_requested'],hold,out))
                    out['player']=self.player.state()
                    out['guard']=self.guard.state()
                    out['transition']=transition_state(op,out,out['guard'])
                    self.output_state=out
                    phase=out['phase']
                    allowed=(phase in ('active','fading_in','fading_out') and not out.get('muted')
                             and (phase=='fading_out' or not (op['mute_requested'] or hold or releasing)))
                    fade=1-out['progress'] if phase=='fading_out' else out['progress'] if phase=='fading_in' else 1.
                    self.speaker.permit(allowed,fade)
                # Both fades share the transition time and configured duration.
                # The LED stays dark during a pending playback resume. It also
                # fades independently if audio fading is disabled/unavailable.
                self.engine.set_sleep(op['blackout_requested'] or ((hold or releasing) and (op['blackout_sleep'] or op['schedule_enabled'] or self.player.resume_check)),op['fade_out'],op['fade_in'],now=fade_now)
                self.stop.wait(.05)
        finally:
            try:self.output.restore()
            except Exception:pass
            if com is not None:com.CoUninitialize()
    def state(self):
        with self.output_lock: out=self.output_state.copy()
        return {**self.engine.state(),'audio':self.audio.get(),'speaker':self.speaker.state(),'beat_ai':self.beat.get(),'gain':self.audio.gain,
                'bass':self.audio.bass.get(),'output':out,'operation':self.operation.snapshot(),'detection':self.detector.state(),
                'camera':self.camera.status(),'camera_ip':self.cfg['camera_ip'],'artnet_ip':self.cfg['artnet_ip']}
    def start(self):
        self.speaker.thread.start()
        for target in (self.engine.run,self.audio.run,self.beat.run,self.camera.run,self.detector.run,self.guard.run,self.run_operation):
            t=threading.Thread(target=target,daemon=True);t.start();self.threads.append(t)
            if target==self.run_operation:self.operation_thread=t
            if target==self.guard.run:self.guard_thread=t
    def close(self):
        self.stop.set();self.detector.stop.set();self.audio.stop.set();self.beat.stop.set();self.camera.stop.set()
        if self.operation_thread is not None:self.operation_thread.join(timeout=3)
        self.speaker.close()
        self.player.close()
        self.guard.close()
        if self.guard_thread is not None:self.guard_thread.join(timeout=2)
        self.engine.close()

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
                    seq=frame['seq']; audio=app.audio.live(); beat=app.beat.get()
                    payload={**frame,'fft':audio,'bass':app.audio.bass.get(),'beat':{k:beat.get(k) for k in ('fresh','visual_age_ms','visual_predicted','downbeat')}}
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
            if path=='/api/speaker': return self.reply(200,app.speaker.state())
            if path=='/api/state': return self.reply(200,app.state())
            if path=='/api/modes': return self.reply(200,MODES)
            if path=='/api/camera-detection':
                jpg=app.detector.image()
                return self.reply(200,jpg,'image/jpeg') if jpg else self.reply(503,{'error':'검출 영상 대기'})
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
                elif path=='/api/speaker': app.speaker.apply(p)
                elif path=='/api/operation': app.operation.apply(p)
                elif path=='/api/volume':
                    if not isinstance(p,dict) or set(p)!={'value'} or type(p['value']) is not int or not 0<=p['value']<=100: raise ValueError('볼륨 오류')
                    # Serialize manual changes with the operation fade worker.
                    with app.output_lock:
                        if app.operation.snapshot()['mute_requested'] or app.output_state.get('phase')!='active':
                            raise ValueError('슬립/페이드 중에는 볼륨 변경 불가')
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
    parser=argparse.ArgumentParser(); parser.add_argument('--config',default=str(ROOT/'config.json')); parser.add_argument('--simulate',action='store_true'); parser.add_argument('--camera-setup',action='store_true'); args=parser.parse_args()
    cfg=json.loads((ROOT/'config.example.json').read_text()); path=Path(args.config)
    if path.exists(): cfg.update(json.loads(path.read_text(encoding='utf-8')))
    configure_camera(cfg, path, force=args.camera_setup, simulate=args.simulate)
    cfg['_simulate']=args.simulate
    if args.simulate: cfg['dmx_enabled']=False
    if cfg['host'] not in ('127.0.0.1','localhost') and len(cfg['access_token'])<24: raise SystemExit('LAN 접속 시 access_token 24자 이상 필요')
    if not 0<=cfg['initial_brightness']<=100 or not 0<=cfg['universe']<=32767: raise SystemExit('설정 범위 오류')
    checkpoint=Path(cfg.get('beat_ai_checkpoint','models/beat_this_live.ckpt'))
    cfg['beat_ai_checkpoint']=str(checkpoint if checkpoint.is_absolute() else ROOT/checkpoint)
    app=App(cfg,schedule_path=path.with_name(path.stem+'.schedule.json'),melon_state_path=path.with_name(path.stem+'.melon-state.json')); server=ThreadingHTTPServer((cfg['host'],cfg['port']),handler(app)); app.start()
    print(f'RP-52P API ready · {ROOT} · PID {os.getpid()}',flush=True)
    print(f"ECL DMX Monitor: http://{cfg['host']}:{cfg['port']} / DMX {'ON' if cfg['dmx_enabled'] else 'SIMULATION'}",flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); app.close()
if __name__=='__main__': main()
