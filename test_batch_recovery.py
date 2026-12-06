import unittest
from batch_collect import coverage_flags, recovery_plan
from additional_adapters import pages
from extended_adapters import paginate
class RecoveryTests(unittest.TestCase):
    def test_partial_preserved(self):
        row=coverage_flags({'company':'A','adapter':'workday','status':'partial','error':'timeout','count':3})
        self.assertTrue(row['recovery_required'])
        self.assertEqual(row['pagination_status'],'incomplete')
        self.assertEqual(recovery_plan([row],['B']),[{'company':'A','reason':'timeout','route':'official_web_fallback','preserve_partial':True,'coverage':'unverified'},{'company':'B','reason':'Missing scan outcome','route':'official_web_fallback','preserve_partial':True,'coverage':'unverified'}])
    def test_unverified_scope(self):
        for a in ['public_html','ashby','lever']:
            self.assertTrue(coverage_flags({'company':'A','adapter':a,'status':'listed'})['recovery_required'])
    def test_checked_count(self):
        self.assertFalse(coverage_flags({'company':'A','adapter':'workday','status':'listed'})['recovery_required'])
    def test_empty_not_complete(self):
        self.assertTrue(coverage_flags({'company':'A','adapter':'workday','status':'empty_unverified'})['recovery_required'])
    def test_repeat_and_truncation(self):
        for second in [[('1',{})],[]]:
            with self.assertRaises(ValueError):list(paginate(lambda n:(2,[('1',{})] if n==0 else second)))
    def test_changed_total(self):
        with self.assertRaises(ValueError):list(paginate(lambda n:(2,[('1',{})]) if not n else (3,[('2',{})])))
    def test_pages_repeat(self):
        with self.assertRaises(ValueError):list(pages(lambda *a,**k:{'content':[{'id':'1'}],'totalFound':2},'https://example.com',page_key='content',total_key='totalFound',id_key=lambda r:r['id'],size=1))
if __name__=='__main__':unittest.main()
