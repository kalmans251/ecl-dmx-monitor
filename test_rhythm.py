import unittest
import numpy as np
from rhythm import OnsetDetector,rhythm_color,classify_phase,HOP

class RhythmTests(unittest.TestCase):
    def test_silent(self):
        d=OnsetDetector()
        for i in range(100):d.feed(np.zeros(HOP),48000,i*HOP/48000)
        self.assertEqual(d.get(99*HOP/48000)["group_counts"],[0,0,0])
    def test_repeated_bass(self):
        rate=48000
        t=np.arange(rate*2)/rate
        x=np.zeros_like(t)
        for hit in (.3,.48,.66,.84,1.02,1.2):
            dt=t-hit
            mask=(dt>=0)&(dt<.08)
            x[mask]+=.25*np.sin(2*np.pi*85*dt[mask])*np.exp(-dt[mask]*28)
        d=OnsetDetector()
        for i in range(0,len(x)-HOP+1,HOP):
            d.feed(x[i:i+HOP],rate,(i+HOP)/rate)
        self.assertGreaterEqual(d.get(len(x)/rate)["group_counts"][0],4)
    def test_modes(self):
        o={"pulse":[.8,.4,.2],"learned":[.6,.4,.2]}
        self.assertEqual(rhythm_color(212,0,0,{},o,(0,0,0,0)),(0,0,0,.8))
        self.assertEqual(rhythm_color(211,0,0,{},{"pulse":[0,0,0]},(0,0,0,0)),(0,0,0,0))
        self.assertGreater(rhythm_color(214,0,0,{},o,(0,0,0,0))[3],rhythm_color(215,0,0,{},o,(0,0,0,0))[3])
    def test_late_neural_duplicate(self):
        beat={"fresh":True,"age_ms":0,"confirmed_age_ms":120,"visual_predicted":False}
        onset={"pulse":[0,0,0],"ages_ms":[105,None,None]}
        self.assertEqual(rhythm_color(211,0,0,beat,onset,(0,0,0,0)),(0,0,0,0))
    def test_phase_unlocked(self):
        self.assertEqual(classify_phase({"fresh":True,"bpm":120},{"ages_ms":[0]}),"ONSET")
if __name__=="__main__":unittest.main()
