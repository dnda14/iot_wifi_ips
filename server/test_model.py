import unittest
from model import profile,estimate,DEVICES
class Test(unittest.TestCase):
 def test_profile(self):
  p=profile([{1:-50},{1:-54},{}]);self.assertEqual(p[1]['mean'],-52);self.assertEqual(p[1]['var'],8);self.assertAlmostEqual(p[1]['q'],2/3);self.assertIsNone(p[2]['mean'])
 def test_location(self):
  p={('arleen','LAB3_P01'):profile([{1:-50,2:-60}]*10),('arleen','LAB4_P01'):profile([{1:-85,2:-90}]*10)};self.assertEqual(estimate(DEVICES['arleen'],[{1:-51,2:-61}],p)['point'],'LAB3_P01')
 def test_empty(self):self.assertEqual(estimate({},[{1:-50,2:-60}],{})['status'],'no_knowledge')
if __name__=='__main__':unittest.main()
