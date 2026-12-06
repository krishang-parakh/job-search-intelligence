import sys, unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import network_preflight as n
import qa_healthcheck as q
import pipeline as p

class LivePreflightTests(unittest.TestCase):
    def test_dns_failure_not_ready(self):
        def fail(*a,**k):raise OSError('blocked')
        self.assertFalse(n.check_hosts(['example.invalid'],fail)['dns_ready'])
    def test_dns_success_not_http_success(self):
        r=n.check_hosts(['example.invalid'],lambda *a,**k:[('fixture',)])
        self.assertTrue(r['dns_ready']);self.assertFalse(r['http_validated']);self.assertFalse(r['coverage_certified'])
    def test_workday_probe_uses_actual_adapter(self):
        co=next(x for x in p.COMPANIES if x['company']=='Walmart')
        with patch.object(p,'fetch',return_value=(x for x in [{'title':'fixture'}])) as f,patch.object(q,'checked_get') as get:
            r=q.probe(co)
        f.assert_called_once_with(co);get.assert_not_called();self.assertFalse(r['exhaustive']);self.assertEqual(r['sample_count'],1)
    def test_new_candidate_routes_unapproved(self):
        for name in ('Walmart','Salesforce','Bank of America','HPE','Accenture','Qualcomm'):
            c=next(x for x in p.COMPANIES if x['company']==name)
            self.assertEqual(c['adapter'],'workday');self.assertFalse(c['approved_for_fetch']);self.assertIn('myworkdayjobs.com',c['route_evidence_url'])
