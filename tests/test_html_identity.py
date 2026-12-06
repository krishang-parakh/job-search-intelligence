import json, unittest
from portal_discovery import parse_detail

class HTMLIdentityTests(unittest.TestCase):
    def test_missing_identifier_uses_explicit_url_identity(self):
        for identifier in (None, {}, '', {'value':None}):
            data={'@type':'JobPosting','title':'Fixture','description':'Test','identifier':identifier}
            html='<script type="application/ld+json">'+json.dumps(data)+'</script>'
            job=list(parse_detail(html,'https://example.invalid/jobs/123#details','Apple'))[0]
            self.assertEqual(job['requisition_id'],'url:https://example.invalid/jobs/123')
            self.assertEqual(job['active_status'],'listed')
