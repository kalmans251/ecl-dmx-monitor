import unittest
from auto_operation import Operation

class OperationTests(unittest.TestCase):
    def test_delay_and_restore(self):
        o=Operation({"auto":True,"wake_delay":2,"sleep_delay":5})
        self.assertFalse(o.tick({"fresh":True,"count":0},0)["sleeping"])
        self.assertFalse(o.tick({"fresh":True,"count":0},4)["sleeping"])
        self.assertTrue(o.tick({"fresh":True,"count":0},5)["blackout_requested"])
        self.assertTrue(o.tick({"fresh":True,"count":1},6)["sleeping"])
        self.assertFalse(o.tick({"fresh":True,"count":1},8)["sleeping"])
    def test_loss_resets_timer_and_holds(self):
        o=Operation({"auto":True,"sleep_delay":5})
        o.tick({"fresh":True,"count":0},0)
        self.assertFalse(o.tick({"fresh":False,"count":None},10)["sleeping"])
        self.assertFalse(o.tick({"fresh":True,"count":0},11)["sleeping"])
        self.assertTrue(o.tick({"fresh":True,"count":0},16)["sleeping"])
        self.assertTrue(o.tick({"fresh":False},20)["sleeping"])
    def test_manual(self):
        o=Operation({"auto":True})
        o.apply({"manual":"sleep"})
        self.assertFalse(o.snapshot()["auto"])
        self.assertTrue(o.snapshot()["mute_requested"])
        o.apply({"manual":"active"})
        self.assertFalse(o.snapshot()["mute_requested"])
    def test_disabled_sleep(self):
        o=Operation({"auto":True,"sleep_enabled":False})
        o.tick({"fresh":True,"count":0},0)
        self.assertFalse(o.tick({"fresh":True,"count":0},100)["sleeping"])

if __name__=="__main__": unittest.main()
