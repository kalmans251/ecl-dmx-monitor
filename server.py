import argparse, asyncio, hmac, ipaddress, json, math, os, socket, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from effects import Show, NAMES, LINE_ADDR, ROWS, BLACK, hue, AUTO_MODES, clamp
from audio import Spectrum, volume
from melon_desktop import query as melon_query, ALL_ACTIONS as MELON_ACTIONS, close_worker as close_melon_worker
from melon_queue import query_queue, query_clock, close_metadata, metadata_command
from camera_config import configure_camera
from beat_ai import BeatTracker, AI_NAMES, beat_color, auto_mode, HYBRID_EQ, hybrid_brightness

ROOT=Path(__file__).resolve().parent
EQ_NAMES={101:'10밴드 스펙트럼',102:'중앙 베이스 확장',103:'상하 대칭 EQ',104:'컬러 웨이브',105:'베이스 커튼',106:'고음 스파클',107:'가로 EQ (좌→우)',199:'음악 자동 쇼'}
MODES={**NAMES,**EQ_NAMES,**AI_NAMES}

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
        super().__init__(cfg['artnet_ip'],int(cfg['universe'])); self.audio=audio; self.mode=0; self.brightness=cfg['initial_brightness']/100; self.enabled=cfg['dmx_enabled']; self.latest=bytes(512); self.last_send=0.; self.error=None; self.tx_lock=threading.Lock()
    def send(self,data):
        if self.enabled: super().send(data)
    def frame(self,mode,t,brightness,order,flip):
        if mode not in EQ_NAMES and mode not in AI_NAMES: return super().frame(mode,t,brightness,order,flip)
        bands=self.audio.get()['bands']; data=bytearray(512)
        beat=self.audio.beat.get(visual=True) if mode in AI_NAMES and self.audio.beat is not None else {}
        active=auto_mode(beat) if mode==299 else mode
        hybrid=HYBRID_EQ.get(active)
        # Freeze the envelope for the entire DMX frame so every lit pixel
        # pulses together. FFT still decides which pixels are lit and their hue.
        pulse=hybrid_brightness(beat) if hybrid is not None else 1.
        for x,base in enumerate(LINE_ADDR):
            for y in range(ROWS):
                if hybrid is not None:
                    c=tuple(v*pulse for v in eq_color(hybrid,x,y,t,bands))
                elif active in AI_NAMES:
                    c=beat_color(active,x,y,beat,bands)
                else:
                    c=eq_color(active,x,y,t,bands)
                a=base-1+(4-y if flip[x] else y)*4
                for j,ch in enumerate(order): data[a+j]=round(255*brightness*clamp(c['RGBW'.index(ch)]))
        return bytes(data)
    def run(self):
        last=time.monotonic()
        while not self.stop.is_set():
            now=time.monotonic()
            with self.tx_lock:
                with self.lock:
                    self.phase+=min(.2,now-last)*self.speed; mode,t,b,order,flip=self.mode,self.phase,self.brightness,self.order,self.flip[:]
                data=self.frame(mode,t,b,order,flip)
                try: self.send(data); self.error=None; self.last_send=time.monotonic()
                except OSError as e: self.error=str(e)
                self.latest=data
            if self.audio.beat is not None: self.audio.beat.report_frame(now-last)
            last=now; self.stop.wait(max(0,1/30-(time.monotonic()-now)))
    def state(self):
        with self.tx_lock, self.lock:
            data=self.latest; order=self.order
            pixels=[[ [data[base-1+(4-y if self.flip[x] else y)*4+order.index(ch)] for ch in 'RGBW'] for y in range(5)] for x,base in enumerate(LINE_ADDR)]
            return {'mode':self.mode,'speed':self.speed,'brightness':round(self.brightness*100),'pixels':pixels,'dmx_error':self.error,'dmx_enabled':self.enabled,'output_recent':time.monotonic()-self.last_send<1,'active_mode':AUTO_MODES[int(self.phase//12)%len(AUTO_MODES)] if self.mode==99 else 101+int(self.phase//12)%7 if self.mode==199 else auto_mode(self.audio.beat.get(visual=True)) if self.mode==299 and self.audio.beat is not None else self.mode}
    def apply(self,p):
        if not isinstance(p,dict) or not p or set(p)-{'mode','speed','brightness','gain','beat_lead_ms','beat_predict','beat_auto_sync'}: raise ValueError('잘못된 설정')
        limits={'speed':(.1,5),'brightness':(0,100),'gain':(.3,3)}
        for k,(lo,hi) in limits.items():
            if k in p and (type(p[k]) not in (int,float) or not math.isfinite(p[k]) or not lo<=p[k]<=hi): raise ValueError(k+' 범위 오류')
        if 'beat_lead_ms' in p and (type(p['beat_lead_ms']) is not int or not -100<=p['beat_lead_ms']<=150): raise ValueError('AI 타이밍 -100~150 ms')
        if 'beat_predict' in p and type(p['beat_predict']) is not bool: raise ValueError('AI 예측 설정 오류')
        if 'beat_auto_sync' in p and type(p['beat_auto_sync']) is not bool: raise ValueError('AI 자동 동기화 설정 오류')
        if any(k in p for k in ('beat_lead_ms','beat_predict','beat_auto_sync')) and self.audio.beat is None: raise ValueError('AI 추적기 없음')
        if 'mode' in p and (type(p['mode']) is not int or p['mode'] not in MODES): raise ValueError('모드 오류')
        with self.tx_lock,self.lock:
            if 'mode' in p: self.mode=p['mode']; self.phase=0.
            if 'speed' in p: self.speed=p['speed']
            if 'brightness' in p: self.brightness=p['brightness']/100
            if 'gain' in p: self.audio.gain=p['gain']
            if any(k in p for k in ('beat_lead_ms','beat_predict','beat_auto_sync')): self.audio.beat.timing_settings(p.get('beat_lead_ms'),p.get('beat_predict'),p.get('beat_auto_sync'))
            if self.mode==0:
                self.latest=bytes(512); self.send(self.latest)
    def close(self):
        self.stop.set()
        with self.tx_lock:
            for _ in range(3):
                try: self.send(bytes(512))
                except OSError: pass
            self.sock.close()

class Camera:
    def __init__(self,url):
        self.url=url; self.lock=threading.Lock(); self.jpeg=None; self.updated=0.; self.error='CCTV 비밀번호 설정 필요: python server.py --camera-setup' if not url else '연결 대기'; self.stop=threading.Event()
    def status(self):
        with self.lock: return {'fresh':time.monotonic()-self.updated<3,'error':self.error}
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
                        with self.lock: self.jpeg=jpg.tobytes(); self.updated=now; self.error=''
            except Exception:
                with self.lock: self.jpeg=None; self.updated=0; self.error='카메라 연결 실패: 주소/경로/계정 확인'
            finally:
                if cap is not None: cap.release()
            self.stop.wait(2)

class App:
    def __init__(self,cfg):
        self.cfg=cfg; self.beat=BeatTracker(cfg); self.audio=Spectrum(self.beat); self.engine=Engine(cfg,self.audio); self.camera=Camera(cfg['camera_url']); self.stop=threading.Event(); self.media_lock=threading.Lock(); self.media_state={'provider':'Melon','connected':False,'capabilities':{},'error':'멜론 세션 확인 중'}; self.media_command_lock=threading.Lock(); self.media_wake=threading.Event(); self.media_waiting=0; self.media_wait_lock=threading.Lock(); self.queue_lock=threading.Lock(); self.queue_snapshot={'items':[],'error':'재생목록 조회 대기'}; self.queue_wake=threading.Event(); self.timeline_snapshot={}; self.metadata_lock=self.media_command_lock; self.art_wake=threading.Event(); self.media_ready=threading.Event(); self.last_transport_ok=0.; self.media_retry_at=0.
    def poll_media(self):
        while not self.stop.is_set():
            with self.media_wait_lock: waiting=self.media_waiting
            if not waiting and time.monotonic()>=self.media_retry_at and self.media_command_lock.acquire(blocking=False):
                try:
                    try: state=melon_query(self.cfg.get('melon_session_id',''))
                    except Exception as e: state={'provider':'Melon','connected':False,'capabilities':{},'error':str(e)[:200]}
                    if state.get('control_ready'):
                        self.last_transport_ok=time.monotonic()
                        self.media_ready.set()
                        self.media_retry_at=0.
                    else:
                        self.media_ready.clear()
                        self.media_retry_at=time.monotonic()+4
                    try: state['volume']=volume()
                    except Exception: pass
                    with self.media_lock: self.media_state=state
                finally: self.media_command_lock.release()
            self.media_wake.wait(.5); self.media_wake.clear()
    def store_queue(self,fresh):
        with self.queue_lock:
            if fresh.get('error') and self.queue_snapshot.get('items'):
                # Keep the last verified list, but disable stale playback/scroll actions.
                self.queue_snapshot={**self.queue_snapshot,'items':[{**x,'playable':False} for x in self.queue_snapshot['items']],
                    'scroll':{},'stale':True,'error':fresh['error']}
                return
            old={x.get('label'):x.get('cover') for x in self.queue_snapshot.get('items',[]) if x.get('cover')}
            for row in fresh.get('items',[]):
                if not row.get('cover') and old.get(row.get('label')): row['cover']=old[row['label']]
            fresh['cover_count']=sum(bool(x.get('cover')) for x in fresh.get('items',[]))
            self.queue_snapshot=fresh
    def poll_queue(self):
        next_queue=0
        while not self.stop.is_set():
            with self.media_wait_lock: waiting=self.media_waiting
            # The transport has priority and must be warmed before any full scan.
            if not waiting and self.media_ready.is_set() and time.monotonic()-self.last_transport_ok<3 and self.metadata_lock.acquire(blocking=False):
                try:
                    if time.monotonic()>=next_queue or self.queue_wake.is_set():
                        self.queue_wake.clear()
                        art=self.art_wake.is_set()
                        self.art_wake.clear()
                        fresh=query_queue(capture_art=art,timeout=15)
                        self.store_queue(fresh)
                        next_queue=time.monotonic()+(20 if fresh.get('error') else 12)
                        if fresh.get('error'):
                            self.media_ready.clear()
                            with self.queue_lock: self.timeline_snapshot={}
                            self.media_wake.set()
                        else:
                            clock=query_clock()
                            with self.queue_lock: self.timeline_snapshot=clock if not clock.get('refresh_required') else {}
                    else:
                        clock=query_clock()
                        if clock.get('refresh_required'):
                            next_queue=min(next_queue,time.monotonic()+1)
                            clock={}
                        with self.queue_lock: self.timeline_snapshot=clock
                finally:
                    self.metadata_lock.release()
            self.stop.wait(1)
    def queue_command(self,action,value):
        with self.media_wait_lock: self.media_waiting+=1
        acquired=False
        try:
            acquired=self.metadata_lock.acquire(timeout=5)
            if not acquired: raise RuntimeError('멜론 목록 조회 중입니다. 잠시 후 다시 시도하세요.')
            result=metadata_command(action,value)
            if action=='queue_page':
                self.store_queue(result)
                return {'accepted':True,'message':'멜론 목록 이동 완료','queue':self.queue_state()}
            with self.queue_lock: self.timeline_snapshot={}
            return result
        finally:
            if acquired: self.metadata_lock.release()
            with self.media_wait_lock: self.media_waiting-=1
            self.media_wake.set()
            if action!='seek': self.queue_wake.set()
    def queue_state(self):
        with self.queue_lock: return self.queue_snapshot
    def media_command(self,action,value=None):
        with self.media_wait_lock: self.media_waiting+=1
        acquired=False
        try:
            acquired=self.media_command_lock.acquire(timeout=4)
            if not acquired: raise RuntimeError('멜론 초기 탐색 또는 이전 명령 처리 중 · 다시 시도하세요.')
            return melon_query(self.cfg.get('melon_session_id',''),action,value)
        finally:
            if acquired: self.media_command_lock.release()
            with self.media_wait_lock: self.media_waiting-=1
            self.media_wake.set()
    def state(self):
        with self.media_lock: m=self.media_state.copy()
        with self.queue_lock: clock=self.timeline_snapshot.copy()
        if m.get('control_ready') and clock.get('title')==m.get('title') and clock.get('artist')==m.get('artist') and 0<=time.time()-clock.get('sampled_at',0)<4:
            m.update(position=clock['position'],duration=clock['duration'])
            m['capabilities']={**m.get('capabilities',{}),'seek':bool(clock.get('seek_ready'))}
        return {**self.engine.state(),'audio':self.audio.get(),'beat_ai':self.beat.get(),'gain':self.audio.gain,'media':m,'camera':self.camera.status(),'camera_ip':self.cfg['camera_ip'],'artnet_ip':self.cfg['artnet_ip']}
    def start(self):
        for target in (self.engine.run,self.audio.run,self.beat.run,self.camera.run,self.poll_media,self.poll_queue): threading.Thread(target=target,daemon=True).start()
    def close(self): self.stop.set(); self.audio.stop.set(); self.beat.stop.set(); self.camera.stop.set(); self.media_wake.set(); self.queue_wake.set(); self.engine.close(); close_melon_worker(); close_metadata()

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
        def do_GET(self):
            path=urlsplit(self.path).path
            static={'/':('index.html','text/html'),'/app.js':('app.js','application/javascript'),'/style.css':('style.css','text/css')}
            if path in static:
                name,typ=static[path]; return self.reply(200,(ROOT/'static'/name).read_bytes(),typ+'; charset=utf-8')
            if not self.allowed(): return
            if path=='/api/state': return self.reply(200,app.state())
            if path=='/api/queue': return self.reply(200,app.queue_state())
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
                elif path=='/api/media':
                    if not isinstance(p,dict) or p.get('action') not in MELON_ACTIONS: raise ValueError('미디어 명령 오류')
                    action=p['action']
                    if set(p)!=({'action','value'} if action=='seek' else {'action'}): raise ValueError('미디어 요청 형식 오류')
                    if action=='seek': return self.reply(200,app.queue_command(action,p.get('value')))
                    return self.reply(200,app.media_command(action,p.get('value')))
                elif path=='/api/queue-command':
                    if not isinstance(p,dict) or set(p)!={'action','value'} or p['action'] not in ('queue_play','queue_page'):
                        raise ValueError('목록 명령 오류')
                    return self.reply(200,app.queue_command(p['action'],p['value']))
                elif path=='/api/queue-refresh':
                    if p!={}: raise ValueError('목록 요청 형식 오류')
                    app.art_wake.set(); app.queue_wake.set(); app.media_wake.set()
                elif path=='/api/volume':
                    if not isinstance(p,dict) or set(p)!={'value'} or type(p['value']) is not int or not 0<=p['value']<=100: raise ValueError('볼륨 오류')
                    volume(p['value'])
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
    if args.simulate: cfg['dmx_enabled']=False
    if cfg['host'] not in ('127.0.0.1','localhost') and len(cfg['access_token'])<24: raise SystemExit('LAN 접속 시 access_token 24자 이상 필요')
    if not 0<=cfg['initial_brightness']<=100 or not 0<=cfg['universe']<=32767: raise SystemExit('설정 범위 오류')
    checkpoint=Path(cfg.get('beat_ai_checkpoint','models/beat_this_live.ckpt'))
    cfg['beat_ai_checkpoint']=str(checkpoint if checkpoint.is_absolute() else ROOT/checkpoint)
    app=App(cfg); server=ThreadingHTTPServer((cfg['host'],cfg['port']),handler(app)); app.start()
    print(f"ECL DMX Monitor: http://{cfg['host']}:{cfg['port']} / DMX {'ON' if cfg['dmx_enabled'] else 'SIMULATION'}",flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); app.close()
if __name__=='__main__': main()
