import unittest
from melon_queue import time_values,timeline_pair,row_metadata,inside,seek_slider_time

class QueueTest(unittest.TestCase):
    def test_time(self):
        self.assertEqual(time_values("00:12 02:20"),[12,140])
        self.assertEqual(time_values("1:02:03"),[3723])
    def test_pair(self):
        rows=[{"name":"00:12","rect":[1152,375,1190,393]},{"name":"02:20","rect":[1400,375,1440,393]}]
        self.assertEqual(timeline_pair(rows,[1152,401,1448,438])[2:],(12,140))
        self.assertIsNone(timeline_pair(rows[:1],[1152,401,1448,438]))
    def test_label(self):
        r=row_metadata("With RESCENE (리센느)",["RESCENE (리센느) 아티스트 채널"])
        self.assertEqual(r["title"],"With")
        self.assertEqual(r["artist"],"RESCENE (리센느)")
        self.assertTrue(row_metadata("With RESCENE (리센느)",[],"With","RESCENE (리센느)")["current"])
    def test_combined_time(self):
        rows=[{"name":"00:12 / 02:20","rect":[1152,375,1440,393]}]
        self.assertEqual(timeline_pair(rows,[1152,401,1448,438])[2:],(12,140))
    def test_duplicate_title(self):
        r=row_metadata("Storm Storm Artist",["Storm","Artist"])
        self.assertEqual((r["title"],r["artist"]),("Storm","Artist"))
    def test_observed_korean_seek(self):
        self.assertEqual(seek_slider_time({"name":"탐색 위치","value":"전체 3분 16초 중 2분 57초","range":[0.0,196.0,177.0]}),(177,196))
        self.assertIsNone(seek_slider_time({"name":"볼륨","range":[0,100,50]}))
        self.assertIsNone(seek_slider_time({"name":"탐색 위치","value":"전체 3분 16초 중 2분 57초","range":[0,100,50]}))
        self.assertEqual(seek_slider_time({"name":"탐색 위치","value":"전체 2분 20초 중 12초","range":[0,140,12]}),(12,140))
    def test_repeated_without_metadata(self):
        r=row_metadata("Storm is Storm is Artist",[])
        self.assertEqual((r["title"],r["artist"]),("Storm is","Artist"))
    def test_geometry(self):
        self.assertTrue(inside([1105,728,1126,749],[1091,497,1456,943]))
        self.assertFalse(inside([190,733,212,755],[1091,497,1456,943]))

if __name__=="__main__": unittest.main()
