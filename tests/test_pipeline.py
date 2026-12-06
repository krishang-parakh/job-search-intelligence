import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pipeline as p
class Tests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.c=p.db(Path(self.tmp.name)/'test.db')
 def tearDown(self):self.c.close();self.tmp.cleanup()
 def job(self,**changes):return p.ingest(self.c,dict(company='Apple',title='SYNTHETIC QA FIXTURE',requisition_id='TEST-1',location='US',original_posted=p.today().isoformat(),date_confidence='high',active_status='verified_active',active_evidence='synthetic',official_url='https://example.invalid/test',description='sample',**changes))
 def review(self,j,**changes):
  r=dict(job_id=j,us_eligible='yes',experience_eligible='yes',mandatory_eligible='yes',sponsorship_status='historical',sponsorship_evidence='synthetic evidence',date_evidence='synthetic date',reason='synthetic reason',skills=100,responsibilities=100,achievements=100,experience=100,industry_score=100,education=100,network=50,hiring=50,sponsorship_score=80,freshness_score=100);r.update(changes);return p.score(self.c,r)
 def test_dedup(self):self.assertEqual(self.job(),self.job());self.assertEqual(self.c.execute('select count(*) from jobs').fetchone()[0],1)
 def test_fit_gate(self):self.assertEqual(self.review(self.job(),skills=0)['queue'],'excluded')
 def test_sponsorship_gate(self):self.assertEqual(self.review(self.job(),sponsorship_status='incompatible')['queue'],'excluded')
 def test_unknown_gate(self):self.assertEqual(self.review(self.job(),sponsorship_status='unknown')['queue'],'verification')
 def test_main(self):self.assertEqual(self.review(self.job())['queue'],'new_qualifying')
 def test_dry_run(self):self.assertEqual(p.scan(self.c)['coverage'],{'Not Started':len(p.COMPANIES)})
 def test_unknown_signal(self):self.assertEqual(self.review(self.job(),sponsorship_score='')['priority_score'],'')
if __name__=='__main__':unittest.main()
