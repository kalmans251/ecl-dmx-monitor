import unittest
from person_detection import clip_box
from auto_operation import Operation

class DetectionTests(unittest.TestCase):
    def test_clip(self):
        self.assertEqual(clip_box(-10,-5,40,30,100,80),[0,0,30,25])
        self.assertIsNone(clip_box(120,20,10,10,100,80))
    def test_invalid_holds_state(self):
        o=Operation({"auto":True,"sleep_delay":5})
        o.tick({"fresh":True,"count":0},1)
        self.assertFalse(o.tick({"fresh":False,"count":None},10)["sleeping"])
        self.assertFalse(o.tick({"fresh":True,"count":0},11)["sleeping"])
        self.assertTrue(o.tick({"fresh":True,"count":0},16)["sleeping"])

if __name__=="__main__":unittest.main()
