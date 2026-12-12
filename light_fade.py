"""Global sleep brightness envelope, sampled at the existing DMX frame rate."""

class LightFade:
    def __init__(self):
        self.origin=1.
        self.target=1.
        self.started=0.
        self.duration=0.

    def sample(self,now):
        if self.duration<=0:return self.target
        t=max(0.,min(1.,(now-self.started)/self.duration))
        return self.origin+(self.target-self.origin)*t*t*(3.-2.*t)

    def request(self,sleep,fade_out,fade_in,now):
        target=0. if sleep else 1.
        if target==self.target:return
        # Reverse from the exact current level; do not restart each control tick.
        self.origin=self.sample(now)
        self.target=target
        self.started=now
        self.duration=max(0.,float(fade_out if sleep else fade_in))*abs(target-self.origin)

    def phase(self,now):
        if self.duration>0 and now<self.started+self.duration:
            return "fading_out" if self.target==0. else "fading_in"
        return "sleep" if self.target==0. else "active"
