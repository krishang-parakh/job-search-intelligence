import unittest
from unittest.mock import patch
import additional_adapters as a
import pipeline as p
import sponsorship

class AdditionalAdapters(unittest.TestCase):
    def fixture(self):
        return {'id':'1','name':'Analyst','company':{'identifier':'Blend360'},'active':True,'postingUrl':'https://jobs.smartrecruiters.com/Blend360/1','jobAd':{'sections':{'jobDescription':{'text':'SQL'},'qualifications':{'text':'Python'}}},'location':{'country':'US'},'jobId':'job-1','releasedDate':'2026-12-05'}
    def test_smartrecruiters_full_detail_and_no_original_date(self):
        with patch.object(p,'http_json',side_effect=[{'totalFound':1,'content':[{'id':'1'}]},self.fixture()]) as f:
            jobs=list(p.fetch(next(x for x in p.COMPANIES if x['company']=='Blend360')))
        self.assertEqual(jobs[0]['description'],'SQL\nPython\n');self.assertEqual(jobs[0]['original_posted'],'');self.assertEqual(f.call_args_list[0].args[1]['country'],'US')
    def test_smartrecruiters_wrong_employer_rejected(self):
        d=self.fixture();d['company']['identifier']='Other'
        with self.assertRaises(ValueError):list(a.smartrecruiters({'board':'Blend360','company':'Blend360'},lambda url,*args:{'totalFound':1,'content':[{'id':'1'}]} if args else d))
    def test_pagination_duplicate_and_truncation(self):
        for second in [{'totalFound':2,'content':[{'id':'1'}]},{'totalFound':2,'content':[]}]:
            it=iter([{'totalFound':2,'content':[{'id':'1'}]},second]);
            with self.assertRaises(ValueError):list(a.pages(lambda *args:next(it),'fixture',page_key='content',total_key='totalFound',id_key=lambda j:j['id'],size=1))
    def test_pagination_two_pages(self):
        it=iter([{'totalFound':2,'content':[{'id':'1'}]},{'totalFound':2,'content':[{'id':'2'}]}])
        self.assertEqual([k for _,k in a.pages(lambda *args:next(it),'fixture',page_key='content',total_key='totalFound',id_key=lambda j:j['id'],size=1)],['1','2'])
    def test_cap_not_complete(self):
        with self.assertRaises(ValueError):list(a.pages(lambda *args:{'hits':1,'jobs':[{'id':'1'}]},'fixture',page_key='jobs',total_key='hits',id_key=lambda j:j['id'],cap=1))
    def test_amazon_candidate_and_qualifications(self):
        row={'id_icims':'123','title':'Analyst','job_path':'/en/jobs/123/analyst','description':'SQL','basic_qualifications':'2 years','posted_date':'December 5, 2026'}
        jobs=list(a.amazon({'company':'Amazon'},lambda *args:{'hits':1,'jobs':[row]}));self.assertIn('2 years',jobs[0]['description']);self.assertEqual(jobs[0]['date_confidence'],'low')
    def test_amazon_missing_qualifications(self):
        with self.assertRaises(ValueError):list(a.amazon({'company':'Amazon'},lambda *args:{'hits':1,'jobs':[{'id':'123','title':'Analyst','job_path':'/en/jobs/123','description':'SQL'}]}))
    def test_sponsorship_variants(self):
        for text in ('Authorized to work without current or future sponsorship','Sponsorship now or in the future will not be offered','Not eligible for visa sponsorship'):
            self.assertTrue(sponsorship.signals(text)['negative'],text)
    def test_new_routes_approval_not_assumed(self):
        for name in ('Amazon','SanDisk','Blend360'):
            co=next(x for x in p.COMPANIES if x['company']==name);self.assertFalse(co['approved_for_fetch'])
