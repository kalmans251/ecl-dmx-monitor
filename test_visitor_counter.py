import unittest
from visitor_counter import VisitorCounter
class VisitorTests(unittest.TestCase):
    def test_count(self):
        c=VisitorCounter()
        a=lambda x:{"box":[x,0,x+30,100]}
        self.assertEqual(c.update([a(0),a(100)],0),0)
        self.assertEqual(c.update([a(2),a(98)],.1),2)
        self.assertEqual(c.update([a(4),a(97),a(200)],.2),2)
        self.assertEqual(c.update([a(5),a(96),a(201)],.3),3)
        self.assertEqual(c.update([],1),3)
        self.assertEqual(c.update([a(5)],1.5),3)
        self.assertEqual(c.update([],4),3)
        self.assertEqual(c.update([a(5)],4.1),3)
        self.assertEqual(c.update([a(6)],4.2),4)
if __name__=="__main__":unittest.main()
