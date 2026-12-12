import asyncio, math, threading, time
import numpy as np

EDGES = [20,60,120,250,500,1000,2000,4000,6000,10000,20000]

class Spectrum:
    def __init__(self, beat=None):
        self.beat=beat
        self.lock = threading.Lock(); self.levels = [0.]*10
        self.updated = 0.; self.error = '오디오 연결 대기'; self.device = ''; self.gain = 1.
        self.stop = threading.Event(); self.peak = np.full(10, .001)
    def analyze(self, samples, rate):
        n = len(samples)
        if n < 2: return [0.]*10
        samples = samples - samples.mean()
        if np.sqrt(np.mean(samples*samples)) < .00035:
            self.peak = np.maximum(.001,self.peak*.98)
            return [0.]*10
        spec = np.abs(np.fft.rfft(samples*np.hanning(n))) * 4/n
        freq = np.fft.rfftfreq(n,1/rate)
        raw = np.array([np.max(spec[(freq>=lo)&(freq<hi)],initial=0.) for lo,hi in zip(EDGES,EDGES[1:])])
        self.peak = np.maximum(np.maximum(self.peak*.995,raw),.002)
        out = np.clip(np.sqrt(raw/self.peak)*self.gain,0,1)
        return np.where(raw<.00015,0,out).tolist()
    def get(self):
        with self.lock:
            fresh = time.monotonic()-self.updated < .5
            return {'bands':self.levels[:] if fresh else [0.]*10,'device':self.device,'error':self.error,'fresh':fresh}
    def run(self):
        while not self.stop.is_set():
            try:
                import pyaudiowpatch as p
                with p.PyAudio() as audio:
                    d = audio.get_default_wasapi_loopback(); rate=int(d['defaultSampleRate']); channels=int(d['maxInputChannels']); n=1024 if self.beat is not None and self.beat.enabled else 4096
                    with audio.open(format=p.paInt16,channels=channels,rate=rate,input=True,input_device_index=d['index'],frames_per_buffer=n) as stream:
                        with self.lock: self.device=d['name']; self.error=''
                        if self.beat is not None:
                            try: self.beat.report_capture(stream.get_input_latency())
                            except (OSError,AttributeError,ValueError): pass
                        fft_parts=[]; fft_size=0
                        while not self.stop.is_set():
                            raw=stream.read(n,exception_on_overflow=False)
                            # Analyze RMS-combined stereo spectra via mono average; never save sound.
                            s=np.frombuffer(raw,dtype=np.int16).astype(np.float32).reshape(-1,channels).mean(axis=1)/32768
                            if self.beat is not None: self.beat.push(s,rate)
                            fft_parts.append(s); fft_size+=len(s)
                            if fft_size<4096: continue
                            samples=np.concatenate(fft_parts); fft_parts=[]; fft_size=0
                            levels=self.analyze(samples,rate)
                            with self.lock:
                                self.levels=[max(a,b*.62) if a else 0. for a,b in zip(levels,self.levels)]; self.updated=time.monotonic()
            except Exception as e:
                if self.beat is not None: self.beat.invalidate()
                with self.lock: self.error=str(e)[:160]; self.levels=[0.]*10; self.updated=0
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
