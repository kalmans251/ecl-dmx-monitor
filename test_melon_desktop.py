import unittest
from types import SimpleNamespace
from melon_desktop import desktop_state, matches_action, parse_result

class MelonDesktopTest(unittest.TestCase):
    def test_title(self):
        s,w,p=desktop_state({"processes":[{"exe":"Melon Player.exe","pid":"8096"}],"windows":[{"pid":8096,"hwnd":1,"visible":True,"title":"NEON - A2O,A2O LITE"}]})
        self.assertEqual((s["title"],s["artist"]),("NEON","A2O,A2O LITE"))
        self.assertFalse(s["control_ready"])
        self.assertEqual(w["hwnd"],1)
    def test_no_other_app(self):
        s,w,p=desktop_state({"processes":[{"exe":"chrome.exe","pid":"1"}],"windows":[{"pid":1,"visible":True,"title":"Melon"}]})
        self.assertIsNone(w)
        self.assertFalse(s["connected"])
    def test_exact(self):
        self.assertTrue(matches_action(" 일시 정지 ","pause"))
        self.assertFalse(matches_action("전체 재생","play"))
    def test_diagnostic(self):
        with self.assertRaisesRegex(RuntimeError,"policy denied"):
            parse_result(SimpleNamespace(stdout="",stderr="policy denied",returncode=1))
        self.assertEqual(parse_result(SimpleNamespace(stdout='{"connected":true}',stderr="",returncode=0)),{"connected":True})

if __name__=="__main__": unittest.main()
