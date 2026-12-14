import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from sleep_player import SleepPlayer,worker
from melon_sleep_state import PauseJournal

IDENT={"pid":1,"hwnd":2,"title":"song - artist","process_start":123}

class FakeCache:
    def __init__(self,state="PLAYING"):
        self.state=state;self.win={"pid":1,"hwnd":2};self.actions=[]
    def inspect(self,action=None,expected=None):
        if action:
            self.actions.append(action);self.state="PAUSED" if action=="pause" else "PLAYING"
        return {"control_ready":True,"state":self.state,"window_title":IDENT["title"]}

class WorkerTests(unittest.TestCase):
    def test_owned_pause_and_resume(self):
        with tempfile.TemporaryDirectory() as d,patch("sleep_player.identity_of",return_value=IDENT):
            journal=PauseJournal(Path(d)/"state.json");c=FakeCache()
            self.assertTrue(worker("pause",cache=c,journal=journal)["owned"])
            self.assertTrue(worker("pause",cache=c,journal=journal)["owned"])
            self.assertEqual(c.actions,["pause"])
            self.assertEqual(worker("play",cache=c,journal=journal)["state"],"PLAYING")
            self.assertIsNone(journal.read());self.assertEqual(c.actions,["pause","play"])
    def test_manual_pause_never_resumes(self):
        with tempfile.TemporaryDirectory() as d,patch("sleep_player.identity_of",return_value=IDENT):
            journal=PauseJournal(Path(d)/"state.json");c=FakeCache("PAUSED")
            self.assertFalse(worker("pause",cache=c,journal=journal)["owned"])
            self.assertEqual(worker("play",cache=c,journal=journal)["state"],"PAUSED")
            self.assertEqual(c.actions,[])
    def test_ambiguous_pause_recovered_without_repeat(self):
        with tempfile.TemporaryDirectory() as d,patch("sleep_player.identity_of",return_value=IDENT):
            journal=PauseJournal(Path(d)/"state.json");c=FakeCache("PAUSED")
            journal.write("pause_pending",IDENT)
            self.assertTrue(worker("pause",cache=c,journal=journal)["owned"])
            self.assertEqual(c.actions,[])
    def test_changed_process_not_resumed(self):
        with tempfile.TemporaryDirectory() as d,patch("sleep_player.identity_of",return_value=IDENT):
            journal=PauseJournal(Path(d)/"state.json");c=FakeCache("PAUSED")
            journal.write("paused",{**IDENT,"process_start":999})
            self.assertFalse(worker("play",cache=c,journal=journal)["owned"])
            self.assertEqual(c.actions,[])

class DeterministicPlayer(SleepPlayer):
    def __init__(self):
        super().__init__(runner=lambda a,e:None)
        self.actions=[]
    def launch(self,action):
        self.pending=action;self.actions.append(action)
        if action=="pause":self.resume_check=True

class StateTests(unittest.TestCase):
    def test_pause_retry_and_wake_hold(self):
        p=DeterministicPlayer()
        p.tick(True,True,now=0);self.assertEqual(p.actions,["pause"])
        p.result={"error":"timeout"};p.tick(True,True,now=1)
        p.tick(True,True,now=2);self.assertEqual(p.actions,["pause"])
        p.tick(True,True,now=3);self.assertEqual(p.actions,["pause","pause"])
        p.result={"state":"PAUSED","owned":True,"identity":IDENT}
        self.assertTrue(p.tick(False,True,now=4));self.assertEqual(p.actions[-1],"play")
        p.result={"error":"timeout"}
        self.assertTrue(p.tick(False,True,now=5))
        self.assertTrue(p.tick(False,True,now=7));self.assertEqual(p.actions[-2:],["play","play"])
        p.result={"state":"PLAYING","owned":False}
        self.assertFalse(p.tick(False,True,now=8))
    def test_new_sleep_while_resume_pending(self):
        p=DeterministicPlayer();p.resume_check=True
        self.assertTrue(p.tick(False,True,now=0))
        self.assertFalse(p.tick(True,True,now=1))
        p.result={"state":"PLAYING","owned":False}
        p.tick(True,True,now=2);self.assertEqual(p.actions,["play","pause"])
    def test_recovery_mutes_first(self):
        p=DeterministicPlayer();p.resume_check=True
        self.assertTrue(p.tick(False,False,now=0));self.assertEqual(p.actions,[])
        self.assertTrue(p.tick(False,True,now=3));self.assertEqual(p.actions,["play"])

if __name__=="__main__":unittest.main()
