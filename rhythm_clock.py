"""Bounded beat entrainment: local phase/tempo, not a second neural model."""
from collections import deque
from statistics import median
import math

MODE=221
NAME="Human Groove · 내부 리듬 동조"

class RhythmClock:
    def __init__(self):
        self.reset()
    def reset(self):
        self.anchor=None;self.last=None;self.period=None;self.gaps=deque(maxlen=5)
        self.index=0;self.last_loud=None;self.locked=False
    def observe(self,beat,now,loud):
        if loud:self.last_loud=now
        if self.last_loud is None or now-self.last_loud>.45:
            self.reset();return
        age=beat.get("confirmed_age_ms")
        if not beat.get("fresh") or age is None or not math.isfinite(age) or not 0<=age<=700:return
        stamp=now-age/1000
        if self.last is not None and stamp-self.last<.18:return
        if self.last is None:
            self.anchor=self.last=stamp;return
        gap=stamp-self.last;self.last=stamp
        if not .25<=gap<=1.25:
            self.anchor=stamp;self.gaps.clear();self.period=None;self.locked=False;self.index=0;return
        if self.period is not None and abs(gap-self.period)>max(.085,self.period*.17):
            self.anchor=stamp;self.gaps.clear();self.period=None;self.locked=False;self.index=0
        self.gaps.append(gap)
        candidate=median(self.gaps)
        stable=len(self.gaps)>=3 and max(abs(g-candidate) for g in self.gaps)<=max(.035,candidate*.10)
        if not stable:
            self.anchor=stamp;self.locked=False;return
        if self.period is None or not self.locked:
            self.anchor=stamp;self.period=candidate;self.index=0
        else:
            expected=self.anchor+self.period
            error=stamp-expected
            self.anchor=expected+max(-.035,min(.035,error*.55))
            self.period=.82*self.period+.18*candidate
            self.index+=1
        self.locked=True
    def sample(self,source,loud):
        if not loud or not self.locked or self.anchor is None or self.period is None:return {"locked":False}
        age=source-self.last
        if age>min(1.2,2*self.period) or age<-1.2:return {"locked":False}
        phase=(source-self.anchor)/self.period
        return {"locked":True,"bpm":round(60/self.period,1),"phase":phase%1,
                "index":self.index+math.floor(phase),"holdover":age>self.period*1.25}

def human_color(x,y,clock,fast_color,level):
    """Continuous low-level spatial swaying, overlaid with real fast attacks.
    No synthesized full-field flashes. Silence and unlocked clock fail quiet."""
    if not clock.get("locked") or level<.04:return fast_color
    phase=clock["phase"]
    # Shift the center smoothly once per beat; alternate direction per beat.
    center=4.5+2.4*math.sin(math.pi*(phase-.5))*(1 if clock["index"]%2==0 else -1)
    mask=max(0.,1-abs(x-center)/2.6)*(1. if y<3 else .40)
    sway=(.035+.13*(.5+.5*math.cos(2*math.pi*phase)))*mask*min(1.,level*2)
    if clock.get("holdover"):sway*=.55
    r,g,b,w=fast_color
    return max(r,sway*.18),max(g,sway*.75),max(b,sway),w
