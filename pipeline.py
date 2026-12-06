"""Local, manual-only job intelligence pipeline. No applications or messaging."""
from __future__ import annotations
import argparse, csv, hashlib, html, json, os, re, sqlite3, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'; CONFIG=ROOT/'config'; DATA.mkdir(exist_ok=True)
RULES=json.loads((CONFIG/'rules.json').read_text()); COMPANIES=json.loads((CONFIG/'companies.json').read_text())
COMP={r['company']:r for r in COMPANIES}
TZ=ZoneInfo(RULES['timezone'])
JOB_FIELDS=['job_id','company','industry','requisition_id','title','location','employment_type','department','official_url','source_url','original_posted','date_confidence','first_seen','last_seen','reposted_on','active_status','active_evidence','source_kind','description_hash','description']
REVIEW_FIELDS=['job_id','us_eligible','experience_eligible','mandatory_eligible','sponsorship_status','sponsorship_evidence','date_evidence','skills','responsibilities','achievements','experience','industry_score','education','network','hiring','sponsorship_score','freshness_score','reason','gaps','resume_positioning','resume_changes','reviewed_on','fit_score','priority_score','queue']
COVER_FIELDS=['run_id','company','attempted_at','adapter','coverage','count','detail','source_url']
CONTACT_FIELDS=['contact_id','job_id','company','name','title','linkedin_url','professional_email','classification','confidence','evidence','outreach_draft']
APPLICATION_FIELDS=['application_id','job_id','applied_on','resume_version','method','status','next_action','notes']
INTEL_FIELDS=['event_id','company','industry','event_date','published_date','source_url','summary','relevance','action']
COMP_FIELDS=['company','industry','career_url','adapter','board','approved_for_fetch','legacy','notes']
TABS={'Target Companies':COMP_FIELDS,'Discovered Jobs':JOB_FIELDS[:-1],'Matched Opportunities':REVIEW_FIELDS,'Research Logs':COVER_FIELDS,'Recruiters and Referrals':CONTACT_FIELDS,'Applications and Outcomes':APPLICATION_FIELDS,'Hiring Intelligence':INTEL_FIELDS}

def now(): return datetime.now(TZ).isoformat(timespec='seconds')
def today(): return datetime.now(TZ).date()
def db(path=None):
    c=sqlite3.connect(path or DATA/'jobs.db'); c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA journal_mode=WAL')
    for table,fields,key in [('jobs',JOB_FIELDS,['job_id']),('reviews',REVIEW_FIELDS,['job_id']),('coverage',COVER_FIELDS,['run_id','company']),('contacts',CONTACT_FIELDS,['contact_id']),('applications',APPLICATION_FIELDS,['application_id']),('intel',INTEL_FIELDS,['event_id'])]:
        c.execute(f'CREATE TABLE IF NOT EXISTS {table} ('+','.join(f'"{f}" TEXT' for f in fields)+',PRIMARY KEY ('+','.join(key)+'))')
    c.execute('CREATE TABLE IF NOT EXISTS observations (job_id TEXT, seen_at TEXT, payload TEXT, PRIMARY KEY(job_id,seen_at))')
    c.execute('CREATE TABLE IF NOT EXISTS reported (job_id TEXT PRIMARY KEY, reported_at TEXT NOT NULL)')
    c.commit(); return c

def upsert(c,table,fields,rec,keys):
    c.execute(f'INSERT INTO {table} ('+','.join(fields)+') VALUES ('+','.join('?' for _ in fields)+') ON CONFLICT ('+','.join(keys)+') DO UPDATE SET '+','.join(f'{f}=excluded.{f}' for f in fields if f not in keys),[str(rec.get(f,'')) if rec.get(f,'') is not None else '' for f in fields])

def clean(s):
    from bs4 import BeautifulSoup
    return ' '.join(BeautifulSoup(html.unescape(str(s or '')),'html.parser').get_text(' ',strip=True).split())
def sha(s):return hashlib.sha256(str(s).encode()).hexdigest()
def job_key(company,req,title,location,department,description):
    return sha(company.casefold()+'|'+(str(req).casefold() if req else '|'.join(str(v).casefold().strip() for v in (title,location,department,sha(description)))))[:24]
def dateonly(v):
    try:return datetime.fromisoformat(str(v).replace('Z','+00:00')).date().isoformat()
    except (ValueError,TypeError):return ''
