"""Fast causal accent detection and spatial groove renderer (no free-running strobe)."""
import math
import threading
import time
import numpy as np

HOP=256
NAMES={216:"Ultra Fast Bass · 베이스 이동",217:"Syncopation · 엇박 강조",218:"Drum Reactive · 연속 타격",219:"Rhythm Performance · 공간 연출",220:"Adaptive Rhythm AI · GROOVE"}
GROOVE_MODES=frozenset(NAMES)
GAPS=(.055,.045,.045)
LENGTHS=(.105,.080,.065)
BLACK=(0.,0.,0.,0.)

def envelope(age,length,hold=.025):
    if age is None or not 0<=age<length:return 0.
    if age<=hold:return 1.
    return ((length-age)/(length-hold))**1.45

def classify_attack(beat,age):
    """Use original confirmed beat time; do not invent attacks on the grid."""
    bpm=beat.get("bpm");confirmed=beat.get("confirmed_age_ms")
    if not beat.get("fresh") or not beat.get("prediction_locked") or not bpm or confirmed is None or age is None:return "FREE"
    period=60./bpm
    phase=((confirmed/1000-age)/period)%1
    distance=min(phase,1-phase)*period
    if distance<=.045:return "BEAT"
    if abs(phase-.5)*period<=.045:return "HALF"
    return "OFFBEAT"

