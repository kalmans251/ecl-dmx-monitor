"""Causal multi-band transient detector, independent of neural beat tracking.

One 512-sample capture hop; short and long Hann analysis windows. Events
represent spectral attacks, not isolated instruments or invented subdivisions.
"""
from collections import deque
import math
import threading
import time
import numpy as np

HOP=512
BAND_EDGES=(20,60,150,350,2000,6000,20000)
BAND_NAMES=("SUB","KICK","BASS","MID","ATTACK","HIGH")
GROUPS=((0,1,2),(3,4),(5,))
RHYTHM_NAMES={
    211:"AI 정박자 + 세부 타격",
    212:"베이스 펄스 (백색)",
    213:"멀티 주파수 타격",
    214:"AI 정밀 리듬 하이브리드",
    215:"AI 누적 학습 리듬",
}
BLACK=(0.,0.,0.,0.)

class OnsetDetector:
    def __init__(self):
        self.lock=threading.Lock()
        self.sensitivity=1.
        self.rate=0
        self.buf=np.zeros(2048,dtype=np.float32)
        self.filled=0
        self.previous=None
        self.history=[deque(maxlen=80) for _ in BAND_NAMES]
        self.armed=[True]*6
        self.last=[-1e9]*6
        self.group_last=[-1e9]*3
        self.group_strength=[0.]*3
        self.group_learned=[0.]*3
        self.group_counts=[0]*3
        self.counts=[0]*6
        self.strength=[0.]*6
        self.updated=-1e9
        self.memory_hits=0
        self.epoch=None
        self.last_sample_at=None

    def reset(self,rate=0):
        with self.lock:
            self.rate=rate;self.filled=0;self.buf.fill(0);self.previous=None
            self.history=[deque(maxlen=80) for _ in BAND_NAMES]
            self.armed=[True]*6;self.last=[-1e9]*6
            self.group_last=[-1e9]*3;self.group_strength=[0.]*3;self.group_learned=[0.]*3
            self.strength=[0.]*6;self.updated=-1e9
            self.last_sample_at=None;self.epoch=None
            if rate:
                self.windows={n:np.hanning(n) for n in (1024,2048)}
                self.masks=[]
                for i,(lo,hi) in enumerate(zip(BAND_EDGES,BAND_EDGES[1:])):
                    n=2048 if i<3 else 1024
                    freq=np.fft.rfftfreq(n,1/rate)
                    self.masks.append((n,(freq>=lo)&(freq<hi)))

    def set_sensitivity(self,value):
        if type(value) not in (int,float) or not math.isfinite(value) or not .5<=value<=2:raise ValueError("타격 감도 0.5~2.0")
        with self.lock:self.sensitivity=float(value)

    def feed(self,samples,rate,at=None,alignment=None,memory=None):
        at=time.monotonic() if at is None else float(at)
        x=np.asarray(samples,dtype=np.float32).reshape(-1)
        if not len(x) or rate<8000:return
        epoch=alignment[0] if alignment is not None else None
        if rate!=self.rate or (self.last_sample_at is not None and at-self.last_sample_at>.25) or epoch!=self.epoch:
            self.reset(rate)
        self.epoch=epoch;self.last_sample_at=at
        k=len(x)
        if k>=2048:self.buf[:]=x[-2048:]
        else:self.buf[:-k]=self.buf[k:];self.buf[-k:]=x
        self.filled=min(2048,self.filled+k)
        if self.filled<2048:return
        spec={}
        for n in (1024,2048):
            signal=self.buf[-n:]
            spec[n]=np.abs(np.fft.rfft((signal-signal.mean())*self.windows[n]))*4/n
        raw=[spec[n][mask] for n,mask in self.masks]
        level=np.array([float(np.linalg.norm(v)) for v in raw])
        # Log compression limits dependence on playback volume. Positive flux
        # and energy growth both must indicate a new attack.
        features=[np.log1p(v*180.) for v in raw]
        if self.previous is None:
            self.previous=(features,level);return
        prev,old_level=self.previous
        self.previous=(features,level)
        flux=[float(np.mean(np.maximum(a-b,0.))) if len(a) else 0. for a,b in zip(features,prev)]
        growth=np.maximum(0.,np.log((level+.0008)/(old_level+.0008)))
        scores=np.asarray(flux)*2.5+growth
        events=[]
        with self.lock:
            self.updated=at
            for i,score in enumerate(scores):
                hist=self.history[i]
                baseline=float(np.median(hist)) if len(hist)>=6 else .03
                mad=float(np.median(np.abs(np.asarray(hist)-baseline))) if len(hist)>=6 else .015
                threshold=max(.13,baseline+3.5*max(.018,mad))/self.sensitivity
                hist.append(float(score))
                if score<threshold*.55 or level[i]<.0015:self.armed[i]=True
                # Re-arm only after a quiet flux interval. Short refractory is
                # independent of the neural beat tracker's 230 ms limit.
                refractory=.065 if i<3 else .045
                if self.armed[i] and score>=threshold and growth[i]>=.045 and level[i]>=.0025 and at-self.last[i]>=refractory:
                    amp=float(np.clip(.38+.24*math.log1p(score/threshold)+.22*min(1.,level[i]/.06),.35,1.))
                    self.armed[i]=False;self.last[i]=at;self.strength[i]=amp;self.counts[i]+=1
                    events.append((i,amp))
            if not events:return
        # Use the same PCM sample timeline as MusicMemory, not wall clock time.
        # The window is causal; saved locations denote detection times.
        position=(alignment[1]+k)/rate if alignment is not None else None
        for g,indices in enumerate(GROUPS):
            hits=[amp for i,amp in events if i in indices]
            if not hits:continue
            amp=max(hits)
            with self.lock:
                if at-self.group_last[g]<.045:
                    self.group_strength[g]=max(self.group_strength[g],amp)
                    self.group_learned[g]=max(self.group_learned[g],amp)
                    continue
            learned=amp;support=0
            if memory is not None and position is not None:
                try:
                    hint=memory.onset_hint(epoch,position,g,amp)
                    if hint is not None:learned,support=hint
                    memory.onset(epoch,position,g,amp)
                except Exception:pass
            with self.lock:
                self.group_last[g]=at;self.group_strength[g]=amp;self.group_learned[g]=learned
                self.group_counts[g]+=1
                if support:self.memory_hits+=1

    def get(self,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            fresh=0<=now-self.updated<.35
            ages=[max(0.,(now-t)*1000) if fresh and t>-1e8 else None for t in self.group_last]
            # 90 ms envelope allows 8th/16th-note strikes to remain distinct.
            pulse=[s*max(0.,1-a/90.) if a is not None else 0. for s,a in zip(self.group_strength,ages)]
            learned=[s*max(0.,1-a/90.) if a is not None else 0. for s,a in zip(self.group_learned,ages)]
            bands=[s*max(0.,1-(now-t)/.09) if fresh and now>=t else 0. for s,t in zip(self.strength,self.last)]
            return {"fresh":fresh,"pulse":pulse,"learned":learned,"ages_ms":ages,"bands":bands,
                    "counts":self.counts[:],"group_counts":self.group_counts[:],"memory_hits":self.memory_hits,
                    "sensitivity":self.sensitivity}

def classify_phase(beat,onset):
    """Estimate subdivision from confirmed/predicted beat phase only."""
    if not beat.get("fresh") or not beat.get("prediction_locked"):return "ONSET"
    bpm=beat.get("bpm");age=beat.get("confirmed_age_ms")
    ages=[v for v in onset.get("ages_ms",[]) if v is not None and v<90]
    if not bpm or age is None or not ages:return "ONSET"
    period=60000/bpm
    phase=((age-min(ages))/period)%1
    nearest=round(phase*4)%4
    error=abs(((phase-nearest/4+.5)%1)-.5)*period
    if error>min(45.,period*.12):return "OFFBEAT"
    return ("BEAT","1/4 BEAT","HALF BEAT","3/4 BEAT")[nearest]

def rhythm_color(mode,x,y,beat,onset,eq):
    """Pure frame function. Coalesce AI and DSP envelopes by max, never sum."""
    p=onset.get("learned" if mode==215 else "pulse",[0.,0.,0.])
    low,mid,high=p
    age=beat.get("age_ms")
    main=(1-age/105.) if beat.get("fresh") and age is not None and 0<=age<105 else 0.
    # A late confirmed neural beat can refer to an attack which already lit
    # the railing. Compare the source beat time to the observed onset rather
    # than the delayed inference/visual pulse time.
    confirmed=beat.get("confirmed_age_ms")
    if not beat.get("visual_predicted") and confirmed is not None:
        ages=onset.get("ages_ms",())
        if any(v is not None and 0<=v<=260 and abs(v-confirmed)<=65 for v in ages):
            main=0.
    strongest=max(low,mid,high)
    if mode==211:
        return (0.,0.,0.,max(main,strongest*.76))
    if mode==212:
        return (0.,0.,0.,low)
    if mode==213:
        if y<2:return (low,low*.22,0.,0.)
        if y<4:return (0.,mid*.85,mid*.25,0.)
        return (0.,high*.35,high,0.)
    if mode in (214,215):
        # A short global white accent for beat/low attacks and colored
        # FFT geometry for mid/high attacks, with a dim steady baseline.
        white=max(main*.85,low*.82)
        accent=max(low,mid,high)
        rgb=tuple(v*(.16+.64*accent) for v in eq[:3])
        return (*rgb,white)
    return BLACK
