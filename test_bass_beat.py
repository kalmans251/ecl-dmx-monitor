import unittest
import numpy as np
from bass_beat import BassDetector,bass_pulse

def synthetic(kind):
    rate=48000;t=np.arange(rate*3)/rate;x=np.zeros_like(t)
    if kind in ('hits','high','mixed'):
        for hit in (.3,.55,.8,1.05,1.3,1.55):
            dt=t-hit;m=(dt>=0)&(dt<.13)
            x[m]+=.28*np.sin(2*np.pi*(1000 if kind=='high' else 80)*dt[m])*np.exp(-dt[m]*25)
        if kind=='mixed':x+=.16*np.sin(2*np.pi*1000*t)
    elif kind=='sustain':
        m=t>=.3;x[m]=.25*np.sin(2*np.pi*55*t[m])
    d=BassDetector()
    for i in range(0,len(x)-1023,1024):
        now=(i+1024)/rate;d.feed(x[i:i+1024],rate,now)
    return d.get(now)['count']

class BassTests(unittest.TestCase):
    def test_synthetic(self):
        for kind,expected in [('hits',6),('mixed',6),('high',0),('sustain',1),('silence',0)]:
            self.assertEqual(synthetic(kind),expected,kind)
    def test_halfbeat_gate(self):
        b={'fresh':True,'count':1,'age_ms':250,'bpm':120,'confirmed_age_ms':250,'prediction_locked':True}
        s={'fresh':True,'strength':1.,'age_ms':0}
        self.assertEqual(bass_pulse(b,s),(.65,True))
        self.assertEqual(bass_pulse({**b,'confirmed_age_ms':125},s),(0.,False))
        self.assertEqual(bass_pulse({**b,'prediction_locked':False},s),(0.,False))
        self.assertEqual(bass_pulse({**b,'age_ms':0,'confirmed_age_ms':0},s),(1.,False))
        self.assertEqual(bass_pulse(b,{**s,'strength':.5}),(0.,False))
if __name__=='__main__':unittest.main()
