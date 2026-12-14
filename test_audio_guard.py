import unittest
from audio_guard import SessionMuteGuard
from operation_controller import guard_target

class Volume:
    def __init__(self,muted=False):self.muted=muted
    def GetMute(self):return self.muted
    def SetMute(self,mute,_):self.muted=bool(mute)
class Session:
    State=1

class GuardTests(unittest.TestCase):
    def test_manual_unmute_and_new_session(self):
        a=Volume();b=Volume(True);c=Volume()
        sessions={"a":(a,Session()),"b":(b,Session())}
        guard=SessionMuteGuard(lambda:(sessions,[]))
        self.assertEqual(guard.step(True)["muted_sessions"],2)
        a.SetMute(False,None);sessions["c"]=(c,Session())
        self.assertEqual(guard.step(True)["muted_sessions"],3)
        self.assertTrue(guard.step(False)["ready"])
        self.assertFalse(a.GetMute());self.assertTrue(b.GetMute());self.assertFalse(c.GetMute())
    def test_fade_not_cut_off(self):
        self.assertFalse(guard_target(True,False,{"phase":"fading_out"}))
        self.assertTrue(guard_target(True,False,{"phase":"sleep"}))
        self.assertTrue(guard_target(False,True,{"phase":"sleep"}))
        self.assertFalse(guard_target(False,False,{"phase":"sleep"}))
    def test_release_even_if_scan_fails(self):
        a=Volume()
        guard=SessionMuteGuard(lambda:({"a":(a,Session())},[]))
        guard.step(True)
        def fail():raise RuntimeError("device scan failed")
        guard.scanner=fail
        self.assertTrue(guard.step(False)["ready"])
        self.assertFalse(a.GetMute())
    def test_error_not_ready(self):
        g=SessionMuteGuard(lambda:({},["error"]))
        self.assertFalse(g.step(True)["ready"])
if __name__=="__main__":unittest.main()
