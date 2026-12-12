"""Opt-in stereo virtual-cable audio bridge. No disk audio, no player API."""
from collections import deque
from contextlib import contextmanager, ExitStack
import math
import threading
import time

class DelayBuffer:
    """Bounded PCM FIFO; track source time against PortAudio DAC timestamps.

    Independent capture/render clocks can drift. Rebuffer on under/overflow
    instead of letting latency grow indefinitely or replaying old samples.
    """
    def __init__(self,rate,delay_ms,channels=2):
        self.rate=int(rate);self.channels=channels;self.bpf=2*channels
        self.target=round(self.rate*delay_ms/1000)
        self.limit=self.target+round(self.rate*.18)
        self.lock=threading.Lock();self.chunks=deque();self.spans=deque(maxlen=256)
        self.frames=0;self.started=False;self.underruns=0;self.overruns=0;self.callback_flags=0
        self.fallback_latency=.03;self.estimated=True;self.closed=False

    def append(self,raw,at):
        n=len(raw)//self.bpf
        if not n:return
        if len(raw)!=n*self.bpf:raise ValueError("unaligned PCM")
        with self.lock:
            if self.closed:return
            if self.frames+n>self.limit:
                self.chunks.clear();self.frames=0;self.started=False;self.overruns+=1
                self.spans.clear()
            self.chunks.append((raw,at-n/self.rate))
            self.frames+=n

    def pull(self,n,dac_at):
        need=n;out=[]
        with self.lock:
            if self.closed:return bytes(n*self.bpf)
            if not self.started:
                if self.frames<max(self.target,n):return bytes(n*self.bpf)
                self.started=True
            if self.frames<n:
                self.started=False;self.underruns+=1
                self.chunks.clear();self.frames=0;self.spans.clear()
                return bytes(n*self.bpf)
            offset=0
            while need:
                raw,source=self.chunks.popleft()
                size=len(raw)//self.bpf;take=min(need,size)
                out.append(raw[:take*self.bpf])
                start=dac_at+offset/self.rate
                self.spans.append((start,start+take/self.rate,source))
                if take<size:self.chunks.appendleft((raw[take*self.bpf:],source+take/self.rate))
                need-=take;offset+=take;self.frames-=take
        return b"".join(out)

    def callback(self,continue_flag):
        def cb(in_data,frame_count,time_info,status):
            now=time.monotonic()
            try:
                delta=float(time_info["output_buffer_dac_time"])-float(time_info["current_time"])
                valid=math.isfinite(delta) and 0.<delta<=.5
            except (KeyError,TypeError,ValueError):valid=False;delta=0.
            self.estimated=not valid
            if not valid:delta=self.fallback_latency
            if status:self.callback_flags+=1
            return self.pull(frame_count,now+delta),continue_flag
        return cb

    def source_at(self,when):
        with self.lock:
            if self.closed or not self.started:return None
            for start,end,source in reversed(self.spans):
                if start<=when<end:return source+when-start
        return None

    def state(self,now=None):
        now=time.monotonic() if now is None else now
        source=self.source_at(now)
        with self.lock:
            return {"status":"playing" if source is not None else "buffering",
                    "queued_ms":round(self.frames*1000/self.rate,1),
                    "delay_ms":round((now-source)*1000,1) if source is not None else None,
                    "underruns":self.underruns,"overruns":self.overruns,
                    "callback_flags":self.callback_flags,"clock_estimated":self.estimated}

    def close(self):
        with self.lock:
            self.closed=True;self.started=False;self.chunks.clear();self.spans.clear();self.frames=0

def resolve_devices(audio,p,input_name):
    api=audio.get_host_api_info_by_type(p.paWASAPI)
    out=audio.get_device_info_by_index(api["defaultOutputDevice"])
    candidates=[d for d in audio.get_device_info_generator()
                if d["hostApi"]==api["index"] and not d.get("isLoopbackDevice",False)
                and d["maxInputChannels"]>=2 and input_name.casefold() in d["name"].casefold()]
    if len(candidates)!=1:raise RuntimeError("VB-CABLE 입력 장치 유일 식별 실패: python -m pyaudiowpatch")
    src=candidates[0]
    if "cable output" not in src["name"].casefold() or "cable" in out["name"].casefold() or out.get("isLoopbackDevice",False) or out["maxOutputChannels"]<2:
        raise RuntimeError("CABLE Output 녹음 장치와 실제 기본 스피커를 확인하세요")
    return src,out

@contextmanager
def open_capture(audio,p,cfg,hop,owner):
    """Default route unchanged. Buffered route explicitly uses a cable input
    and the physical default speaker. Never route back to the cable."""
    if not owner.buffered:
        d=audio.get_default_wasapi_loopback()
        rate=int(d["defaultSampleRate"]);channels=int(d["maxInputChannels"])
        with audio.open(format=p.paInt16,channels=channels,rate=rate,input=True,input_device_index=d["index"],frames_per_buffer=hop) as stream:
            yield stream,d,rate,channels,None
        return
    src,out=resolve_devices(audio,p,str(cfg.get("buffer_input_name","CABLE Output")))
    rate=int(cfg.get("buffer_sample_rate",48000));channels=2
    delay=DelayBuffer(rate,owner.delay_ms,channels)
    with ExitStack() as stack:
        stack.callback(delay.close)
        sink=stack.enter_context(audio.open(format=p.paInt16,channels=channels,rate=rate,output=True,
                output_device_index=out["index"],frames_per_buffer=hop,stream_callback=delay.callback(p.paContinue),start=False))
        try:delay.fallback_latency=max(0.,min(.5,float(sink.get_output_latency())))
        except (ValueError,OSError,AttributeError):pass
        stream=stack.enter_context(audio.open(format=p.paInt16,channels=channels,rate=rate,input=True,input_device_index=src["index"],frames_per_buffer=hop))
        owner.route=delay;owner.speaker=out["name"]
        sink.start_stream()
        try:yield stream,src,rate,channels,delay
        finally:
            delay.close()
            owner.route=None
