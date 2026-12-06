import unittest,json
from types import SimpleNamespace
from portal_discovery import discover
class PartialHTMLTests(unittest.TestCase):
    def test_bad_detail_does_not_hide_next_valid_job(self):
        base='https://example.invalid'
        data={'@type':'JobPosting','title':'Fixture','description':'Description','identifier':{'value':'2'}}
        pages={'/jobs':'<a href="/job/1">One</a><a href="/job/2">Two</a>','/job/1':'<p>No structured record</p>','/job/2':'<script type="application/ld+json">'+json.dumps(data)+'</script>'}
        co={'company':'Fixture','career_url':base+'/jobs','job_link_regex':r'^/job/\d+$'}
        stream=discover(co,get=lambda url:SimpleNamespace(text=pages[url[len(base):]]))
        self.assertEqual(next(stream)['requisition_id'],'2')
        with self.assertRaisesRegex(ValueError,'source incomplete'):next(stream)
