import unittest
from datetime import date
from sponsorship import signals, recent_lca, DOL_SOURCE

class SponsorshipTests(unittest.TestCase):
    def test_no_sponsorship(self): self.assertEqual(signals('We will not provide visa sponsorship.')['status'],'restriction_review')
    def test_positive(self): self.assertEqual(signals('We will consider sponsorship.')['status'],'positive_review')
    def test_conflict(self): self.assertEqual(signals('Visa sponsorship is available. No visa sponsorship for this role.')['status'],'conflict_review')
    def test_equal_opportunity_not_positive(self): self.assertEqual(signals('Equal opportunity regardless of immigration status. E-Verify participant.')['status'],'unknown')
    def test_citizen_requirement(self): self.assertTrue(signals('Applicants must be a US citizen.')['negative'])
    def records(self):
        return [dict(CASE_NUMBER='A',EMPLOYER_NAME='Example LLC',SOC_CODE='15-1252',VISA_CLASS='H-1B',CASE_STATUS='Certified',DECISION_DATE='2026-01-01',JOB_TITLE='Software Developer')]
    def search(self,rows,**kw):
        return recent_lca(rows,**{'legal_names':['Example LLC'],'soc_codes':['15-1252'],'as_of':date(2026,12,5),'source_url':DOL_SOURCE,**kw})
    def test_exact_recent_certified(self): self.assertEqual(self.search(self.records())[0]['status'],'historical_lca_review')
    def test_other_employer(self): self.assertEqual(self.search(self.records(),legal_names=['Example Inc']),[])
    def test_other_soc(self): self.assertEqual(self.search(self.records(),soc_codes=['13-1111']),[])
    def test_old_future_withdrawn(self):
        for field,value in [('DECISION_DATE','2020-01-01'),('DECISION_DATE','2027-01-01'),('CASE_STATUS','Certified-Withdrawn'),('VISA_CLASS','E-3')]:
            self.assertEqual(self.search([{**self.records()[0],field:value}]),[])
    def test_duplicate_case(self): self.assertEqual(len(self.search(self.records()*2)),1)
    def test_nonofficial_source(self):
        with self.assertRaises(ValueError):self.search(self.records(),source_url='https://example.org/lca')
