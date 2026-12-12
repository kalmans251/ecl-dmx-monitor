import sqlite3
import tempfile
import unittest
from pathlib import Path
import numpy as np
from music_learning import MusicMemory,peak_codes,landmarks,best_match,memory_intervals,blend_period

class MemoryTests(unittest.TestCase):
    def test_peak_invariant(self):
        rate=48000
        t=np.arange(4608)/rate
        x=np.sin(2*np.pi*440*t)+.6*np.sin(2*np.pi*880*t)
        self.assertEqual(peak_codes(x,rate),peak_codes(x*.2,rate))
        self.assertEqual(peak_codes(np.zeros_like(x),rate),())
    def test_match_and_ambiguity(self):
        db=sqlite3.connect(":memory:")
        db.execute("CREATE TABLE fingerprints(hash TEXT,profile INTEGER,tick INTEGER)")
        p=[(f"h{i}",i*2) for i in range(30)]
        db.executemany("INSERT INTO fingerprints VALUES(?,?,?)",[(h,1,t+80) for h,t in p])
        self.assertEqual(best_match(db,p)[:2],(1,80))
        db.executemany("INSERT INTO fingerprints VALUES(?,?,?)",[(h,2,t+40) for h,t in p])
        self.assertIsNone(best_match(db,p))
    def test_consensus(self):
        rows=[(r,t,.9) for r,shift in (("a",0),("b",.02)) for t in (1+shift,1.5+shift,2+shift)]
        h=memory_intervals(rows)
        self.assertIsNotNone(blend_period(h,1,.52))
        self.assertIsNone(blend_period(h,1,.8))
        self.assertFalse(memory_intervals([x for x in rows if x[0]=="a"]))
    def test_generation_is_single_observation(self):
        m=MusicMemory()
        m.reset(5,48000,0);a=m.run_id
        m.reset(5,48000,48000);self.assertEqual(a,m.run_id)
        m.reset(6,48000,0);self.assertNotEqual(a,m.run_id)
    def test_local_schema(self):
        with tempfile.TemporaryDirectory() as d:
            m=MusicMemory({"music_learning_db":str(Path(d)/"memory.sqlite3")})
            m.open();m.reset(1,48000,0);m.enroll()
            m.expected=48000*2
            m.points.extend([("a",2),("b",4)]);m.pending_beats.append((1.,.9,False));m.store()
            self.assertEqual(m.totals(),(1,1))
            self.assertEqual(m.db.execute("SELECT COUNT(*) FROM fingerprints").fetchone()[0],2)
            m.db.close()

if __name__=="__main__":unittest.main()
