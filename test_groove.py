import unittest
import numpy as np
from groove import FastGroove,HOP,envelope,groove_color,classify_attack

class GrooveTests(unittest.TestCase):
    def test_silence(self):
        d=FastGroove()
        for i in range(200):d.feed(np.zeros(HOP),48000,(i+1)*HOP/48000)
        self.assertEqual(d.get(200*HOP/48000)["counts"],[0,0,0])
    def test_bass_restrikes(self):
        rate=48000;t=np.arange(rate*2)/rate;x=np.zeros_like(t)
        for hit in (.3,.48,.60,.72,.90,1.02):
            dt=t-hit;mask=(dt>=0)&(dt<.075)
            x[mask]+=.23*np.sin(2*np.pi*85*dt[mask])*np.exp(-dt[mask]*36)
        d=FastGroove()
        for i in range(0,len(x)-HOP+1,HOP):d.feed(x[i:i+HOP],rate,(i+HOP)/rate)
        self.assertGreaterEqual(d.get(2.)["counts"][0],5)
    def test_shape(self):
        self.assertEqual(envelope(.01,.08),1.)
        self.assertEqual(envelope(.09,.08),0.)
        fast={"fresh":True,"ages":[.01,None,None],"counts":[1,0,0],"strength":[.8,0,0],"learned":[.6,0,0]}
        self.assertGreater(sum(groove_color(220,4,1,{},fast,(0,0,0,0))),0)
        self.assertEqual(groove_color(220,0,0,{},{"fresh":False},(1,1,1,1)),(0,0,0,0))
        self.assertEqual(classify_attack({"fresh":True,"prediction_locked":True,"bpm":120,"confirmed_age_ms":250},0),"HALF")

if __name__=="__main__":unittest.main()
