import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import pipeline as p
from evidence_batch import run_batch

class EvidenceBatch(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.c=p.db(self.root/'qa.db')
        self.url='https://example.invalid/job'
    def tearDown(self):self.c.close();self.tmp.cleanup()
    def batch(self):
        j=dict(company='Apple',title='SYNTHETIC',requisition_id='Q1',location='US',description='Fixture description',original_posted=p.today().isoformat(),date_confidence='high',active_status='verified_active',official_url=self.url,source_url=self.url,active_evidence=self.url)
        r=dict(us_eligible='yes',experience_eligible='yes',mandatory_eligible='yes',sponsorship_status='confirmed',sponsorship_evidence=self.url,date_evidence=self.url,reason='fixture',skills=100,responsibilities=100,achievements=100,experience=100,industry_score=100,education=100,network='',hiring='',sponsorship_score=100,freshness_score=100)
        return dict(as_of=p.today().isoformat(),jobs=[dict(job=j,review=r)],coverage=[dict(company='Apple',coverage='Partial',detail='sample',source_url=self.url)])
    def test_two_runs(self):
        b=self.batch();a=run_batch(self.c,b);self.assertEqual(a['queues'],{'new_qualifying':1});self.assertEqual(a['employers_not_started'],80)
        jid=self.c.execute('select job_id from jobs').fetchone()[0];p.mark_reported(self.c,[jid]);self.c.close();self.c=p.db(self.root/'qa.db')
        second=run_batch(self.c,b);self.assertEqual(second['queues'],{'previously_reported':1});self.assertEqual(self.c.execute('select count(*) from jobs').fetchone()[0],1)
        with patch.object(p,'DATA',self.root):r=p.report(self.c)
        self.assertFalse(r['coverage_complete']);self.assertFalse(r['new_jobs']);self.assertEqual(len(r['coverage']),81)
    def test_no_complete_claim(self):
        b=self.batch();b['coverage'][0]['coverage']='Complete'
        with self.assertRaises(ValueError):run_batch(self.c,b)
    def test_invalid_sponsor_evidence(self):
        b=self.batch();b['jobs'][0]['review']['sponsorship_evidence']='guess'
        with self.assertRaises(ValueError):run_batch(self.c,b)
    def test_invalid_date_evidence(self):
        b=self.batch();b['jobs'][0]['review']['date_evidence']=''
        with self.assertRaises(ValueError):run_batch(self.c,b)
    def test_bad_batch_atomic(self):
        b=self.batch();b['jobs'].append(dict(job={**b['jobs'][0]['job'],'requisition_id':'Q2','title':'Other'},review={**b['jobs'][0]['review'],'skills':101}))
        with self.assertRaises(ValueError):run_batch(self.c,b)
        for table in ('jobs','reviews','runs','coverage'):self.assertEqual(self.c.execute('select count(*) from '+table).fetchone()[0],0)
    def test_stale_capture(self):
        b=self.batch();b['as_of']='2020-01-01'
        with self.assertRaises(ValueError):run_batch(self.c,b)
    def test_duplicate_capture(self):
        b=self.batch();b['jobs']*=2
        with self.assertRaises(ValueError):run_batch(self.c,b)
    def test_unknown_sponsorship_verification(self):
        b=self.batch();b['jobs'][0]['review'].update(sponsorship_status='unknown',sponsorship_evidence='');self.assertEqual(run_batch(self.c,b)['queues'],{'verification':1})

if __name__=='__main__':unittest.main()
