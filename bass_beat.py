"""Separate causal 35–180 Hz analysis; never filter the playback or AI input."""
import math
import threading
import time
import numpy as np

MODE=211
HOP=512
LOW_HZ=35
HIGH_HZ=180

class BassDetector:
    def __init__(self):
        self.lock=threading.Lock();self.count=0;self.sensitivity=1.
        self.reset()

    def reset(self):
        with self.lock:
            self.rate=0;self.sos=None;self.zi=None;self.filter=None
            self.power=0.;self.wide_power=0.;self.fast=0.;self.slow=0.;self.peak=0.;self.valley=0.
            self.armed=True;self.last_hit=None;self.strength=0.;self.updated=None
            self.started=None;self.error='저음 분석 대기'

    def set_sensitivity(self,value):
        with self.lock:self.sensitivity=float(value)

    def feed(self,samples,rate,at=None):
        at=time.monotonic() if at is None else at
        x=np.asarray(samples,dtype=np.float32).reshape(-1)
        if not len(x) or rate<1000:return
        with self.lock:
            if self.rate!=rate:
                self.rate=rate
                try:
                    from scipy.signal import butter,sosfilt
                    self.sos=butter(4,[LOW_HZ,HIGH_HZ],btype='bandpass',fs=rate,output='sos')
                    self.zi=np.zeros((len(self.sos),2));self.filter=sosfilt;self.error=''
                except Exception as e:
                    self.filter=None;self.error='저음 필터 초기화 실패: '+str(e)[:120]
            if self.filter is None:return
            if self.updated is not None and at-self.updated>.25:
                self.zi.fill(0);self.power=self.wide_power=self.fast=self.slow=self.peak=self.valley=0.
                self.armed=True;self.last_hit=None;self.strength=0.;self.started=None
            for start in range(0,len(x),HOP):
                chunk=x[start:start+HOP]
                stamp=at-(len(x)-start-len(chunk))/rate;dt=len(chunk)/rate
                y,self.zi=self.filter(self.sos,chunk,zi=self.zi)
                power=float(np.mean(y*y));previous=self.fast
                self.power+=(1-math.exp(-dt/.018))*(power-self.power)
                self.wide_power+=(1-math.exp(-dt/.035))*(float(np.mean(chunk*chunk))-self.wide_power)
                self.fast=math.sqrt(max(0.,self.power));f=self.fast
                # Slow baseline and valley reject sustained bass and ringing.
                baseline=self.slow
                self.slow+=(1-math.exp(-dt/.28))*(f-self.slow)
                self.valley=min(f,self.valley+dt*.015)
                if self.started is None:self.started=stamp
                if f<max(.002,self.peak*.48) or (f<baseline*1.06 and f<self.peak*.80):self.armed=True
                age=stamp-self.last_hit if self.last_hit is not None else 1e6
                threshold=max(.004,baseline*1.55,self.valley*1.55+.001)/self.sensitivity
                rise=f-previous
                if self.armed and age>=.16 and stamp-self.started>=.10 and f>=threshold and f>=.18*math.sqrt(max(0.,self.wide_power)) and rise>=max(.0007,f*.065):
                    self.last_hit=stamp;self.armed=False;self.peak=f;self.valley=f
                    self.strength=min(1.,.50+.28*min(1.,rise/max(.001,f)*3)+.22*min(1.,f/.045))
                    self.count+=1
                elif not self.armed:self.peak=max(self.peak,f)
            self.updated=at;self.error=''

    def get(self,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            fresh=self.updated is not None and 0<=now-self.updated<.35 and not self.error
            age=now-self.last_hit if fresh and self.last_hit is not None else None
            return {'fresh':fresh,'age_ms':round(age*1000,1) if age is not None and age>=0 else None,
                    'strength':round(self.strength,3) if fresh else 0.,'rms':round(self.fast,5) if fresh else 0.,
                    'count':self.count,'sensitivity':self.sensitivity,'error':self.error}

def bass_pulse(beat,bass):
    """Preserve 207's main envelope, allow only a strong observed half-beat."""
    age=beat.get('age_ms')
    main=(1-age/220)**.65 if beat.get('fresh') and beat.get('count') and age is not None and 0<=age<220 else 0.
    bpm=beat.get('bpm');confirmed=beat.get('confirmed_age_ms');hit=bass.get('age_ms')
    if not (beat.get('fresh') and beat.get('prediction_locked') and bass.get('fresh')):return main,False
    if not bpm or not 55<=bpm<=170 or confirmed is None or hit is None or not 0<=hit<100 or bass.get('strength',0)<.65:return main,False
    period=60000/bpm
    # Evaluate the detected event's source phase, not the current frame phase.
    phase=((confirmed-hit)/period)%1
    if abs(phase-.5)*period>45:return main,False
    extra=.65*bass['strength']*(1-hit/100)**.65
    return max(main,extra),extra>main
