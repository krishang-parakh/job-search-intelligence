"""Job-first workflow and two-run reporting; no real jobs or network requests."""
import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import pipeline as p

class JobOnly(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); self.c=p.db(self.root/'qa.db')
    def tearDown(self): self.c.close(); self.tmp.cleanup()
    def review(self, req='fixture', **kwargs):
        jid=p.ingest(self.c,dict(company='Apple',title='SYNTHETIC',requisition_id=req,location='US',original_posted=p.today().isoformat(),date_confidence='high',active_status='verified_active',active_evidence='fixture',official_url='https://example.invalid/'+req,description='Synthetic description '+req))
        row=dict(job_id=jid,us_eligible='yes',experience_eligible='yes',mandatory_eligible='yes',sponsorship_status='historical',sponsorship_evidence='fixture',date_evidence='fixture',reason='fixture',skills=100,responsibilities=100,achievements=100,experience=100,industry_score=100,education=100,sponsorship_score=80,freshness_score=90,network=50,hiring=50)
        return p.score(self.c,dict(row,**kwargs))
    def test_priority_exact_weights(self):
        r=self.review();self.assertEqual(r['priority_score'],77.5)
    def test_no_network_or_hiring_scores_needed(self):
        r=self.review(network='',hiring='');self.assertEqual(r['priority_score'],'');self.assertEqual(r['queue'],'new_qualifying')
    def test_intelligence_tabs_exported_without_gmail(self):
        with patch.object(p,'DATA',self.root):p.export(self.c)
        for name in ('recruiters_and_referrals.csv','hiring_intelligence.csv','applications_and_outcomes.csv'):self.assertTrue((self.root/name).exists())
        self.assertFalse(p.RULES['scope']['gmail']);self.assertFalse((self.root/'connection_matches.json').exists())
    def test_report_twice_and_delivery(self):
        r=self.review();jid=r['job_id']
        with patch.object(p,'DATA',self.root):
            p.scan(self.c);a=p.report(self.c);self.assertEqual([x['job_id'] for x in a['new_jobs']],[jid]);self.assertFalse(a['coverage_complete'])
            self.assertEqual(len(a['coverage']),81);p.mark_reported(self.c,[jid]);self.c.close();self.c=p.db(self.root/'qa.db');p.scan(self.c);self.review();b=p.report(self.c);self.assertFalse(b['new_jobs']);self.assertFalse(b['coverage_complete']);self.assertEqual(self.c.execute('select count(*) from coverage').fetchone()[0],162)
    def test_incomplete_sources_not_zero(self):
        with patch.object(p,'DATA',self.root):p.scan(self.c);r=p.report(self.c)
        self.assertFalse(r['coverage_complete']);self.assertTrue(all(x['count']=='' for x in r['coverage']))
    def test_rank_descending(self):
        self.review('low',sponsorship_score=40);self.review('high',sponsorship_score=100)
        with patch.object(p,'DATA',self.root):r=p.report(self.c)
        self.assertEqual([x['priority_score'] for x in r['new_jobs']],['81.5','69.5'])

if __name__=='__main__':unittest.main()
