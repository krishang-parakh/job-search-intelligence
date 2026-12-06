"""Opt-in employer-specific HTML link discovery, bounded pagination and JSON-LD extraction.
No generic claim of full career coverage. Requires site-specific selectors and validated permission.
"""
import json,re
from urllib.parse import urlsplit,urljoin,urldefrag
from bs4 import BeautifulSoup
from transport import public_request

def objects(obj):
    if isinstance(obj,list):
        for x in obj:yield from objects(x)
    elif isinstance(obj,dict):
        typ=obj.get('@type',[]);typ=[typ] if isinstance(typ,str) else typ
        if 'JobPosting' in typ:yield obj
        for x in obj.values():
            if isinstance(x,(dict,list)):yield from objects(x)

def parse_detail(html,url,company):
    soup=BeautifulSoup(html,'html.parser');seen=set()
    for tag in soup.select('script[type="application/ld+json"]'):
        try:data=json.loads(tag.get_text())
        except ValueError:continue
        for j in objects(data):
            req=j.get('identifier') or '';req=req.get('value','') if isinstance(req,dict) else str(req)
            req=str(req or '').strip() or 'url:'+urldefrag(url).url
            key=(req,j.get('title'))
            if not j.get('title') or not j.get('description') or key in seen:continue
            seen.add(key)
            yield dict(company=company,title=j['title'],requisition_id=req,location=json.dumps(j.get('jobLocation',[])),employment_type=str(j.get('employmentType','')),official_url=url,source_url=url,description=j['description'],original_posted=j.get('datePosted',''),date_confidence='low',active_status='listed',active_evidence=url,source_kind='public_jsonld')

def discover(co,get=public_request):
    start=co.get('feed_url') or co['career_url'];host=urlsplit(start).netloc
    pattern=co.get('job_link_regex');next_selector=co.get('next_selector')
    if not pattern:raise ValueError('Site-specific job-link regex required')
    pages=set();jobs=set();failures=0;page=start;limit=min(int(co.get('max_pages',30)),100)
    def safe(href,base):
        result=urldefrag(urljoin(base,href)).url
        return result if urlsplit(result).scheme=='https' and urlsplit(result).netloc==host else None
    while page:
        if page in pages or len(pages)>=limit:raise ValueError('Pagination cycle or cap; source incomplete')
        pages.add(page);soup=BeautifulSoup(get(page).text,'html.parser');found=0
        for a in soup.select('a[href]'):
            link=safe(a['href'],page)
            if not link or not re.search(pattern,urlsplit(link).path):continue
            found+=1
            if link in jobs:continue
            jobs.add(link)
            if len(jobs)>1000:raise ValueError('Detail cap; source incomplete')
            records=list(parse_detail(get(link).text,link,co['company']))
            if not records:
                failures+=1
                continue
            yield from records
        nxt=soup.select_one(next_selector) if next_selector else None
        if not found and not nxt:raise ValueError('No job links; empty/JS shell not verified')
        if nxt:
            page=safe(nxt.get('href',''),page)
            if not page:raise ValueError('Unsupported pagination URL')
        else:page=None
    if failures:raise ValueError(f'{failures} job detail(s) lack usable structured metadata; source incomplete')