def ingest(c,r):
    company=r.get('company'); title=str(r.get('title','')).strip()
    if company not in COMP or not title: raise ValueError('Unknown employer or empty title')
    description=clean(r.get('description')); req=str(r.get('requisition_id') or '')
    jid=job_key(company,req,title,r.get('location',''),r.get('department',''),description)
    old=c.execute('SELECT * FROM jobs WHERE job_id=?',(jid,)).fetchone(); stamp=now()
    row={k:r.get(k,'') for k in JOB_FIELDS}; row.update(job_id=jid,industry=COMP[company]['industry'],title=title,requisition_id=req,description=description,description_hash=sha(description),first_seen=old['first_seen'] if old else stamp,last_seen=stamp,original_posted=dateonly(r.get('original_posted')),reposted_on=dateonly(r.get('reposted_on')),active_status=r.get('active_status') or 'unverified',date_confidence=r.get('date_confidence') or 'unknown')
    if not row['original_posted']:row['date_confidence']='unknown'
    # Preserve original date when later source omits it; contradictions enter review.
    if old and old['original_posted']:
        if row['original_posted'] and old['original_posted']!=row['original_posted']:
            row['date_confidence']='low'
        elif not row['original_posted']:
            row['original_posted']=old['original_posted'];row['date_confidence']=old['date_confidence']
        row['original_posted']=min(filter(None,[old['original_posted'],row['original_posted']]))
    upsert(c,'jobs',JOB_FIELDS,row,['job_id'])
    if old and any(old[k]!=row[k] for k in ('description_hash','location','title','original_posted','date_confidence','active_status','reposted_on','active_evidence')):
        c.execute("UPDATE reviews SET queue='needs_reverification', priority_score='' WHERE job_id=?",(jid,))
    c.execute('INSERT OR REPLACE INTO observations VALUES (?,?,?)',(jid,stamp,json.dumps(row)))
    return jid

def http_json(url,params=None,payload=None):
    import requests
    response=requests.request('POST' if payload is not None else 'GET',url,params=params,json=payload,headers={'User-Agent':'JobSearchIntelligence/2.0 personal research; contact site owner for access policy','Accept':'application/json'},timeout=25)
    response.raise_for_status(); return response.json()

def fetch(company):
    n=company['company']; a=company['adapter']; b=company['board']; url=company['career_url']
    if a=='greenhouse':
        api=f'https://boards-api.greenhouse.io/v1/boards/{b}/jobs'; raw=http_json(api,{'content':'true'})
        if not isinstance(raw.get('jobs'),list):raise ValueError('Invalid Greenhouse response')
        for j in raw['jobs']:
            yield dict(company=n,requisition_id=str(j.get('requisition_id') or j['id']),title=j['title'],location=j.get('location',{}).get('name',''),official_url=j.get('absolute_url'),source_url=api,description=j.get('content'),original_posted='',date_confidence='unknown',active_status='listed',active_evidence=api,source_kind='greenhouse')
    elif a=='lever':
        api=f'https://api.lever.co/v0/postings/{b}'; skip=0
        while True:
            raw=http_json(api,{'mode':'json','limit':100,'skip':skip})
            if not isinstance(raw,list):raise ValueError('Invalid Lever response')
            for j in raw:
                yield dict(company=n,requisition_id=j['id'],title=j['text'],location=j.get('categories',{}).get('location',''),department=j.get('categories',{}).get('department',''),employment_type=j.get('categories',{}).get('commitment',''),official_url=j.get('hostedUrl'),source_url=api,description=j.get('descriptionPlain') or j.get('description'),active_status='listed',active_evidence=api,source_kind='lever')
            if len(raw)<100:break
            skip+=len(raw)
            if skip>=10000:raise ValueError('Pagination cap reached; review manually')
    elif a=='ashby':
        api=f'https://api.ashbyhq.com/posting-api/job-board/{b}'; raw=http_json(api)
        if not isinstance(raw.get('jobs'),list):raise ValueError('Invalid Ashby response')
        for j in raw['jobs']:
            if j.get('isListed') is False:continue
            yield dict(company=n,requisition_id=j.get('id') or '',title=j['title'],location=j.get('location',''),department=j.get('department',''),employment_type=j.get('employmentType',''),official_url=j.get('jobUrl'),source_url=api,description=j.get('descriptionPlain') or j.get('descriptionHtml'),original_posted='',date_confidence='unknown',active_status='listed',active_evidence=api,source_kind='ashby')
    elif a=='workday':
        from urllib.parse import urlsplit
        host=urlsplit(url).netloc
        tenant=host.split('.')[0]
        api=f'https://{host}/wday/cxs/{tenant}/{b}'
        offset=0; seen=set(); expected=None
        while True:
            raw=http_json(api+'/jobs',payload={'appliedFacets':{},'limit':20,'offset':offset,'searchText':''})
            postings=raw.get('jobPostings'); total=raw.get('total')
            if not isinstance(postings,list) or not isinstance(total,int) or total<0:raise ValueError('Invalid Workday response')
            if expected is None:expected=total
            elif expected!=total:raise ValueError('Workday total changed during pagination')
            if not postings:
                if offset<expected:raise ValueError('Workday pagination ended prematurely')
                break
            for j in postings:
                path=j.get('externalPath','')
                if not path.startswith('/job/') or path in seen:raise ValueError('Invalid or duplicate Workday job path')
                seen.add(path)
                detail=http_json(api+path).get('jobPostingInfo')
                if not isinstance(detail,dict):raise ValueError('Missing Workday job detail')
                yield dict(company=n,requisition_id=detail.get('jobReqId') or path,title=detail.get('title') or j['title'],location=detail.get('location') or j.get('locationsText',''),employment_type=detail.get('timeType',''),official_url=detail.get('externalUrl') or url.rstrip('/')+path,source_url=api+path,description=detail.get('jobDescription',''),original_posted='',date_confidence='unknown',active_status='listed',active_evidence=api+path,source_kind='workday')
            offset+=len(postings)
            if offset>=expected:break
            if offset>=10000:raise ValueError('Workday pagination cap reached')
    else:raise ValueError('No supported approved feed; manual/authorised external export required')

