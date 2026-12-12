import unittest
from light_fade import LightFade

class LightFadeTests(unittest.TestCase):
    def test_sleep_and_wake(self):
        f=LightFade();f.request(True,3,3,10.)
        self.assertEqual(f.sample(10.),1.)
        self.assertAlmostEqual(f.sample(11.5),.5)
        self.assertEqual(f.phase(11.5),"fading_out")
        self.assertEqual(f.sample(13.),0.)
        self.assertEqual(f.phase(13.),"sleep")
        f.request(True,3,3,20.)
        self.assertEqual(f.sample(20.),0.)
        f.request(False,3,3,22.)
        self.assertEqual(f.sample(22.),0.)
        self.assertAlmostEqual(f.sample(23.5),.5)
        self.assertEqual(f.sample(25.),1.)
        self.assertEqual(f.phase(25.),"active")
    def test_reverse_without_jump(self):
        f=LightFade();f.request(True,3,3,0.)
        before=f.sample(1.5)
        f.request(False,3,3,1.5)
        self.assertEqual(f.sample(1.5),before)
        self.assertGreater(f.sample(2.),before)
        self.assertEqual(f.sample(3.),1.)
    def test_repeated_request_does_not_restart(self):
        f=LightFade();f.request(True,3,3,0.)
        for i in range(60):f.request(True,3,3,i*.05)
        self.assertEqual(f.sample(3.),0.)
if __name__=="__main__":unittest.main()
