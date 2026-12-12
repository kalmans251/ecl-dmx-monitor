"""Causal pretrained Beat This! Live inference on live PCM, independent of FFT.
No model/checkpoint means no AI events. No audio is written to disk.
"""
from collections import deque
from pathlib import Path, PurePosixPath
from statistics import median
import inspect
import math
import threading
import time
import numpy as np

MODEL="Beat This! Live"
BLACK=(0.,0.,0.,0.)
AI_NAMES={201:"AI 비트 스캐너",202:"AI 중앙 확장",203:"AI 수직 커튼",204:"AI 마디 컬러",205:"AI 리듬 펄스",206:"AI 지그재그",207:"AI 하이브리드 EQ",208:"AI 밝기 펄스 (고정 백색)",209:"FFT 세로 EQ + AI 밝기",210:"FFT 가로 EQ + AI 밝기",299:"AI 자동 쇼"}
AI_AUTO=(201,202,203,204,205,206,207,208,209,210)
HYBRID_EQ={209:101,210:107}
HYBRID_FLOOR=.30

def hybrid_brightness(s):
    """A global brightness envelope only; FFT geometry and hue are independent.

    A missing or stale AI signal leaves the spectrum at the dim baseline,
    rather than creating an artificial beat or flashing stale predictions.
    """
    age=s.get('age_ms')
    if not s.get('fresh') or not s.get('count') or age is None or not 0<=age<220:
        return HYBRID_FLOOR
    return HYBRID_FLOOR+(1-HYBRID_FLOOR)*(1-age/220)**1.35