def scan(c,live=False):
    run=uuid.uuid4().hex; counts={}; start=now()
    for co in COMPANIES:
        n=co['company']; a=co['adapter']; count=0
        if not live: status='Not Started';detail='Dry run; no network requests'
        elif not co.get('approved_for_fetch'):status='Not Started';detail='Confirm identity, career URL, feed and permission; approve config entry'
        elif a not in ('greenhouse','lever','ashby','workday'):status='Blocked';detail='No supported public feed adapter; manual import or permitted browser extraction required'
        else:
            try:
                for j in fetch(co):ingest(c,j);count+=1
                status='Partial';detail='Configured feed retrieved; US eligibility, business-unit coverage, date, sponsorship and active apply link still require verification'
            except Exception as e:status='Partial' if count else 'Blocked';detail=f'{type(e).__name__}: feed failed; check URL, provider response, permission, rate limit; use official board/manual export'
        upsert(c,'coverage',COVER_FIELDS,dict(run_id=run,company=n,attempted_at=now(),adapter=a,coverage=status,count=str(count),detail=detail,source_url=co['career_url']),['run_id','company']);c.commit();counts[status]=counts.get(status,0)+1
    return {'run_id':run,'started_at':start,'coverage':counts,'live':live}

def score(c,r):
    j=c.execute('SELECT * FROM jobs WHERE job_id=?',(r.get('job_id'),)).fetchone()
    if not j:raise ValueError('Unknown job_id')
    def weighted(weights, mapping):
        vals=[]
        for name,w in weights.items():
            value=mapping.get(name)
            if value is None or str(value).strip()=='':return None
            v=float(value)
            if not 0<=v<=100:raise ValueError('Scores must be 0–100')
            vals.append(v*w/100)
        return round(sum(vals),1)
    fit=weighted(RULES['fit_weights'],{**r,'industry':r.get('industry_score')})
    priority=weighted(RULES['priority_weights'],{'fit':fit,'sponsorship':r.get('sponsorship_score'),'network':r.get('network'),'hiring':r.get('hiring'),'freshness':r.get('freshness_score')})
    gates=[str(r.get(k,'')).lower() for k in ('us_eligible','experience_eligible','mandatory_eligible')];sponsor=r.get('sponsorship_status','')
    recent=bool(j['original_posted'] and (today()-timedelta(days=RULES['freshness_days']-1)).isoformat()<=j['original_posted']<=today().isoformat())
    recent_repost=bool(j['reposted_on'] and (today()-timedelta(days=RULES['freshness_days']-1)).isoformat()<=j['reposted_on']<=today().isoformat())
    if 'no' in gates or sponsor=='incompatible' or (fit is not None and fit<RULES['minimum_fit']): queue='excluded'
    elif fit is None or any(g!='yes' for g in gates) or sponsor not in RULES['sponsorship_allowed'] or not r.get('sponsorship_evidence') or not r.get('reason'):queue='verification'
    elif not j['description'] or j['active_status']!='verified_active' or not j['active_evidence'] or not j['official_url'] or not r.get('date_evidence'):queue='verification'
    elif j['date_confidence'] not in ('high','medium') or not j['original_posted']:queue='verification'
    elif recent_repost:queue='reposted'
    elif not recent:queue='outside_window'
    elif c.execute('SELECT 1 FROM reported WHERE job_id=?',(j['job_id'],)).fetchone():queue='previously_reported'
    else:queue='new_qualifying'
    rec={**r,'fit_score':fit if fit is not None else '', 'priority_score':priority if priority is not None else '', 'queue':queue,'reviewed_on':now()};upsert(c,'reviews',REVIEW_FIELDS,rec,['job_id']);c.commit();return rec

