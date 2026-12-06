"""Additional regression tests for repaired implementation. No live endpoints or real contacts."""
import json, os, sys, tempfile, unittest, zipfile, sqlite3
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pipeline as p
import portal_discovery as h
import transport as t

class Plumbing(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name);self.c=p.db(self.path/'qa.db')
    def tearDown(self):self.c.close();self.tmp.cleanup()
    def job(self,**kwargs):
        r=dict(company='Apple',title='Synthetic test',requisition_id='QA1',location='United States',original_posted=p.today().isoformat(),date_confidence='high',active_status='verified_active',active_evidence='fixture',official_url='https://example.invalid/job',description='Synthetic job description')
        r.update(kwargs);return p.ingest(self.c,r)
    def review(self,jid,**kwargs):
        r=dict(job_id=jid,us_eligible='yes',experience_eligible='yes',mandatory_eligible='yes',sponsorship_status='historical',sponsorship_evidence='fixture',date_evidence='fixture',reason='fixture',skills=100,responsibilities=100,achievements=100,experience=100,industry_score=100,education=100,network=50,hiring=50,sponsorship_score=80,freshness_score=100);r.update(kwargs);return p.score(self.c,r)
    def workday(self):return dict(company='Apple',adapter='workday',board='External',career_url='https://fixture.wd1.myworkdayjobs.com/en-US/External',approved_for_fetch=True)
    def detail(self,i):return {'jobPostingInfo':{'jobReqId':str(i),'title':'Fixture','jobDescription':'Description','location':'US'}}
    def test_workday_multiple_pages(self):
        rows=[{'title':'Fixture','externalPath':f'/job/{i}'} for i in range(21)]
        responses=[{'total':21,'jobPostings':rows[:20]}]+[self.detail(i) for i in range(20)]+[{'total':21,'jobPostings':rows[20:]}]+[self.detail(20)]
        with patch.object(p,'http_json',side_effect=responses) as f:
            result=list(p.fetch(self.workday()))
        self.assertEqual(len(result),21);self.assertEqual(f.call_args_list[21].kwargs['payload']['offset'],20);self.assertTrue(all(x['date_confidence']=='unknown' for x in result))
    def test_workday_short_page(self):
        with patch.object(p,'http_json',side_effect=[{'total':2,'jobPostings':[{'title':'a','externalPath':'/job/a'}]},self.detail(1),{'total':2,'jobPostings':[]}]):
            with self.assertRaisesRegex(ValueError,'prematurely'):list(p.fetch(self.workday()))
    def test_workday_duplicate_page(self):
        page={'total':2,'jobPostings':[{'title':'a','externalPath':'/job/a'}]}
        with patch.object(p,'http_json',side_effect=[page,self.detail(1),page]):
            with self.assertRaisesRegex(ValueError,'duplicate'):list(p.fetch(self.workday()))
    def test_workday_missing_detail(self):
        with patch.object(p,'http_json',side_effect=[{'total':1,'jobPostings':[{'title':'a','externalPath':'/job/a'}]},{'jobPostingInfo':{}}]):
            with self.assertRaisesRegex(ValueError,'Missing'):list(p.fetch(self.workday()))
    def test_workday_invalid_host(self):
        with patch.object(p,'http_json') as f:
            with self.assertRaises(ValueError):list(p.fetch(dict(self.workday(),career_url='https://example.invalid')))
            f.assert_not_called()
    def test_reporting_not_before_delivery(self):
        jid=self.job();self.assertEqual(self.review(jid)['queue'],'new_qualifying');self.assertEqual(self.review(jid)['queue'],'new_qualifying');p.mark_reported(self.c,[jid]);self.assertEqual(self.review(jid)['queue'],'previously_reported')
    def test_reporting_survives_reopen(self):
        jid=self.job();self.review(jid);p.mark_reported(self.c,[jid]);self.c.close();self.c=p.db(self.path/'qa.db');self.assertEqual(self.review(jid)['queue'],'previously_reported')
    def test_reporting_idempotent(self):
        jid=self.job();self.review(jid);p.mark_reported(self.c,[jid,jid]);p.mark_reported(self.c,[jid]);self.assertEqual(self.c.execute('select count(*) from reported').fetchone()[0],1)
    def test_bad_report_batch_atomic(self):
        jid=self.job();self.review(jid)
        with self.assertRaises(ValueError):p.mark_reported(self.c,[jid,'bad'])
        self.assertEqual(self.c.execute('select count(*) from reported').fetchone()[0],0)
    def test_repost_event_not_repeated(self):
        jid=self.job(original_posted=(p.today()-timedelta(days=30)).isoformat(),reposted_on=p.today().isoformat());self.assertEqual(self.review(jid)['queue'],'reposted');p.mark_reported(self.c,[jid]);self.assertEqual(self.review(jid)['queue'],'previously_reported_repost')
    def test_future_original_repost_rejected(self):
        jid=self.job(original_posted=(p.today()+timedelta(days=1)).isoformat(),reposted_on=p.today().isoformat());self.assertEqual(self.review(jid)['queue'],'verification')
    def test_closed_vacancy_not_qualified(self):
        jid=self.job();self.review(jid);self.job(active_status='closed');self.assertEqual(self.review(jid)['queue'],'verification')
    def test_changed_req_id_review(self):
        a=self.job();self.review(a);b=self.job(requisition_id='QA2');self.assertNotEqual(a,b);self.assertEqual(self.review(b)['queue'],'verification');self.assertEqual(self.review(a)['queue'],'verification')
    def test_score_nan(self):
        with self.assertRaises(ValueError):self.review(self.job(),skills=float('nan'))
    def test_scan_resume(self):
        co=p.COMPANIES[:2];self.c.execute('INSERT INTO runs VALUES (?,?,?,NULL)',('fixture',p.now(),0));p.upsert(self.c,'coverage',p.COVER_FIELDS,dict(run_id='fixture',company=co[0]['company'],coverage='Not Started'),['run_id','company']);self.c.commit()
        with patch.object(p,'COMPANIES',co),patch.object(p,'fetch') as f:r=p.scan(self.c,False,'fixture');f.assert_not_called()
        self.assertEqual(r['coverage'],{'Not Started':2});self.assertIsNotNone(self.c.execute('select completed_at from runs').fetchone()[0])
    def test_dry_runs_do_not_create_jobs(self):
        for _ in range(2):p.scan(self.c)
        self.assertEqual(self.c.execute('select count(*) from coverage').fetchone()[0],188);self.assertEqual(self.c.execute('select count(*) from jobs').fetchone()[0],0)
    def test_unknown_count_not_zero(self):
        p.scan(self.c);self.assertEqual(self.c.execute('select distinct count from coverage').fetchall()[0][0],'')
    def test_sheets_idempotent(self):
        tab='Discovered Jobs';row=['id']+['']*(len(p.TABS[tab])-1);self.assertEqual(p.plan_sheet_rows(tab,[p.TABS[tab],row],[row])['updates'],[]);self.assertEqual(p.plan_sheet_rows(tab,[p.TABS[tab],row],[row])['appends'],[])
    def test_sheet_duplicate_existing(self):
        tab='Discovered Jobs';row=['id']+['']*(len(p.TABS[tab])-1)
        with self.assertRaisesRegex(ValueError,'Duplicate'):p.plan_sheet_rows(tab,[p.TABS[tab],row,row],[row])
    def test_sheet_duplicate_incoming(self):
        tab='Discovered Jobs';row=['id']+['']*(len(p.TABS[tab])-1)
        with self.assertRaisesRegex(ValueError,'duplicate'):p.plan_sheet_rows(tab,[p.TABS[tab]],[row,row])
    def test_sheet_header_mismatch(self):
        with self.assertRaises(ValueError):p.plan_sheet_rows('Discovered Jobs',[['wrong']],[])
    def test_sheet_application_edit_preserved(self):
        tab='Applications and Outcomes';old=['id','job','date','resume','referral','interview','next','notes'];new=old.copy();new[5]='applied';plan=p.plan_sheet_rows(tab,[p.TABS[tab],old],[new]);self.assertFalse(plan['updates']);self.assertFalse(plan['appends'])
    def test_sheet_registry_edit_preserved(self):
        tab='Target Companies';old=['Apple']+['']*7;new=old.copy();new[2]='https://example.invalid';self.assertFalse(p.plan_sheet_rows(tab,[p.TABS[tab],old],[new])['updates'])
    def test_sheet_composite_log_key(self):
        tab='Research Logs';a=['run','A']+['']*6;b=['run','B']+['']*6;self.assertEqual(p.plan_sheet_rows(tab,[p.TABS[tab],a],[a,b])['appends'],[b])
    def test_jsonld_nested(self):
        raw='<script type="application/ld+json">'+json.dumps({'@graph':[{'@type':'JobPosting','title':'Example','identifier':{'value':'Q1'},'description':'description'}]})+'</script>';result=list(h.parse_detail(raw,'https://example.invalid/job','Apple'));self.assertEqual(result[0]['requisition_id'],'Q1');self.assertEqual(result[0]['date_confidence'],'low')
    def test_html_discovery_pages(self):
        detail='<script type="application/ld+json">{"@type":"JobPosting","title":"Test","description":"Desc"}</script>'
        pages={'https://example.invalid/jobs':'<a href="/job/1">One</a><a href="/jobs?page=2" rel="next">Next</a><a href="https://other.invalid/job/3">Other</a>','https://example.invalid/jobs?page=2':'<a href="/job/2">Two</a>','https://example.invalid/job/1':detail,'https://example.invalid/job/2':detail}
        co=dict(company='Apple',career_url='https://example.invalid/jobs',job_link_regex=r'^/job/',next_selector='a[rel="next"]');self.assertEqual(len(list(h.discover(co,get=lambda u:SimpleNamespace(text=pages[u])))),2)
    def test_html_shell_not_zero(self):
        with self.assertRaises(ValueError):list(h.discover(dict(company='Apple',career_url='https://example.invalid/jobs',job_link_regex=r'^/job/'),get=lambda _:SimpleNamespace(text='Loading jobs...')))
    def test_html_cycle(self):
        with self.assertRaisesRegex(ValueError,'cycle'):
            list(h.discover(dict(company='Apple',career_url='https://example.invalid/jobs',job_link_regex=r'^/job/',next_selector='a[rel="next"]'),get=lambda _:SimpleNamespace(text='<a rel="next" href="/jobs">Next</a>')))
    def test_robots_denial(self):
        rule=Mock();rule.can_fetch.return_value=False
        with patch.object(t,'robots',return_value=rule),patch('requests.request') as f:
            with self.assertRaises(PermissionError):t.public_request('https://example.invalid/job')
            f.assert_not_called()
    def test_rate_limit_bounded(self):
        resp=Mock(status_code=429,headers={'Retry-After':'3600'})
        with patch.object(t,'robots',return_value=None),patch('requests.request',return_value=resp) as f,patch.object(t.time,'sleep') as delay:
            with self.assertRaisesRegex(RuntimeError,'longer'):t.public_request('https://example.invalid/job')
            self.assertEqual(f.call_count,1);delay.assert_not_called()
    def test_retry_then_success(self):
        a=Mock(status_code=503,headers={});b=Mock(status_code=200,content=b'{}')
        with patch.object(t,'robots',return_value=None),patch('requests.request',side_effect=[a,b]) as f,patch.object(t.time,'sleep'):
            self.assertIs(t.public_request('https://example.invalid/job'),b);self.assertEqual(f.call_count,2)
    def test_redirect_requires_review(self):
        resp=Mock(status_code=302,headers={'Location':'https://other.invalid/'})
        with patch.object(t,'robots',return_value=None),patch('requests.request',return_value=resp):
            with self.assertRaisesRegex(RuntimeError,'Redirect'):t.public_request('https://example.invalid/job')
    def test_linkedin_zip_and_alias(self):
        z=self.path/'connections.zip'
        with zipfile.ZipFile(z,'w') as f:f.writestr('Connections.csv','Notes\nFirst Name,Last Name,Company,Position,URL\nA,B,Amazon Web Services,Engineer,https://example.invalid/a\nA,B,Amazon Web Services,Engineer,https://example.invalid/a\n')
        with patch.object(p,'DATA',self.path):self.assertEqual(p.match_connections(z),1)
        self.assertEqual(json.loads((self.path/'connection_matches.json').read_text())[0]['company'],'Amazon')

if __name__=='__main__':unittest.main()