def auto_mode(s):
    bars=s.get("bars",0); count=s.get("count",0)
    return AI_AUTO[((max(0,bars-1)//8) if bars else max(0,count-1)//32)%len(AI_AUTO)]

def beat_color(mode,x,y,s,bands):
    if not s.get("fresh") or not s.get("count") or s.get("age_ms") is None:
        return BLACK
    age=s["age_ms"]/1000
    if not 0<=age<.22: return BLACK
    from colorsys import hsv_to_rgb
    a=(1-age/.22)**.65
    n=s["count"]-1; bar=max(0,s.get("bars",0)-1)
    if mode==299: mode=auto_mode(s)
    if mode==208:
        # All 50 pixels, white channel only. No hue change or spatial motion.
        return 0.,0.,0.,a
    h=(bar*.17+n*.025)%1
    if mode==201:
        p=n%18; on=x==(p if p<10 else 18-p)
    elif mode==202:
        p=n%10; width=p+1 if p<5 else 10-p
        on=min(abs(x-4),abs(x-5))<width; h=.53+bar*.12
    elif mode==203:
        p=n%10; height=p+1 if p<5 else 10-p
        on=4-y<height; h=.67+bar*.11
    elif mode==204:
        on=(x+y+n)%2==0; h=bar*.18
    elif mode==205:
        on=x%2==n%2 and (y<3 or s.get("downbeat")); h=.04+bar*.15
    elif mode==206:
        i=x*5+(y if x%2==0 else 4-y)
        on=(n-i)%50<5; h=n*.045
    elif mode==207:
        level=bands[x] if len(bands)==10 else 0
        on=y<int(max(0.,min(1.,level))*5+.25); h=.38-y*.07
    else: return BLACK
    if not on: return BLACK
    r,g,b=hsv_to_rgb(h%1,.9,a)
    return r,g,b,0.

class NeuralModel:
    """Upstream model and official weights; short rolling causal window."""
    def __init__(self,checkpoint,device,threads):
        import torch
        import soxr
        from beat_this.model.beat_tracker import BeatThis
        from beat_this.preprocessing import LogMelSpect
        self.torch=torch; self.soxr=soxr; self.device=torch.device(device)
        if device=="cpu": torch.set_num_threads(max(1,min(8,int(threads))))
        if device.startswith("cuda") and not torch.cuda.is_available():
            raise RuntimeError("CUDA 사용 불가: CPU 설정 확인")
        if not Path(checkpoint).is_file(): raise FileNotFoundError("models/beat_this_live.ckpt 가중치 필요")
        # The official Lightning checkpoint includes a Linux PosixPath in
        # training metadata. PurePosixPath works on Windows and has no IO.
        # Scope the exact serialized global alias to this load only.
        with torch.serialization.safe_globals([
            (PurePosixPath, "pathlib.PosixPath"),
            (PurePosixPath, "pathlib._local.PosixPath"),
        ]):
            ck=torch.load(str(checkpoint),map_location="cpu",weights_only=True)
        hp=ck["hyper_parameters"]
        if not hp.get("causal_transformer") or not hp.get("causal_convolution"):
            raise ValueError("Beat This! Live causal 체크포인트 필요")
        args={k:v for k,v in hp.items() if k in inspect.signature(BeatThis).parameters}
        # Rolling window is at most 151 frames, within the published 512-frame
        # attention window. Standard causal SDPA avoids compiled FlexAttention
        # dependencies on Windows CPU while preserving the causal mask here.
        window=int(args.get("sw_attention_window_size",0))
        if window and window<160: raise ValueError("지원하지 않는 attention window")
        args["sw_attention_window_size"]=0
        self.model=BeatThis(**args)
        state={k.replace("_orig_mod.","").removeprefix("model."):v for k,v in ck["state_dict"].items()
               if k.replace("_orig_mod.","").startswith("model.")}
        self.model.load_state_dict(state,strict=True)
        self.model.to(self.device).eval()
        self.spect=LogMelSpect(device=self.device)
        self.shift=abs(int(hp.get("label_shift",-1)))
        if self.shift>3: raise ValueError("지원하지 않는 label shift")
    def predict(self,samples,rate):
        signal=self.soxr.resample(samples,rate,22050) if rate!=22050 else samples
        signal=np.asarray(signal,dtype=np.float32)
        with self.torch.inference_mode():
            features=self.spect(self.torch.from_numpy(signal).to(self.device))
            out=self.model(features.unsqueeze(0))
            b=out["beat"][0].sigmoid().cpu().numpy()
            d=out["downbeat"][0].sigmoid().cpu().numpy()
        if len(b)!=len(d) or not np.isfinite(b).all() or not np.isfinite(d).all(): raise RuntimeError("AI activation 오류")
        return b,d

def recent_peaks(b,d,threshold,shift=1):
    """Use actual neural activations; ignore end padding and deduplicate local peaks."""
    n=min(len(b),len(d)); out=[]
    # Last two log-mel frames may include padded future samples.
    for i in range(max(1,n-15),n-3):
        if b[i]>=threshold and b[i]>b[i-1] and b[i]>=b[i+1]:
            out.append((i+shift,float(b[i]),float(d[i]),bool(d[i]>=.55)))
    return out

def stable_period(intervals):
    """Predict only with a consistent run of confirmed neural beat intervals."""
    if len(intervals)<3: return None
    recent=list(intervals)[-4:]
    period=median(recent)
    if not .25<=period<=1.2: return None
    if any(abs(gap-period)>max(.035,period*.10) for gap in recent): return None
    return period

def render_timing(count,confirmed_at,visual_at,period,now,lead_ms):
    """One-beat lookahead, never free-running. All times are monotonic."""
    if not count or not confirmed_at or not visual_at: return count,None,False
    if period is not None:
        # Positive lead emits the DMX pulse before the estimated audible beat.
        next_at=confirmed_at+period-lead_ms/1000
        if now>=next_at:
            return count+1,round((now-next_at)*1000,1),True
    return count,round((now-visual_at)*1000,1),False

def auto_lead_ms(frame_ms=1000/30, capture_ms=0., device_ms=20.):
    """Software estimate, not a measurement of audible sound or physical LED."""
    frame=max(15.,min(80.,float(frame_ms)))
    capture=max(0.,min(40.,float(capture_ms)))
    device=max(0.,min(80.,float(device_ms)))
    return int(round(max(0.,min(150.,frame/2+capture+device))))

def phase_correct(observed, expected, period):
    if expected is None or period is None: return observed, False
    error=observed-expected
    if abs(error)>max(.045,period*.12): return observed, False
    return expected+.65*error, True

def scheduled_timing(count, visual_at, next_at, now):
    if not count or not visual_at: return count,None,False
    if next_at is not None and now>=next_at:
        return count+1,round((now-next_at)*1000,1),True
    return count,round((now-visual_at)*1000,1),False

class BeatTracker:
    def __init__(self,cfg=None,factory=None):
        cfg=cfg or {}
        self.enabled=bool(cfg.get("beat_ai_enabled",True))
        self.device=cfg.get("beat_ai_device","cpu")
        self.checkpoint=Path(cfg.get("beat_ai_checkpoint","models/beat_this_live.ckpt"))
        self.threads=int(cfg.get("beat_ai_threads",2)); self.threshold=float(cfg.get("beat_ai_threshold",.65))
        self.predict_enabled=bool(cfg.get("beat_ai_predict",True)); self.lead_ms=int(cfg.get("beat_ai_lead_ms",40))
        self.auto_sync=bool(cfg.get("beat_ai_auto_sync",True))
        self.device_delay_ms=float(cfg.get("beat_ai_device_delay_ms",20))
        if not math.isfinite(self.device_delay_ms) or not 0<=self.device_delay_ms<=80: raise ValueError("beat_ai_device_delay_ms 0~80")
        self.frame_ms=1000/30; self.capture_ms=0.
        self.phase_at=0.; self.next_at=None; self.next_expected=None; self.next_period=None
        self.scheduled_lead=None; self.phase_error_ms=None
        if not -100<=self.lead_ms<=150: raise ValueError("beat_ai_lead_ms -100~150")
        if not .5<=self.threshold<=.95: raise ValueError("beat_ai_threshold 0.5~0.95")
        self.factory=factory or NeuralModel
        self.memory=None
        self.memory_support=0
        self.lock=threading.Lock(); self.stop=threading.Event(); self.parts=deque()
        self.rate=0; self.size=0; self.total=0; self.generation=0
        self.end_at=0.; self.last_loud=0.; self.last_infer=0.; self.last_event=0.; self.last_source=None; self.confirmed_at=0.
        self.count=0; self.bars=0; self.beat_in_bar=None; self.downbeat=False
        self.intervals=deque(maxlen=8); self.bpm=None; self.infer_ms=None; self.lag_ms=None
        self.beat_probability=0.; self.downbeat_probability=0.
        self.status="loading" if self.enabled else "disabled"; self.error=""
    def _reset(self):
        self.parts.clear(); self.size=self.total=0; self.generation+=1
        self.phase_at=0.; self.next_at=self.next_expected=self.next_period=self.scheduled_lead=None; self.phase_error_ms=None
        self.last_loud=self.last_infer=self.last_event=0.; self.last_source=None; self.confirmed_at=0.
        self.count=self.bars=0; self.beat_in_bar=None; self.downbeat=False
        self.intervals.clear(); self.bpm=None; self.beat_probability=self.downbeat_probability=0.; self.lag_ms=None
        self.memory_support=0
    def invalidate(self):
        with self.lock: self._reset(); self.end_at=0.
    def push(self,samples,rate,at=None):
        if not self.enabled or self.stop.is_set(): return
        at=time.monotonic() if at is None else at
        x=np.asarray(samples,dtype=np.float32).reshape(-1)
        if not len(x) or rate<8000: return
        loud=float(np.sqrt(np.mean(x*x)))>=.00035
        with self.lock:
            if rate!=self.rate or (self.end_at and at-self.end_at>.5) or (loud and self.last_loud and at-self.last_loud>.5):
                self._reset(); self.rate=rate
            self.end_at=at
            if loud: self.last_loud=at
            start=self.total; generation=self.generation
            self.parts.append(x.copy()); self.total+=len(x); self.size+=len(x)
            while len(self.parts)>1 and self.size-len(self.parts[0])>=3*rate:
                self.size-=len(self.parts.popleft())
        if self.memory is not None:self.memory.audio(x,rate,generation,start)
        return generation,start
    def snapshot(self):
        with self.lock:
            now=time.monotonic()
            if not self.rate or self.size<self.rate*1.2 or now-self.end_at>.35 or now-self.last_loud>.25: return None
            hop=max(1,round(self.rate/50)); end=self.total//hop*hop
            raw=np.concatenate(tuple(self.parts)); trim=self.total-end
            if trim: raw=raw[:-trim]
            n=min(len(raw)//hop,150)*hop
            if n<60*hop: return None
            return raw[-n:],self.rate,self.generation,end,self.end_at-trim/self.rate
    def effective_lead(self):
        return auto_lead_ms(self.frame_ms,self.capture_ms,self.device_delay_ms) if self.auto_sync else self.lead_ms

    def report_frame(self,interval):
        if .005<=interval<=.2:
            with self.lock: self.frame_ms=.95*self.frame_ms+.05*interval*1000

    def report_capture(self,latency):
        # PortAudio-reported input latency is a bounded proxy for the loopback
        # path, not a calibrated speaker-to-light measurement.
        if math.isfinite(latency) and 0<=latency<=.5:
            with self.lock: self.capture_ms=min(40.,latency*1000)

    def _schedule(self):
        period=stable_period(self.intervals) if self.predict_enabled else None
        self.memory_support=0
        if period is not None and self.memory is not None and self.last_source is not None and self.beat_probability>=.75:
            hint=self.memory.period_hint(self.generation,self.last_source,period)
            if hint is not None:period,self.memory_support=hint
        if period is None or not self.phase_at:
            self.next_at=self.next_expected=self.next_period=self.scheduled_lead=None
            return
        self.next_period=period
        self.scheduled_lead=self.effective_lead()
        self.next_expected=self.phase_at+period
        self.next_at=self.next_expected-self.scheduled_lead/1000

    def timing_settings(self,lead_ms=None,predict=None,auto=None):
        with self.lock:
            if lead_ms is not None: self.lead_ms=lead_ms
            if predict is not None: self.predict_enabled=predict
            if auto is not None: self.auto_sync=auto
            # Do not move an already emitted prediction to a new time.
            if not self.predict_enabled:
                self.next_at=self.next_expected=self.next_period=self.scheduled_lead=None
            elif self.next_at is None or self.next_at>time.monotonic():
                self._schedule()

    def get(self,now=None,visual=False):
        now=time.monotonic() if now is None else now
        with self.lock:
            fresh=self.enabled and self.status=="ready" and now-self.last_infer<.65 and now-self.end_at<.35 and now-self.last_loud<.25
            next_at=self.next_at if self.predict_enabled and fresh else None
            count,age,predicted=scheduled_timing(self.count,self.last_event,next_at,now) if fresh else (0,None,False)
            return {"model":MODEL,"device":self.device,"status":self.status,"error":self.error,"fresh":fresh,
                    "bpm":self.bpm if fresh else None,"count":count if visual else self.count if fresh else 0,"bars":self.bars if fresh else 0,
                    "beat_in_bar":self.beat_in_bar if fresh else None,"downbeat":self.downbeat if fresh and not (visual and predicted) else False,
                    "age_ms":age if visual else round((now-self.last_event)*1000,1) if fresh and self.last_event else None,
                    "beat_probability":round(self.beat_probability,3) if fresh else 0.,
                    "downbeat_probability":round(self.downbeat_probability,3) if fresh else 0.,
                    "infer_ms":self.infer_ms,"lag_ms":self.lag_ms,"lead_ms":self.lead_ms,"predict_enabled":self.predict_enabled,
                    "auto_sync":self.auto_sync,"effective_lead_ms":self.scheduled_lead if next_at is not None else self.effective_lead(),
                    "phase_error_ms":self.phase_error_ms if fresh else None,
                    "prediction_locked":next_at is not None,"visual_predicted":predicted,"visual_age_ms":age,
                    "visual_count":count,"confirmed_age_ms":round((now-self.confirmed_at)*1000,1) if fresh and self.confirmed_at else None,"memory_support":self.memory_support if fresh and next_at is not None else 0}
    def accept(self,peaks,rate,generation,end,end_at,length,now,elapsed):
        with self.lock:
            if generation!=self.generation or now-self.last_loud>.25 or now-self.end_at>.35: return
            self.infer_ms=round(elapsed*1000,1)
            if elapsed>.35 or now-end_at>.40:
                self.last_infer=0.; self.status="slow"; self.error="AI 처리 지연: 오래된 박자 폐기"; return
            self.last_infer=now; self.status="ready"; self.error=""
            for frame,b,d,down in peaks:
                source=(end-length)/rate+frame/50
                event_at=end_at-(end/rate-source)
                lag=now-event_at
                if not 0<=lag<=.30 or (self.last_source is not None and source-self.last_source<.23): continue
                previous_period=self.next_period if self.predict_enabled else None
                scheduled=self.next_at if self.predict_enabled else None
                expected=self.next_expected if self.predict_enabled else None
                phase,matched=phase_correct(event_at,expected,previous_period)
                self.phase_error_ms=round((event_at-expected)*1000,1) if expected is not None else None
                if self.last_source is not None:
                    gap=source-self.last_source
                    if .25<=gap<=1.5:
                        self.intervals.append(gap)
                        if len(self.intervals)>=3: self.bpm=round(60/median(self.intervals),1)
                    else: self.intervals.clear(); self.bpm=None
                # If the forecast matches the observed beat, keep its original
                # pulse origin, rather than re-triggering a second late flash.
                self.last_source=source; self.confirmed_at=event_at; self.phase_at=phase
                # Keep the predicted pulse origin when confirmed. If tempo
                # changed, do not emit a second flash within the same pulse.
                already_lit=scheduled is not None and 0<=now-scheduled<.22
                self.last_event=scheduled if scheduled is not None and (matched or already_lit) else now
                self.count+=1
                self.beat_probability=b; self.downbeat_probability=d
                if self.memory is not None:self.memory.beat(generation,source,b,down)
                self._schedule()
                self.downbeat=down; self.lag_ms=round(lag*1000,1)
                if down: self.bars+=1; self.beat_in_bar=1
                elif self.beat_in_bar is not None: self.beat_in_bar+=1
    def run(self):
        if not self.enabled: return
        try:
            model=self.factory(self.checkpoint,self.device,self.threads)
        except Exception as e:
            with self.lock: self.status="unavailable"; self.error=str(e)[:240]
            return
        with self.lock: self.status="waiting"; self.error=""
        last_key=None
        while not self.stop.is_set():
            snap=self.snapshot()
            if snap is None:
                self.stop.wait(.04); continue
            samples,rate,generation,end,end_at=snap
            key=(generation,end)
            if key==last_key: self.stop.wait(.025); continue
            last_key=key; start=time.monotonic()
            try:
                b,d=model.predict(samples,rate)
                now=time.monotonic()
                self.accept(recent_peaks(b,d,self.threshold,model.shift),rate,generation,end,end_at,len(samples),now,now-start)
            except Exception as e:
                with self.lock: self.status="error"; self.error=str(e)[:240]; self.last_infer=0.
                self.stop.wait(.5)
            # Target 25 inference updates/s without adding a fixed 60ms delay.
            self.stop.wait(max(.005,.04-(time.monotonic()-start)))

if __name__=="__main__":
    # Installation smoke test: real weights and actual neural forward pass.
    import argparse
    p=argparse.ArgumentParser(); p.add_argument("--checkpoint",default="models/beat_this_live.ckpt"); p.add_argument("--device",default="cpu"); args=p.parse_args()
    model=NeuralModel(args.checkpoint,args.device,2)
    t=time.monotonic(); b,d=model.predict(np.zeros(44100,dtype=np.float32),22050)
    print(f"{MODEL}: real checkpoint loaded; {len(b)} frames; {(time.monotonic()-t)*1000:.1f} ms")
