import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from operation_schedule import DEFAULT_SCHEDULE,window,validate,save,load
from auto_operation import Operation

def wall(h,m=0,day=14):
    return datetime(2026,12,day,h,m)

class ScheduleTests(unittest.TestCase):
    def test_overnight(self):
        s={**DEFAULT_SCHEDULE,"schedule_enabled":True}
        for h,m,allowed in [(18,59,False),(19,0,True),(23,59,True),(0,0,True),(0,59,True),(1,0,False),(12,0,False)]:
            self.assertEqual(window(s,wall(h,m))["schedule_allowed"],allowed)
        self.assertEqual(window(s,wall(23))["schedule_next"],"2026-12-15 01:00")
    def test_daytime_and_disabled(self):
        s={**DEFAULT_SCHEDULE,"schedule_enabled":True,"schedule_start":"09:00","schedule_end":"17:00"}
        self.assertFalse(window(s,wall(8,59))["schedule_allowed"])
        self.assertTrue(window(s,wall(9))["schedule_allowed"])
        self.assertFalse(window(s,wall(17))["schedule_allowed"])
        self.assertTrue(window({**s,"schedule_enabled":False},wall(17))["schedule_allowed"])
    def test_invalid(self):
        for v in ["24:00","9:00","19:00"]:
            with self.assertRaises(ValueError):validate({**DEFAULT_SCHEDULE,"schedule_end":v})
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"config.schedule.json"
            o=Operation(schedule_path=p)
            o.apply({"schedule_enabled":True,"schedule_start":"20:30"})
            self.assertEqual(load(p)["schedule_start"],"20:30")
            self.assertTrue(Operation(schedule_path=p).snapshot()["schedule_enabled"])
            with self.assertRaises(ValueError):o.apply({"schedule_end":"20:30"})
            self.assertEqual(load(p)["schedule_end"],"01:00")
    def test_priority_and_reopen(self):
        o=Operation({"schedule_enabled":True,"auto":True,"sleep_enabled":True,"wake_delay":.3})
        person={"fresh":True,"count":2}
        self.assertEqual(o.tick(person,0,wall(1))["mode"],"SCHEDULE OFF")
        self.assertTrue(o.tick(person,1,wall(18,59))["blackout_requested"])
        self.assertTrue(o.tick({"fresh":True,"count":0},2,wall(19))["sleeping"])
        self.assertTrue(o.tick(person,3,wall(19))["sleeping"])
        self.assertFalse(o.tick(person,3.4,wall(19))["sleeping"])
    def test_override_even_when_sleep_options_off(self):
        o=Operation({"schedule_enabled":True,"auto":False,"sleep_enabled":False,"mute_sleep":False,"blackout_sleep":False})
        r=o.tick({"fresh":False},0,wall(1))
        self.assertTrue(r["mute_requested"]);self.assertTrue(r["blackout_requested"])
        r=o.tick({"fresh":False},1,wall(19))
        self.assertFalse(r["mute_requested"]);self.assertFalse(r["blackout_requested"])

if __name__=="__main__":unittest.main()
