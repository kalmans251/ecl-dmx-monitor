import unittest
from types import SimpleNamespace as N
from melon_media import select_session,snapshot,query

class MediaTest(unittest.IsolatedAsyncioTestCase):
    def test_selection(self):
        a=N(source_app_user_model_id="Melon.Player")
        b=N(source_app_user_model_id="Chrome")
        self.assertEqual(select_session([a,b]),(a,1))
        self.assertEqual(select_session([b]),(None,0))
        self.assertEqual(select_session([a,a]),(None,2))
        self.assertEqual(select_session([a,b],"Melon.Player"),(a,1))
    def test_caps(self):
        s=snapshot(N(controls=N(is_play_enabled=True),playback_status=N(name="PLAYING"),is_shuffle_active=False,auto_repeat_mode=N(name="TRACK")))
        self.assertTrue(s["capabilities"]["play"])
        self.assertFalse(s["capabilities"]["next"])
        self.assertEqual(s["repeat"],"one")
        self.assertIs(s["shuffle"],False)
    async def test_no_fallback(self):
        async def manager(): return N(get_sessions=lambda:[N(source_app_user_model_id="Chrome")])
        s=await query(manager_factory=manager)
        self.assertFalse(s["connected"])
        with self.assertRaises(RuntimeError): await query(action="play",manager_factory=manager)
    async def test_unsupported_and_acceptance(self):
        class Session:
            source_app_user_model_id="Melon.Player"
            def get_playback_info(self): return N(controls=N(is_play_enabled=True),playback_status=N(name="PAUSED"))
            async def try_play_async(self): return True
        async def manager(): return N(get_sessions=lambda:[Session()])
        with self.assertRaises(RuntimeError): await query(action="next",manager_factory=manager)
        self.assertTrue((await query(action="play",manager_factory=manager))["accepted"])

if __name__=="__main__": unittest.main()
