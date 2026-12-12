import unittest
from audio_delay import DelayBuffer
from rhythm_clock import RhythmClock,human_color

class BufferClockTests(unittest.TestCase):
    def test_prefill_and_mapping(self):
        b=DelayBuffer(1000,500,2)
        b.append(bytes(4*250),10.25)
        self.assertEqual(b.pull(100,20),bytes(400))
        self.assertIsNone(b.source_at(20.05))
        raw=bytes([5])*1000
        b.append(raw,10.5)
        self.assertEqual(b.pull(100,21),bytes(400))
        self.assertAlmostEqual(b.source_at(21.05),10.05,places=4)
        self.assertEqual(b.pull(200,21.1),bytes(600)+bytes([5])*200)
        self.assertAlmostEqual(b.source_at(21.27),10.27,places=4)
        b.pull(300,21.3)
        self.assertEqual(b.underruns,1)
        self.assertIsNone(b.source_at(21.31))
    def test_clock(self):
        c=RhythmClock()
        for i in range(5):c.observe({"fresh":True,"confirmed_age_ms":0},10+i*.5,True)
        self.assertTrue(c.sample(12.25,True)["locked"])
        self.assertAlmostEqual(c.sample(12.25,True)["phase"],.5)
        self.assertTrue(c.sample(12.8,True)["holdover"])
        self.assertFalse(c.sample(13.1,True)["locked"])
        self.assertFalse(c.sample(12.25,False)["locked"])
        c.observe({},13,False)
        self.assertFalse(c.sample(13,True)["locked"])
    def test_silent_color(self):
        self.assertEqual(human_color(4,2,{"locked":True,"phase":0,"index":0},(0,0,0,0),0),(0,0,0,0))
if __name__=="__main__":unittest.main()
