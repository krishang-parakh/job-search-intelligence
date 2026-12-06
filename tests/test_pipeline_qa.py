"""Offline regression tests. All vacancy records below are synthetic fixtures."""
import json, os, sys, tempfile, unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pipeline as p

class PipelineQA(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = p.db(Path(self.tmp.name) / 'qa.db')
    def tearDown(self):
        self.c.close(); self.tmp.cleanup()
    def job(self, **changes):
        r = dict(company='Apple', title='SYNTHETIC QA', requisition_id='QA-1', location='US', original_posted=p.today().isoformat(), date_confidence='high', active_status='verified_active', active_evidence='fixture', official_url='https://example.invalid/job', description='Synthetic description')
        r.update(changes); return p.ingest(self.c, r)
    def review(self, jid, **changes):
        r = dict(job_id=jid, us_eligible='yes', experience_eligible='yes', mandatory_eligible='yes', sponsorship_status='historical', sponsorship_evidence='fixture', date_evidence='fixture', reason='fixture', skills=100, responsibilities=100, achievements=100, experience=100, industry_score=100, education=100, network=50, hiring=50, sponsorship_score=80, freshness_score=100)
        r.update(changes); return p.score(self.c, r)
    def company(self, adapter):
        return dict(company='Apple', adapter=adapter, board='fixture', career_url='https://example.invalid', approved_for_fetch=True)
    def test_sponsorship_conflict_cannot_qualify(self):
        jid=self.job(description='We do not offer visa sponsorship.')
        self.assertEqual(self.review(jid)['queue'],'verification')
    def test_registry_unique_complete(self):
        self.assertEqual(len(p.COMPANIES), 81)
        self.assertEqual(len({r['company'].casefold() for r in p.COMPANIES}), 81)
        self.assertTrue(all(r['career_url'].startswith('https://') for r in p.COMPANIES))
    def test_weights(self):
        self.assertEqual(sum(p.RULES['fit_weights'].values()),100)
        self.assertEqual(sum(p.RULES['priority_weights'].values()),100)
    def test_manual_fetch_not_silently_supported(self):
        with self.assertRaises(ValueError): list(p.fetch(self.company('manual')))
    def test_workday_adapter_required(self):
        # Contract test: these configured sources require a real parser.
        with patch.object(p,'http_json',return_value={'total':0,'jobPostings':[]}):
            self.assertEqual(list(p.fetch(dict(self.company('workday'),career_url='https://fixture.wd1.myworkdayjobs.com/External',board='External'))),[])
    def test_no_network_when_unapproved(self):
        with patch.object(p,'fetch',side_effect=AssertionError('unexpected network')) as f:
            result=p.scan(self.c,True)
        f.assert_not_called(); self.assertEqual(result['coverage'],{'Not Started':81})
    def test_greenhouse_schema(self):
        with patch.object(p,'http_json',return_value={'jobs':[{'id':123,'title':'Fixture','location':{'name':'US'},'absolute_url':'https://example.invalid/job','content':'<p>SQL</p>','updated_at':'2026-12-01'}]}):
            result=list(p.fetch(self.company('greenhouse')))
        self.assertEqual(result[0]['requisition_id'],'123')
        self.assertEqual(result[0]['original_posted'],'')
        self.assertEqual(result[0]['date_confidence'],'unknown')
    def test_greenhouse_invalid_schema(self):
        with patch.object(p,'http_json',return_value={'error':'denied'}):
            with self.assertRaises(ValueError): list(p.fetch(self.company('greenhouse')))
    def test_ashby_hidden_excluded(self):
        raw={'jobs':[{'id':'1','title':'Hidden','isListed':False},{'id':'2','title':'Public','isListed':True,'jobUrl':'https://example.invalid/job'}]}
        with patch.object(p,'http_json',return_value=raw):
            self.assertEqual([r['title'] for r in p.fetch(self.company('ashby'))],['Public'])
    def test_lever_pagination(self):
        page=[{'id':str(i),'text':'Fixture','hostedUrl':'https://example.invalid/job'} for i in range(100)]
        with patch.object(p,'http_json',side_effect=[page,[{'id':'100','text':'Fixture'}]]) as f:
            self.assertEqual(len(list(p.fetch(self.company('lever')))),101)
            self.assertEqual(f.call_args_list[1].args[1]['skip'],100)
    def test_scan_failure_not_complete(self):
        with patch.object(p,'COMPANIES',[self.company('greenhouse')]),patch.object(p,'fetch',side_effect=TimeoutError('fixture timeout')):
            r=p.scan(self.c,True)
        self.assertEqual(r['coverage'],{'Blocked':1})
        self.assertEqual(self.c.execute('select coverage from coverage').fetchone()[0],'Blocked')
    def test_scan_empty_feed_not_complete(self):
        with patch.object(p,'COMPANIES',[self.company('greenhouse')]),patch.object(p,'fetch',return_value=iter([])):
            r=p.scan(self.c,True)
        self.assertEqual(r['coverage'],{'Partial':1})
    def test_freshness_inclusive_15_days(self):
        jid=self.job(original_posted=(p.today()-timedelta(days=14)).isoformat())
        self.assertEqual(self.review(jid)['queue'],'new_qualifying')
    def test_old_date_excluded(self):
        jid=self.job(original_posted=(p.today()-timedelta(days=15)).isoformat())
        self.assertEqual(self.review(jid)['queue'],'outside_window')
    def test_future_date_excluded(self):
        jid=self.job(original_posted=(p.today()+timedelta(days=1)).isoformat())
        self.assertNotIn(self.review(jid)['queue'],('new_qualifying','reposted'))
    def test_date_conflict_queues_reverification(self):
        jid=self.job(); self.review(jid)
        self.job(original_posted=(p.today()-timedelta(days=2)).isoformat())
        self.assertEqual(self.c.execute('select queue from reviews where job_id=?',(jid,)).fetchone()[0],'needs_reverification')
    def test_sponsor_absent_evidence(self):
        self.assertEqual(self.review(self.job(),sponsorship_evidence='')['queue'],'verification')
    def test_location_non_us(self):
        self.assertEqual(self.review(self.job(),us_eligible='no')['queue'],'excluded')
    def test_experience_excess(self):
        self.assertEqual(self.review(self.job(),experience_eligible='no')['queue'],'excluded')
    def test_missing_description_must_not_qualify(self):
        self.assertNotEqual(self.review(self.job(description=''))['queue'],'new_qualifying')
    def test_low_confidence_repost_must_not_qualify(self):
        jid=self.job(original_posted=(p.today()-timedelta(days=30)).isoformat(),date_confidence='low',reposted_on=p.today().isoformat())
        self.assertEqual(self.review(jid)['queue'],'verification')
    def test_repeat_review_not_new(self):
        jid=self.job(); self.assertEqual(self.review(jid)['queue'],'new_qualifying')
        # A job becomes previously reported only after successful report delivery.
        p.mark_reported(self.c,[jid])
        self.assertNotEqual(self.review(jid)['queue'],'new_qualifying')
    def test_unverified_active_status(self):
        self.assertEqual(self.review(self.job(active_status='listed'))['queue'],'verification')

if __name__=='__main__': unittest.main(verbosity=2)
