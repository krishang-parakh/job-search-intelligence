"""Manual diagnostics. Default is offline; no paid integrations, application or messaging actions."""
import argparse, collections, json, subprocess, sys
from pathlib import Path
from urllib.parse import urlparse, urljoin
from urllib.robotparser import RobotFileParser
ROOT=Path(__file__).resolve().parent
AGENT='JobSearchIntelligenceQA/2.0'
SUPPORTED={'greenhouse','ashby','lever','workday','public_html','smartrecruiters','amazon','oracle','phenom','jibe','eightfold'}
JSON_FEEDS={'greenhouse','ashby','lever'}

def checked_get(url, session):
    """Conservative HTTP-only probe; require robots guidance; no auth, bypass or retry storms."""
    for _ in range(5):
        u=urlparse(url)
        if u.scheme!='https' or not u.hostname: raise ValueError('HTTPS URL required')
        rp=RobotFileParser(); robots=session.get(f'{u.scheme}://{u.netloc}/robots.txt',timeout=10,allow_redirects=False)
        if robots.status_code==200:
            rp.parse(robots.text.splitlines())
            if not rp.can_fetch(AGENT,url): raise PermissionError('robots.txt disallows probe')
        elif robots.status_code not in (404,410): raise PermissionError('robots.txt unavailable; manual review required')
        response=session.get(url,timeout=15,allow_redirects=False)
        if 300<=response.status_code<400:
            if not response.headers.get('Location'): raise ValueError('Redirect without location')
            url=urljoin(url,response.headers['Location']);continue
        response.raise_for_status();return response
    raise ValueError('Redirect cap reached')

def probe(co):
    import requests
    from bs4 import BeautifulSoup
    with requests.Session() as s:
        s.headers.update({'User-Agent':AGENT,'Accept':'text/html,application/json'})
        a,b=co['adapter'],co.get('board','');url=co.get('feed_url') or co['career_url']
        # One feed request only; never interpret a successful sample as exhaustive coverage.
        if a=='greenhouse':url=f'https://boards-api.greenhouse.io/v1/boards/{b}/jobs?content=true'
        elif a=='ashby':url=f'https://api.ashbyhq.com/posting-api/job-board/{b}'
        elif a=='lever':url=f'https://api.lever.co/v0/postings/{b}?mode=json&limit=100&skip=0'
        if a in ('workday','smartrecruiters','amazon','oracle','phenom','jibe','eightfold'):
            # Use the actual collector and consume one detail only. Never certify pagination from a sample.
            from pipeline import fetch
            stream=fetch(co)
            try: job=next(stream,None)
            finally: stream.close()
            return {'status':'FEED_SAMPLE_READABLE' if job else 'EMPTY_FEED_UNVERIFIED','sample_count':1 if job else 0,'tested_url':url,'exhaustive':False}
        resp=checked_get(url,s)
        if a in JSON_FEEDS:
            data=resp.json(); jobs=data if a=='lever' else data.get('jobs')
            if not isinstance(jobs,list):raise ValueError('Invalid feed schema')
            if a=='ashby':jobs=[j for j in jobs if j.get('isListed') is not False]
            missing=[]
            for j in jobs[:3]:
                fields={'title':j.get('title') or j.get('text'),'id':j.get('id'),'url':j.get('absolute_url') or j.get('jobUrl') or j.get('hostedUrl'),'description':j.get('content') or j.get('descriptionPlain') or j.get('descriptionHtml') or j.get('description')}
                missing.extend(k for k,v in fields.items() if not v)
            return {'status':'FEED_SAMPLE_INCOMPLETE' if missing else 'FEED_SAMPLE_READABLE' if jobs else 'EMPTY_FEED_UNVERIFIED','sample_count':len(jobs),'missing_fields':sorted(set(missing)),'tested_url':resp.url,'exhaustive':False}
        soup=BeautifulSoup(resp.text,'html.parser')
        text=' '.join(soup.stripped_strings).lower()
        if not text:status='EMPTY_CONTENT'
        elif '${pagestatedata' in text or 'loading jobs' in text or 'enable javascript' in text:status='JS_PLACEHOLDER'
        else:status='HTML_READABLE_NOT_PARSED'
        return {'status':status,'tested_url':resp.url,'exhaustive':False}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--live',action='store_true',help='Only probe employers explicitly approved in config; check site terms first');ap.add_argument('--company',action='append');ap.add_argument('--output',type=Path,default=ROOT/'data'/'qa_healthcheck.json');ap.add_argument('--skip-unit-tests',action='store_true');args=ap.parse_args()
    companies=json.loads((ROOT/'config/companies.json').read_text());rules=json.loads((ROOT/'config/rules.json').read_text());names=[c['company'].casefold() for c in companies]
    checks={'registry_81_unique':len(companies)==len(set(names))==81,'https_urls':all(urlparse(c.get('career_url') or '').scheme=='https' and urlparse(c['career_url']).hostname for c in companies),'fit_weights':sum(rules['fit_weights'].values())==100,'priority_weights':sum(rules['priority_weights'].values())==100,'manual_only':rules.get('manual_only') is True,'paid_services_disabled':rules.get('paid_services') is False,'pipeline_present':(ROOT/'pipeline.py').is_file()}
    rows=[]
    for co in companies:
        if args.company and co['company'] not in args.company:continue
        row={'company':co['company'],'career_url':co['career_url'],'adapter':co['adapter'],'parser_implemented':co['adapter'] in SUPPORTED,'approved_for_fetch':co['approved_for_fetch'],'exhaustive':False}
        if not args.live:row['status']='NOT_STARTED_OFFLINE'
        elif not co['approved_for_fetch']:row['status']='NOT_STARTED_UNAPPROVED'
        else:
            try:row.update(probe(co))
            except Exception as e:row.update(status='BLOCKED_OR_FAILED',error_type=type(e).__name__)
        rows.append(row)
    code=None
    if not args.skip_unit_tests and checks['pipeline_present']:
        code=subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-v'],cwd=ROOT).returncode
    out={'checks':checks,'unit_test_exit_code':code,'status_counts':dict(collections.Counter(r['status'] for r in rows)),'full_coverage_verified':0,'companies':rows}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(out,indent=2)+'\n');print(json.dumps({k:v for k,v in out.items() if k!='companies'},indent=2));print('Full report:',args.output)
    ready=all(checks.values()) and code==0 and bool(rows) and all(r['exhaustive'] for r in rows)
    return 0 if ready else 1
if __name__=='__main__':raise SystemExit(main())