def mark_reported(c,job_ids):
    for jid in job_ids:
        row=c.execute('SELECT queue FROM reviews WHERE job_id=?',(jid,)).fetchone()
        if not row or row['queue']!='new_qualifying':raise ValueError('Only new qualifying jobs can be marked reported')
        c.execute('INSERT OR IGNORE INTO reported VALUES (?,?)',(jid,now()))
    c.commit()

def import_csv(c,path,kind):
    with open(path,newline='',encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    for r in rows:
        if kind=='jobs':ingest(c,r)
        elif kind=='reviews':score(c,r)
        else:
            table,fields,key={'contacts':('contacts',CONTACT_FIELDS,'contact_id'),'applications':('applications',APPLICATION_FIELDS,'application_id'),'intel':('intel',INTEL_FIELDS,'event_id')}[kind]
            if not r.get(key):raise ValueError(f'Missing {key}')
            if r.get('company') and r['company'] not in COMP:raise ValueError('Unknown employer')
            if r.get('job_id') and not c.execute('SELECT 1 FROM jobs WHERE job_id=?',(r['job_id'],)).fetchone():raise ValueError('Unknown job_id')
            upsert(c,table,fields,r,[key])
    c.commit();return len(rows)

def rows_for(c,tab):
    fields=TABS[tab]
    if tab=='Target Companies':return [[str(co.get(f,'')) for f in fields] for co in COMPANIES]
    table={'Discovered Jobs':'jobs','Matched Opportunities':'reviews','Research Logs':'coverage','Recruiters and Referrals':'contacts','Applications and Outcomes':'applications','Hiring Intelligence':'intel'}[tab]
    return [[r[f] or '' for f in fields] for r in c.execute('SELECT * FROM '+table)]

def export(c):
    cutoff=(today()-timedelta(days=RULES['freshness_days']-1)).isoformat()
    c.execute("UPDATE reviews SET queue='outside_window',priority_score='' WHERE queue='new_qualifying' AND job_id IN (SELECT job_id FROM jobs WHERE original_posted < ?)",(cutoff,))
    c.execute("UPDATE reviews SET queue='outside_window',priority_score='' WHERE queue='reposted' AND job_id IN (SELECT job_id FROM jobs WHERE reposted_on < ?)",(cutoff,))
    c.commit()
    for tab,fields in TABS.items():
        path=DATA/(tab.lower().replace(' ','_')+'.csv')
        with path.open('w',newline='',encoding='utf-8') as f:
            writer=csv.writer(f);writer.writerow(fields);writer.writerows(rows_for(c,tab))
    # Full descriptions remain local; supply relevant rows to Deep Research intentionally.
    with (DATA/'research_input.jsonl').open('w',encoding='utf-8') as f:
        for r in c.execute('SELECT * FROM jobs'):f.write(json.dumps(dict(r),ensure_ascii=False)+'\n')
    with (DATA/'review_template.csv').open('w',newline='',encoding='utf-8') as f:csv.writer(f).writerow(REVIEW_FIELDS)
    with (DATA/'job_import_template.csv').open('w',newline='',encoding='utf-8') as f:csv.writer(f).writerow(JOB_FIELDS)
    return str(DATA)

def sheets_sync(c):
    if os.getenv('SHEET_WRITE_ENABLED')!='1':raise RuntimeError('Set SHEET_WRITE_ENABLED=1 only after verifying the dedicated sheet ID')
    import gspread
    gc=gspread.service_account(filename=os.environ['GOOGLE_APPLICATION_CREDENTIALS'],scopes=['https://www.googleapis.com/auth/spreadsheets'])
    book=gc.open_by_key(os.environ['SHEET_ID']); existing={s.title:s for s in book.worksheets()}; report={}
    for tab,fields in TABS.items():
        # User-owned datasets: append unseen IDs only; preserve edits.
        append_only=tab in ('Applications and Outcomes','Recruiters and Referrals','Hiring Intelligence')
        ws=existing.get(tab) or book.add_worksheet(title=tab,rows=1000,cols=len(fields))
        current=ws.get_all_values(); key_count=2 if tab=='Research Logs' else 1
        if current and current[0][:len(fields)]!=fields:raise ValueError(f'Header mismatch: {tab}; no writes to this tab')
        if not current:ws.update(range_name='A1',values=[fields],raw=True)
        index={tuple(row[:key_count]):i for i,row in enumerate(current[1:],2) if row and row[0]};updates=[];appends=[]
        for row in rows_for(c,tab):
            key=tuple(row[:key_count]);i=index.get(key)
            if i and not append_only:updates.append({'range':f'A{i}','values':[row]})
            elif not i:appends.append(row)
        for i in range(0,len(updates),100):ws.batch_update(updates[i:i+100],raw=True)
        for i in range(0,len(appends),100):ws.append_rows(appends[i:i+100],value_input_option='RAW')
        report[tab]={'updated':len(updates),'appended':len(appends)}
    return report


def match_connections(path):
    # LinkedIn export may have introductory notes before actual CSV header.
    lines=Path(path).read_text(encoding='utf-8-sig').splitlines();idx=next((i for i,l in enumerate(lines) if 'First Name' in l and 'Company' in l),None)
    if idx is None:raise ValueError('LinkedIn Connections.csv header not found')
    def norm(s):return re.sub(r'[^a-z0-9]','',s.casefold())
    lookup={norm(n):n for n in COMP};out=[]
    for r in csv.DictReader(lines[idx:]):
        n=lookup.get(norm(r.get('Company') or ''))
        if n:out.append({'company':n,'name':((r.get('First Name') or '')+' '+(r.get('Last Name') or '')).strip(),'title':r.get('Position') or '', 'linkedin_url':r.get('URL') or '', 'classification':'existing_connection_unverified_role','evidence':'User-provided LinkedIn export; current affiliation not independently verified'})
    with (DATA/'connection_matches.json').open('w') as f:json.dump(out,f,indent=2)
    return len(out)


def main():
    p=argparse.ArgumentParser();sp=p.add_subparsers(dest='cmd',required=True)
    for cmd in ('init','export','sync'):sp.add_parser(cmd)
    s=sp.add_parser('scan');s.add_argument('--live',action='store_true')
    s=sp.add_parser('import');s.add_argument('kind',choices=['jobs','reviews','contacts','applications','intel']);s.add_argument('path')
    s=sp.add_parser('connections');s.add_argument('path')
    s=sp.add_parser('mark-reported');s.add_argument('job_ids',nargs='+')
    args=p.parse_args()
    c=db()
    try:
        if args.cmd=='init':result={'target_companies':len(COMPANIES),'database':str(DATA/'jobs.db'),'network_requests':0};export(c)
        elif args.cmd=='scan':
            if args.live and os.getenv('LIVE_FETCH_ENABLED')!='1':raise RuntimeError('LIVE_FETCH_ENABLED=1 is required for live scans')
            result=scan(c,args.live);export(c)
        elif args.cmd=='import':result={'rows':import_csv(c,args.path,args.kind)};export(c)
        elif args.cmd=='export':result={'export_dir':export(c)}
        elif args.cmd=='sync':result=sheets_sync(c)
        elif args.cmd=='connections':result={'matched':match_connections(args.path)}
        elif args.cmd=='mark-reported':mark_reported(c,args.job_ids);result={'marked':len(args.job_ids)}
        print(json.dumps(result,indent=2))
    finally:c.close()
if __name__=='__main__':main()
