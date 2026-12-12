import unittest
from melon_desktop import TransportCache, find_transport, transport_role
from unittest.mock import Mock

class CacheTests(unittest.TestCase):
    def test_cache_path(self):
        cache=TransportCache()
        cache.nodes=[object() for _ in range(6)]
        names=["셔플","이전곡","일시정지","다음곡","반복 사용 안함, 변경","볼륨"]
        rows=[{"name":n,"role":transport_role(n),"rect":[i*52,0,i*52+37,37],"node":x,"enabled":True,"invoke":True} for i,(n,x) in enumerate(zip(names,cache.nodes))]
        cache.scan=Mock(return_value=rows)
        group,_,source=cache.transport({},None)
        self.assertEqual(source,"cached")
        self.assertIn("pause",group)
        cache.scan.assert_called_once_with(cache.nodes)

if __name__=="__main__": unittest.main()
