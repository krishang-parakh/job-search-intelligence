import sys, unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pipeline as p
import extended_adapters as a
import qa_healthcheck as q

class ExtendedAdapters(unittest.TestCase):
    def co(self,kind,board='fixture'):
        return dict(company='Apple',adapter=kind,board=board,career_url='https://example.invalid/jobs')
    def test_registry_count_and_approval(self):
        self.assertEqual(len(p.COMPANIES),94)
        self.assertEqual(sum(c['adapter'] in q.SUPPORTED for c in p.COMPANIES),74)
        self.assertFalse(any(c['approved_for_fetch'] for c in p.COMPANIES))
    def test_oracle_detail(self):
        co=self.co('oracle','CX')
        with patch.object(p,'http_json',side_effect=[{'items':[{'SiteNumber':'CX'}]},{'items':[{'TotalJobsCount':1,'requisitionList':[{'Id':'123','Title':'Test'}]}]},{'items':[{'Id':'123','Title':'Test','ExternalDescriptionStr':'Description','ExternalQualificationsStr':'Qualification'}]}]):
            rows=list(p.fetch(co))
        self.assertEqual(rows[0]['requisition_id'],'123');self.assertIn('Qualification',rows[0]['description'])
        self.assertEqual(rows[0]['active_status'],'listed')
    def test_oracle_wrong_site(self):
        with patch.object(p,'http_json',return_value={'items':[{'SiteNumber':'OTHER'}]}):
            with self.assertRaisesRegex(ValueError,'directory'):list(p.fetch(self.co('oracle','CX')))
    def test_phenom(self):
        response={'refineSearch':{'totalHits':1,'data':{'jobs':[{'jobSeqNo':'1','reqId':'R1','title':'Test','jobUrl':'/job/1','description':'Desc'}]}}}
        with patch.object(p,'http_json',return_value=response) as f:rows=list(p.fetch(self.co('phenom')))
        self.assertEqual(rows[0]['requisition_id'],'R1');self.assertTrue(f.call_args.kwargs['payload']['jobs'])
    def test_phenom_detail_fallback(self):
        response={'refineSearch':{'totalHits':1,'data':{'jobs':[{'jobSeqNo':'1','title':'Test','jobUrl':'/job/1'}]}}}
        html='<script type="application/ld+json">{"@type":"JobPosting","title":"Test","description":"Desc"}</script>'
        rows=list(a.phenom(self.co('phenom'),lambda *args,**kw:response,request=lambda u:SimpleNamespace(text=html)))
        self.assertEqual(rows[0]['description'],'Desc')
    def test_jibe_paging(self):
        jobs=[{'data':{'id':str(i),'title':'Test','description':'Desc'}} for i in range(101)]
        with patch.object(p,'http_json',side_effect=[{'totalCount':101,'jobs':jobs[:100]},{'totalCount':101,'jobs':jobs[100:]}]) as f:rows=list(p.fetch(self.co('jibe')))
        self.assertEqual(len(rows),101);self.assertEqual(f.call_args.args[1]['page'],2)
    def test_eightfold(self):
        page={'data':{'count':1,'positions':[{'id':'123','name':'Test','positionUrl':'/careers/job/123','locations':['US']}]}}
        with patch.object(p,'http_json',side_effect=[page,{'data':{'jobDescription':'Desc'}}]):rows=list(p.fetch(self.co('eightfold','example.invalid')))
        self.assertEqual(rows[0]['official_url'],'https://example.invalid/careers/job/123')
    def test_cross_host(self):
        with self.assertRaises(ValueError):a.safe_url('https://other.invalid/job','https://example.invalid')
    def test_truncated_pagination(self):
        with self.assertRaisesRegex(ValueError,'Truncated'):list(a.paginate(lambda offset:(2,[('1',{})] if not offset else [])))
    def test_duplicate_pagination(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):list(a.paginate(lambda offset:(2,[('1',{})])))
    def test_cap_not_complete(self):
        with self.assertRaisesRegex(ValueError,'cap'):list(a.paginate(lambda offset:(10000,[])))
    def test_workday_first_page_total_only(self):
        co=dict(self.co('workday','External'),career_url='https://fixture.wd1.myworkdayjobs.com/External')
        detail=lambda i:{'jobPostingInfo':{'jobReqId':str(i),'title':'Test','jobDescription':'Desc'}}
        with patch.object(p,'http_json',side_effect=[{'total':2,'jobPostings':[{'externalPath':'/job/1'}]},detail(1),{'total':0,'jobPostings':[{'externalPath':'/job/2'}]},detail(2)]):rows=list(p.fetch(co))
        self.assertEqual(len(rows),2)
    def test_greenhouse_count_mismatch(self):
        with patch.object(p,'http_json',return_value={'meta':{'total':1},'jobs':[]}):
            with self.assertRaisesRegex(ValueError,'count mismatch'):list(p.fetch(self.co('greenhouse')))
    def test_greenhouse_duplicate(self):
        row={'id':1,'title':'Test','content':'Desc','absolute_url':'https://example.invalid/job'}
        with patch.object(p,'http_json',return_value={'jobs':[row,row]}):
            with self.assertRaisesRegex(ValueError,'duplicate'):list(p.fetch(self.co('greenhouse')))
    def test_lever_qualification_sections(self):
        row={'id':'1','text':'Test','descriptionPlain':'Desc','lists':[{'text':'Requirements','content':'5 years'}],'additionalPlain':'No sponsorship'}
        with patch.object(p,'http_json',return_value=[row]):rows=list(p.fetch(self.co('lever')))
        self.assertIn('5 years',rows[0]['description']);self.assertIn('No sponsorship',rows[0]['description'])
    def test_ashby_url_fallback(self):
        row={'title':'Test','jobUrl':'https://example.invalid/job','descriptionPlain':'Desc'}
        with patch.object(p,'http_json',return_value={'jobs':[row]}):rows=list(p.fetch(self.co('ashby')))
        self.assertEqual(rows[0]['requisition_id'],row['jobUrl'])
    def test_ashby_duplicate(self):
        row={'title':'Test','jobUrl':'https://example.invalid/job'}
        with patch.object(p,'http_json',return_value={'jobs':[row,row]}):
            with self.assertRaisesRegex(ValueError,'duplicate'):list(p.fetch(self.co('ashby')))

if __name__=='__main__':unittest.main()
