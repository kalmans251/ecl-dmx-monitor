import unittest
from eq_groove import eq207_color,eq_pulse,confirmed_age_at
from beat_ai import beat_color

class EqGrooveTests(unittest.TestCase):
    def test_original_geometry_and_hue(self):
        bands=[i/9 for i in range(10)]
        for x in range(10):
            for y in range(5):
                self.assertEqual(eq207_color(x,y,bands,1.),beat_color(207,x,y,{"fresh":True,"count":1,"age_ms":0},bands))
    def test_offbeat_without_ai(self):
        fast={"fresh":True,"ages":[.01,None,None],"learned":[.8,0,0]}
        self.assertAlmostEqual(eq_pulse({},fast,{}),.76)
        self.assertEqual(eq_pulse({},{"fresh":False},{}),0.)
    def test_source_time(self):
        self.assertAlmostEqual(confirmed_age_at([10.,10.5],10.05),.05)
        self.assertIsNone(confirmed_age_at([10.,10.5],10.3))
        self.assertIsNone(confirmed_age_at([10.5],10.3))
    def test_no_output_without_spectrum(self):
        self.assertEqual(eq207_color(0,0,[0.]*10,1.),(0.,0.,0.,0.))
if __name__=="__main__":unittest.main()
