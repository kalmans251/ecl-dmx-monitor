import asyncio, math, threading, time
import numpy as np
from rhythm import OnsetDetector, HOP as ONSET_HOP
from groove import FastGroove,HOP as FAST_HOP
from audio_delay import open_capture

EDGES = [20,60,120,250,500,1000,2000,4000,6000,10000,20000]
FFT_SIZE=4096
FFT_HOP=1024
DISPLAY_BANDS=128

def display_edges(rate,n=FFT_SIZE,count=DISPLAY_BANDS):
    """Near-logarithmic, nonempty FFT-bin intervals; not interpolated bars."""
    freqs=np.fft.rfftfreq(n,1/rate)
    first=int(np.searchsorted(freqs,20))
    end=int(np.searchsorted(freqs,min(20000.,rate/2),side="right"))
    if end-first<count: raise ValueError("FFT frequency bins insufficient")
    desired=np.searchsorted(freqs,np.geomspace(20,min(20000.,rate/2),count+1))
    edges=[first]
    for i in range(1,count):
        edges.append(max(edges[-1]+1,min(int(desired[i]),end-(count-i))))
    return np.array(edges+[end],dtype=np.intp)

class Spectrum:
    def __init__(self, beat=None,cfg=None):
        self.beat=beat
        self.cfg=cfg or {};self.buffered=bool(self.cfg.get('buffered_audio',False));self.delay_ms=int(self.cfg.get('audio_delay_ms',500));self.route=None;self.speaker=''
        if not 300<=self.delay_ms<=1000:raise ValueError('audio_delay_ms 300~1000')
        if int(self.cfg.get('buffer_sample_rate',48000)) not in (44100,48000):raise ValueError('buffer_sample_rate 44100 or 48000')
        self.onset=OnsetDetector();self.groove=FastGroove()
        self.lock=threading.Lock(); self.levels=[0.]*10; self.detail=[0.]*DISPLAY_BANDS
        self.updated=0.; self.error='오디오 연결 대기'; self.device=''; self.gain=1.
        self.stop=threading.Event(); self.peak=np.full(10,.001); self.detail_peak=np.full(DISPLAY_BANDS,.001)
        self.rate=0; self.layout=None; self.window=None; self.coarse_edges=None; self.freq=None
    def prepare(self,n,rate):
        if self.layout is not None and self.rate==rate and len(self.window)==n:return
        self.freq=np.fft.rfftfreq(n,1/rate); self.window=np.hanning(n)
        self.layout=display_edges(rate,n)
        self.coarse_edges=np.searchsorted(self.freq,EDGES)
        self.peak=np.full(10,.001); self.detail_peak=np.full(DISPLAY_BANDS,.001)
        with self.lock: self.rate=rate
    def analyze_bands(self,samples,rate):
        n=len(samples)
        if n<2:return [0.]*10,[0.]*DISPLAY_BANDS
        self.prepare(n,rate)
        samples=samples-samples.mean()
        # Preserve the existing 10-band response and use the same FFT for both views.
        # Scale decay to the new 75%-overlap hop rather than accelerating it 4x.
        decay=.995**(FFT_HOP/FFT_SIZE)
        if np.sqrt(np.mean(samples*samples))<.00035:
            self.peak=np.maximum(.001,self.peak*(.98**(FFT_HOP/FFT_SIZE)))
            self.detail_peak=np.maximum(.001,self.detail_peak*(.98**(FFT_HOP/FFT_SIZE)))
            return [0.]*10,[0.]*DISPLAY_BANDS
        spec=np.abs(np.fft.rfft(samples*self.window))*4/n
        raw=np.array([np.max(spec[a:b],initial=0.) for a,b in zip(self.coarse_edges,self.coarse_edges[1:])])
        e=self.layout
        detail=np.maximum.reduceat(spec[e[0]:e[-1]],e[:-1]-e[0])
        self.peak=np.maximum(np.maximum(self.peak*decay,raw),.002)
        self.detail_peak=np.maximum(np.maximum(self.detail_peak*decay,detail),.002)
        gain=self.gain
        coarse=np.where(raw<.00015,0,np.clip(np.sqrt(raw/self.peak)*gain,0,1))
        fine=np.where(detail<.00015,0,np.clip(np.sqrt(detail/self.detail_peak)*gain,0,1))
        return coarse.tolist(),fine.tolist()
    def analyze(self,samples,rate):
        return self.analyze_bands(samples,rate)[0]
    def get(self):
        with self.lock:
            fresh=time.monotonic()-self.updated<.5
            return {'bands':self.levels[:] if fresh else [0.]*10,'device':self.device,'error':self.error,'fresh':fresh,
                    'sample_rate':self.rate}
    def live(self):
        with self.lock:
            fresh=time.monotonic()-self.updated<.5
            return {'bands128':self.detail[:] if fresh else [0.]*DISPLAY_BANDS,'sample_rate':self.rate,
                    'level':max(self.levels) if fresh else 0.,'fresh':fresh}
    def route_state(self):
        route=self.route
        return {'enabled':self.buffered,'target_ms':self.delay_ms,'speaker':self.speaker,**(route.state() if route is not None else {'status':'error' if self.buffered and self.error else 'waiting' if self.buffered else 'direct','delay_ms':None})}
    def source_at(self,now):
        route=self.route
        return route.source_at(now) if route is not None else None if self.buffered else now
    def run(self):
        while not self.stop.is_set():
            try:
                import pyaudiowpatch as p
                with p.PyAudio() as audio:
                    n=FAST_HOP
                    with open_capture(audio,p,self.cfg,n,self) as (stream,d,rate,channels,route):
                        with self.lock:self.device=d['name'];self.error=''
                        if self.beat is not None:
                            try:self.beat.report_capture(stream.get_input_latency())
                            except (OSError,AttributeError,ValueError):pass
                        samples=np.zeros(FFT_SIZE,dtype=np.float32);filled=0;since_fft=0
                        self.onset.reset(rate);self.groove.reset(rate)
                        legacy_parts=[];legacy_alignment=None
                        while not self.stop.is_set():
                            raw=stream.read(n,exception_on_overflow=False)
                            s=np.frombuffer(raw,dtype=np.int16).astype(np.float32).reshape(-1,channels).mean(axis=1)/32768
                            at=time.monotonic()
                            if route is not None:route.append(raw,at)
                            alignment=self.beat.push(s,rate,at) if self.beat is not None else None
                            memory=getattr(self.beat,'memory',None)
                            self.groove.feed(s,rate,at,alignment,memory)
                            if legacy_parts and alignment is not None and (legacy_alignment is None or legacy_alignment[0]!=alignment[0]):legacy_parts=[]
                            if not legacy_parts:legacy_alignment=alignment
                            legacy_parts.append(s)
                            if sum(len(p) for p in legacy_parts)>=ONSET_HOP:
                                self.onset.feed(np.concatenate(legacy_parts),rate,at,legacy_alignment,memory)
                                legacy_parts=[]
                            k=len(s)
                            if not k:continue
                            if k>=FFT_SIZE:samples[:]=s[-FFT_SIZE:]
                            else:samples[:-k]=samples[k:];samples[-k:]=s
                            filled=min(FFT_SIZE,filled+k)
                            since_fft+=k
                            if filled<FFT_SIZE or since_fft<FFT_HOP:continue
                            since_fft=0
                            levels,detail=self.analyze_bands(samples,rate)
                            with self.lock:
                                self.levels=[max(a,b*(.62**(FFT_HOP/FFT_SIZE))) if a else 0. for a,b in zip(levels,self.levels)]
                                self.detail=detail
                                self.updated=time.monotonic()
            except Exception as e:
                if self.beat is not None:self.beat.invalidate()
                self.onset.reset();self.groove.reset()
                with self.lock:self.error=str(e)[:160];self.levels=[0.]*10;self.detail=[0.]*DISPLAY_BANDS;self.updated=0
                self.stop.wait(3)

