import unittest,json
from unittest.mock import Mock
import network_live_probe as n
class NetworkProbeTests(unittest.TestCase):
    def test_no_dns_no_http(self):
        req=Mock();r=n.probe(Mock(side_effect=OSError('blocked')),req)
        self.assertFalse(r['ready']);req.assert_not_called()
    def test_valid_public_listing(self):
        req=Mock(side_effect=[(404,b''),(200,json.dumps({'jobs':[{'id':1,'title':'fixture','absolute_url':'https://example.invalid','content':'fixture'}]}).encode())]);r=n.probe(Mock(return_value=[1]),req)
        self.assertTrue(r['ready']);self.assertEqual(r['count'],1);self.assertFalse(r['coverage_certified'])
    def test_robots_denial(self):
        req=Mock(return_value=(200,b'User-agent: *\nDisallow: /'));r=n.probe(Mock(return_value=[1]),req)
        self.assertFalse(r['ready']);self.assertEqual(req.call_count,1)
    def test_empty_and_schema_fail(self):
        for body in (b'{"jobs":[]}',b'{"error":"denied"}'):
            self.assertFalse(n.probe(Mock(return_value=[1]),Mock(side_effect=[(404,b''),(200,body)]))['ready'])
