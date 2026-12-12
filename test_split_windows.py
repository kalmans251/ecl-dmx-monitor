import unittest
from split_windows import split_bounds

class SplitBoundsTest(unittest.TestCase):
    def test_full_hd(self):
        self.assertEqual(split_bounds(0,0,1920,1040),((0,0,1152,1040),(1152,0,768,1040)))
    def test_work_area_offset(self):
        self.assertEqual(split_bounds(40,20,1400,780,.5),((40,20,680,760),(720,20,680,760)))
    def test_invalid(self):
        for args in [(0,0,0,100),(0,0,100,0),(0,0,100,100,.9)]:
            with self.assertRaises(ValueError): split_bounds(*args)

if __name__=="__main__": unittest.main()