async def media(action='status', app_filter=''):
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager=await Manager.request_async()
    if app_filter:
        sessions=[s for s in manager.get_sessions() if app_filter.casefold() in s.source_app_user_model_id.casefold()]
        session=sessions[0] if len(sessions)==1 else None
    else: session=manager.get_current_session()
    if not session: raise RuntimeError('지원되는 미디어 세션 없음')
    if action!='status':
        methods={'play':'try_play_async','pause':'try_pause_async','next':'try_skip_next_async','previous':'try_skip_previous_async'}
        if action in ('shuffle_on','shuffle_off'):
            accepted = await session.try_change_shuffle_active_async(action == 'shuffle_on')
        elif action in ('repeat_all','repeat_off'):
            from winrt.windows.media import MediaPlaybackAutoRepeatMode
            accepted = await session.try_change_auto_repeat_mode_async(MediaPlaybackAutoRepeatMode.LIST if action == 'repeat_all' else MediaPlaybackAutoRepeatMode.NONE)
        else:
            accepted = await getattr(session,methods[action])()
        if not accepted: raise RuntimeError('플레이어가 명령을 거부했습니다')

    props=await session.try_get_media_properties_async(); info=session.get_playback_info(); timeline=session.get_timeline_properties()
    controls = info.controls if info else None
    caps = {k:bool(getattr(controls,v,False)) for k,v in {'play':'is_play_enabled','pause':'is_pause_enabled','next':'is_next_enabled','previous':'is_previous_enabled','shuffle_on':'is_shuffle_enabled','shuffle_off':'is_shuffle_enabled','repeat_all':'is_repeat_enabled','repeat_off':'is_repeat_enabled'}.items()}
    return {'capabilities':caps,'title':props.title,'artist':props.artist,'app':session.source_app_user_model_id,'state':str(info.playback_status.name) if info else 'UNKNOWN','position':max(0,timeline.position.total_seconds()),'duration':max(0,timeline.end_time.total_seconds())}

def volume(value=None):
    from pycaw.pycaw import AudioUtilities
    endpoint=AudioUtilities.GetSpeakers().EndpointVolume
    if value is not None: endpoint.SetMasterVolumeLevelScalar(value/100,None)
    return round(endpoint.GetMasterVolumeLevelScalar()*100)
