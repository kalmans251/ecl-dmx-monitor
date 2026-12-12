import unittest
from eq_groove import eq207_color,eq_pulse,confirmed_age_at
from beat_ai import beat_color

class EqGrooveTests(unittest.TestCase):
    def test_original_geometry_and_envelope(self):
        bands=[i/9 for i in range(10)]
        for age in (0,25,100,145,219,220):
            beat={"fresh":True,"count":1,"age_ms":age}
            pulse=eq_pulse(beat,{}, {})
            for x in range(10):
                for y in range(5):
                    self.assertEqual(eq207_color(x,y,bands,pulse),beat_color(207,x,y,beat,bands))
    def test_no_independent_flash_by_default(self):
        fast={"fresh":True,"ages":[.01,.01,.01],"strength":[1.,1.,1.]}
        clock={"locked":True,"bpm":120,"phase":.52}
        self.assertEqual(eq_pulse({},fast,clock),0.)
    def test_optional_halfbeat(self):
        fast={"fresh":True,"ages":[.01,None,None],"strength":[.9,0,0]}
        clock={"locked":True,"bpm":120,"phase":.52}
        self.assertGreater(eq_pulse({},fast,clock,extra_bass=True),0)
        self.assertLessEqual(eq_pulse({},fast,clock,extra_bass=True),.42)
        self.assertEqual(eq_pulse({},fast,{**clock,"phase":.26},extra_bass=True),0)
        self.assertEqual(eq_pulse({},fast,{**clock,"holdover":True},extra_bass=True),0)
        self.assertEqual(eq_pulse({},{"fresh":True,"ages":[None,.01,.01],"strength":[0,1,1]},clock,extra_bass=True),0)
    def test_source_time(self):
        self.assertAlmostEqual(confirmed_age_at([10.,10.5],10.05),.05)
        self.assertIsNone(confirmed_age_at([10.,10.5],10.3))
        self.assertIsNone(confirmed_age_at([10.5],10.3))
    def test_no_output_without_spectrum(self):
        self.assertEqual(eq207_color(0,0,[0.]*10,1.),(0.,0.,0.,0.))

if __name__=="__main__":unittest.main()
