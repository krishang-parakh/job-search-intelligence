"""Optional, explicit single-public-job-page JSON-LD capture. No login or CAPTCHA bypass.
Install playwright separately and run only on websites that permit automated access.
Output is a discovery candidate; it is NOT verified active or fresh.
"""
import argparse,csv,json
from pathlib import Path
from urllib.parse import urlparse
from pipeline import COMP,JOB_FIELDS,DATA

def job_objects(obj):
    if isinstance(obj,list):
        for x in obj:yield from job_objects(x)
    elif isinstance(obj,dict):
        typ=obj.get('@type',[]);typ=[typ] if isinstance(typ,str) else typ
        if 'JobPosting' in typ:yield obj
        for x in obj.values():
            if isinstance(x,(dict,list)):yield from job_objects(x)

def main():
    p=argparse.ArgumentParser();p.add_argument('company',choices=list(COMP));p.add_argument('url');p.add_argument('--permitted',action='store_true');a=p.parse_args()
    if not a.permitted:raise SystemExit('Confirm that automated access is permitted with --permitted')
    if urlparse(a.url).scheme!='https':raise SystemExit('HTTPS job URL required')
    from playwright.sync_api import sync_playwright
    rows=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=False);page=browser.new_page()
        response=page.goto(a.url,wait_until='domcontentloaded',timeout=30000)
        if response is None or response.status>=400:raise SystemExit('Page unavailable; do not bypass restrictions')
        print('Review the page in the browser. Handle ordinary consent if permitted. If blocked, exit.')
        input('Press Enter to capture public JobPosting metadata: ')
        for raw in page.locator('script[type="application/ld+json"]').all_text_contents():
            try:obj=json.loads(raw)
            except ValueError:continue
            for j in job_objects(obj):
                req=j.get('identifier',{});req=req.get('value','') if isinstance(req,dict) else str(req)
                rows.append(dict(company=a.company,title=j.get('title',''),requisition_id=req,official_url=page.url,source_url=page.url,location=json.dumps(j.get('jobLocation',[])),description=j.get('description',''),original_posted=j.get('datePosted',''),date_confidence='low',active_status='unverified',source_kind='public_jsonld'))
        browser.close()
    dest=DATA/'browser_candidates.csv'
    with dest.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=JOB_FIELDS);w.writeheader();w.writerows(rows)
    print(f'{len(rows)} candidates saved to {dest}; verify employer, date and active status before review.')
if __name__=='__main__':main()