class FastGroove:
    def __init__(self):
        self.lock=threading.Lock()
        self.sensitivity=1.
        self.counts=[0]*3
        self.memory_hits=0
        self.reset()

    def reset(self,rate=0):
        with self.lock:
            self.rate=rate;self.epoch=None;self.last_input=None;self.updated=-1e9
            self.buf=np.zeros(2048,dtype=np.float32);self.filled=0
            self.prev=None;self.floor=np.full(3,.025);self.dev=np.full(3,.015)
            self.armed=[True]*3;self.valley=np.zeros(3)
            self.events=[None]*3;self.amp=np.zeros(3);self.learned=np.zeros(3)
            if rate:
                self.windows={n:np.hanning(n) for n in (1024,2048)}
                self.masks=[]
                for n,lo,hi in ((2048,25,200),(1024,200,4000),(1024,4000,16000)):
                    freq=np.fft.rfftfreq(n,1/rate)
                    self.masks.append((n,(freq>=lo)&(freq<hi)))

    def set_sensitivity(self,value):
        if not .5<=value<=2.:raise ValueError("groove sensitivity")
        with self.lock:self.sensitivity=float(value)

    def feed(self,x,rate,at=None,alignment=None,memory=None):
        at=time.monotonic() if at is None else float(at)
        x=np.asarray(x,dtype=np.float32).reshape(-1)
        if not len(x) or rate<8000:return
        epoch=alignment[0] if alignment is not None else None
        if rate!=self.rate or epoch!=self.epoch or (self.last_input is not None and at-self.last_input>.25):
            self.reset(rate)
        self.epoch=epoch;self.last_input=at
        k=len(x)
        if k>=2048:self.buf[:]=x[-2048:]
        else:self.buf[:-k]=self.buf[k:];self.buf[-k:]=x
        self.filled=min(2048,self.filled+k)
        if self.filled<2048:return
        spec={}
        for n in (1024,2048):
            z=self.buf[-n:]
            spec[n]=np.abs(np.fft.rfft((z-z.mean())*self.windows[n]))*4/n
        bands=[spec[n][mask] for n,mask in self.masks]
        levels=np.array([float(np.linalg.norm(v)) for v in bands])
        features=[np.log1p(v*160.) for v in bands]
        if self.prev is None:
            self.prev=(features,levels);self.valley=levels.copy();return
        prev,old=self.prev;self.prev=(features,levels)
        flux=[]
        for i,(a,b) in enumerate(zip(features,prev)):
            if not len(a):flux.append(0.);continue
            # Frequency-neighbour maximum reduces flux from small pitch shifts.
            # For sparse low bins use unfiltered growth to retain bass attacks.
            ref=b if i==0 else np.maximum(np.maximum(b,np.r_[b[0],b[:-1]]),np.r_[b[1:],b[-1]])
            positive=np.maximum(a-ref,0.)
            flux.append(float(np.sqrt(np.mean(positive*positive))))
        rise=np.maximum(0.,np.log((levels+.001)/(old+.001)))
        scores=2.2*np.asarray(flux)+rise
        events=[]
        with self.lock:
            self.updated=at
            sensitivity=self.sensitivity
            for i,score in enumerate(scores):
                # Slowly adapt background; cap transient influence on baseline.
                threshold=max(.105,self.floor[i]+3.0*max(.018,self.dev[i]))/sensitivity
                sample=min(float(score),self.floor[i]+.15)
                delta=sample-self.floor[i]
                self.floor[i]+=.025*delta
                self.dev[i]+=.025*(abs(delta)-self.dev[i])
                self.valley[i]=min(levels[i],self.valley[i]*1.025+.00002)
                if score<threshold*.48 or levels[i]<.0018:self.armed[i]=True
                last=self.events[i]
                elapsed=at-last if last is not None else 1e6
                # Permit a new strong rise after a local energy valley even if
                # the previous tail has not completely disappeared.
                restrike=elapsed>=GAPS[i] and levels[i]>self.valley[i]*1.45+.001 and rise[i]>.10
                if elapsed<GAPS[i] or not (self.armed[i] or restrike):continue
                if score<threshold or levels[i]<.002 or (rise[i]<.028 and flux[i]<.12):continue
                amp=float(np.clip(.30+.20*math.log1p(score/threshold)+.30*min(1.,levels[i]/.08),.30,1.))
                self.armed[i]=False;self.valley[i]=levels[i]
                events.append((i,amp))
        pos=(alignment[1]+k)/rate if alignment is not None else None
        for i,amp in events:
            learned=amp;support=0
            if memory is not None and pos is not None:
                try:
                    # Separate fast-detector groups from legacy 512-hop data.
                    hint=memory.onset_hint(epoch,pos,i+3,amp)
                    if hint is not None:learned,support=hint
                    memory.onset(epoch,pos,i+3,amp)
                except Exception:pass
            with self.lock:
                self.events[i]=at;self.amp[i]=amp;self.learned[i]=learned;self.counts[i]+=1
                if support:self.memory_hits+=1

    def get(self,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            fresh=0<=now-self.updated<.25
            ages=[now-t if fresh and t is not None and now>=t else None for t in self.events]
            return {"fresh":fresh,"ages":ages,"strength":self.amp.tolist() if fresh else [0.]*3,
                    "learned":self.learned.tolist() if fresh else [0.]*3,"counts":self.counts[:],
                    "memory_hits":self.memory_hits,"hop":HOP}

def groove_color(mode,x,y,beat,fast,eq):
    if not fast.get("fresh"):return BLACK
    ages=fast.get("ages",[None]*3);counts=fast.get("counts",[0]*3)
    amp=fast.get("learned" if mode==220 else "strength",[0.]*3)
    low,mid,high=[a*envelope(t,length) for a,t,length in zip(amp,ages,LENGTHS)]
    phase=classify_attack(beat,ages[0])
    # Only a detected low attack launches this motion. Strong beats expand
    # from center; offbeat hits change sides, leaving visible dark separation.
    d=abs(x-4.5)
    center=4.5
    if mode==217 or phase in ("HALF","OFFBEAT"):
        center=2. if counts[0]%2 else 7.
    progress=min(1.,max(0.,(ages[0] or 0.)/.075))
    radius=1.0+progress*2.6
    low_mask=max(0.,1-abs(x-center)/(radius+.65))
    low_mask*=1. if y<3 else .35
    if mode==216:
        return (0.,low*.25*low_mask,low*.65*low_mask,low*.55*low_mask)
    # Mid attacks are alternating short sweeps, high attacks are top accents.
    mid_col=(counts[1]*3)%10
    mid_mask=max(0.,1-abs(x-mid_col)/2.4)*(1. if 1<=y<=3 else .25)
    high_col=(counts[2]*7)%10
    high_mask=max(0.,1-abs(x-high_col)/1.8)*(1. if y>=3 else 0.)
    if mode==217:
        return (mid*.7*mid_mask,low*.75*low_mask,high*.6*high_mask,low*.35*low_mask)
    if mode==218:
        return (mid*.80*mid_mask,low*.72*low_mask,high*.82*high_mask,low*.25*low_mask)
    # Keep a low chromatic FFT bed; never trigger a full-field white strobe.
    base=.10
    if mode==219:base=.06
    # Beat tracker lends emphasis to observed attacks only; no generated flashes.
    boost=1. if phase!="BEAT" else 1.12
    r=max(eq[0]*base,mid*.82*mid_mask,low*.24*low_mask)
    g=max(eq[1]*base,low*.82*low_mask*boost,high*.32*high_mask)
    b=max(eq[2]*base,low*.55*low_mask,mid*.55*mid_mask,high*.9*high_mask)
    w=low*.38*low_mask*boost
    return tuple(min(1.,v) for v in (r,g,b,w))
