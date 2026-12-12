import unittest
from melon_desktop import find_transport, transport_role, repeat_state, shuffle_state

class TransportTest(unittest.TestCase):
    def rows(self, middle="일시정지", shift=0):
        labels=["셔플","이전곡",middle,"다음곡","반복 사용 안함, 변경","볼륨"]
        return [{"name":n,"role":transport_role(n),"rect":[1152+i*52+shift,401,1189+i*52+shift,438],"enabled":True,"invoke":True} for i,n in enumerate(labels)]
    def test_observed_group(self):
        rows=self.rows()
        g=find_transport(rows)
        self.assertEqual(g["pause"]["name"],"일시정지")
        self.assertEqual(repeat_state(g["repeat_toggle"]["name"]),"off")
        self.assertIsNone(shuffle_state("셔플"))
    def test_moved_group(self):
        self.assertIn("play",find_transport(self.rows("재생",-500)))
    def test_ambiguity(self):
        self.assertEqual(find_transport(self.rows()+self.rows(shift=-500)),{})
    def test_not_chart_or_ab_repeat(self):
        self.assertIsNone(transport_role("전체재생"))
        self.assertIsNone(transport_role("구간 반복 사용안함, 시작지점 설정하기"))
        self.assertEqual(find_transport(self.rows()[:-1]),{})

if __name__=="__main__": unittest.main()
