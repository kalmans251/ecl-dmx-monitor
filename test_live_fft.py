import unittest
import numpy as np
from audio import Spectrum,display_edges,FFT_SIZE

class FFTTests(unittest.TestCase):
    def test_edges(self):
        for rate in (44100,48000,96000):
            e=display_edges(rate)
            self.assertEqual(len(e),129)
            self.assertTrue(np.all(np.diff(e)>0))
    def test_tone(self):
        rate=48000
        s=np.sin(2*np.pi*1000*np.arange(FFT_SIZE)/rate).astype(np.float32)
        a=Spectrum()
        coarse,fine=a.analyze_bands(s,rate)
        self.assertEqual(len(coarse),10)
        self.assertEqual(len(fine),128)
        self.assertTrue(all(0<=v<=1 for v in fine))
        # Verify raw frequency band membership independently of display gain.
        e=display_edges(rate)
        k=int(round(1000*FFT_SIZE/rate))
        i=int(np.searchsorted(e,k,side="right")-1)
        self.assertGreater(fine[i],.5)
        self.assertEqual(a.analyze_bands(np.zeros(FFT_SIZE),rate),([0.]*10,[0.]*128))

if __name__=="__main__":unittest.main()
