import unittest
from auto_operation import Operation, AudioOutput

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

class FakeEndpoint:
    def __init__(self,volume=.6,muted=False):self.v=volume;self.m=muted
    def GetMasterVolumeLevelScalar(self):return self.v
    def SetMasterVolumeLevelScalar(self,v,ctx):self.v=v
    def GetMute(self):return self.m
    def SetMute(self,v,ctx):self.m=bool(v)

class FadeTests(unittest.TestCase):
    def test_fade_out_and_in(self):
        ep=FakeEndpoint();a=AudioOutput(lambda:ep)
        self.assertEqual(a.update(True,now=0)["phase"],"fading_out")
        self.assertAlmostEqual(a.update(True,now=1.5)["volume"],30)
        self.assertEqual(a.update(True,now=3)["phase"],"sleep")
        self.assertTrue(ep.m);self.assertEqual(ep.v,0)
        self.assertEqual(a.update(False,now=4)["phase"],"fading_in")
        self.assertFalse(ep.m);self.assertEqual(ep.v,0)
        a.update(False,now=7);self.assertAlmostEqual(ep.v,.6)
    def test_reverse(self):
        ep=FakeEndpoint();a=AudioOutput(lambda:ep)
        a.update(True,now=0);a.update(True,now=1.5)
        before=ep.v;a.update(False,now=1.5)
        self.assertAlmostEqual(before,ep.v)
        a.update(False,now=3.1);self.assertAlmostEqual(ep.v,.6)
    def test_preexisting_mute_and_restore(self):
        ep=FakeEndpoint(muted=True);a=AudioOutput(lambda:ep)
        a.update(True,now=0);a.update(True,now=3);a.update(False,now=4);a.update(False,now=7)
        self.assertTrue(ep.m);self.assertAlmostEqual(ep.v,.6)
        a.update(True,now=8);a.update(True,now=9);a.restore()
        self.assertTrue(ep.m);self.assertAlmostEqual(ep.v,.6)

if __name__=="__main__": unittest.main()
