"""Local, manual-only job intelligence pipeline. No applications or messaging."""
from __future__ import annotations
import argparse, csv, hashlib, html, json, os, re, sqlite3, uuid, math
from transport import public_json
from sponsorship import signals as sponsorship_signals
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

ACTIVE_TABS=tuple(TABS)

def now(): return datetime.now(TZ).isoformat(timespec='seconds')
def today(): return datetime.now(TZ).date()
def db(path=None):
    c=sqlite3.connect(path or DATA/'jobs.db'); c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA journal_mode=WAL')
    for table,fields,key in [('jobs',JOB_FIELDS,['job_id']),('reviews',REVIEW_FIELDS,['job_id']),('coverage',COVER_FIELDS,['run_id','company']),('contacts',CONTACT_FIELDS,['contact_id']),('applications',APPLICATION_FIELDS,['application_id']),('intel',INTEL_FIELDS,['event_id'])]:
        c.execute(f'CREATE TABLE IF NOT EXISTS {table} ('+','.join(f'"{f}" TEXT' for f in fields)+',PRIMARY KEY ('+','.join(key)+'))')
    c.execute('CREATE TABLE IF NOT EXISTS observations (job_id TEXT, seen_at TEXT, payload TEXT, PRIMARY KEY(job_id,seen_at))')
    c.execute('CREATE TABLE IF NOT EXISTS reported (job_id TEXT PRIMARY KEY, reported_at TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS reported_reposts (job_id TEXT, reposted_on TEXT, reported_at TEXT NOT NULL, PRIMARY KEY(job_id,reposted_on))')
    c.execute('CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, started_at TEXT NOT NULL, live INTEGER NOT NULL, completed_at TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS identity_conflicts (job_id TEXT, related_id TEXT, reason TEXT, PRIMARY KEY(job_id,related_id))')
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
    old=c.execute('SELECT * FROM jobs WHERE job_id=?',(jid,)).fetchone(); stamp=datetime.now(TZ).isoformat(timespec='microseconds')
    row={k:r.get(k,'') for k in JOB_FIELDS}; row.update(job_id=jid,industry=COMP[company]['industry'],title=title,requisition_id=req,description=description,description_hash=sha(description),first_seen=old['first_seen'] if old else stamp,last_seen=stamp,original_posted=dateonly(r.get('original_posted')),reposted_on=dateonly(r.get('reposted_on')),active_status=r.get('active_status') or 'unverified',date_confidence=r.get('date_confidence') or 'unknown')
    if old and not row['reposted_on']:row['reposted_on']=old['reposted_on']
    if not row['original_posted']:row['date_confidence']='unknown'
    # Preserve original date when later source omits it; contradictions enter review.
    if old and old['original_posted']:
        if row['original_posted'] and old['original_posted']!=row['original_posted']:
            row['date_confidence']='low'
        elif not row['original_posted']:
            row['original_posted']=old['original_posted'];row['date_confidence']=old['date_confidence']
        row['original_posted']=min(filter(None,[old['original_posted'],row['original_posted']]))
    if not old and row['official_url'] and description:
        candidates=c.execute('SELECT job_id,requisition_id,official_url FROM jobs WHERE company=? AND title=? AND location=? AND description_hash=?',(company,title,row['location'],row['description_hash'])).fetchall()
        for related in candidates:
            if related['job_id']!=jid:
                c.execute('INSERT OR IGNORE INTO identity_conflicts VALUES (?,?,?)',(jid,related['job_id'],'Exact description/title/location match; requisition identity requires review'))
                c.execute('INSERT OR IGNORE INTO identity_conflicts VALUES (?,?,?)',(related['job_id'],jid,'Exact description/title/location match; requisition identity requires review'))
                c.execute("UPDATE reviews SET queue='needs_reverification',priority_score='' WHERE job_id=?",(related['job_id'],))
    upsert(c,'jobs',JOB_FIELDS,row,['job_id'])
    if old and any(old[k]!=row[k] for k in ('description_hash','location','title','original_posted','date_confidence','active_status','reposted_on','active_evidence')):
        c.execute("UPDATE reviews SET queue='needs_reverification', priority_score='' WHERE job_id=?",(jid,))
    c.execute('INSERT OR REPLACE INTO observations VALUES (?,?,?)',(jid,stamp,json.dumps(row)))
    return jid

def http_json(url,params=None,payload=None):
    return public_json(url,params=params,payload=payload)

def fetch(company):
    n=company['company']; a=company['adapter']; b=company['board']; url=company.get('feed_url') or company['career_url']
    if a=='greenhouse':
        api=f'https://boards-api.greenhouse.io/v1/boards/{b}/jobs'; raw=http_json(api,{'content':'true'})
        if not isinstance(raw.get('jobs'),list):raise ValueError('Invalid Greenhouse response')
        total=raw.get('meta',{}).get('total')
        if total is not None and (type(total) is not int or total!=len(raw['jobs'])):raise ValueError('Greenhouse count mismatch; incomplete board')
        seen=set()
        for j in raw['jobs']:
            if not j.get('id') or j['id'] in seen:raise ValueError('Missing or duplicate Greenhouse posting ID')
            seen.add(j['id'])
            yield dict(company=n,requisition_id=str(j.get('requisition_id') or j['id']),title=j['title'],location=j.get('location',{}).get('name',''),official_url=j.get('absolute_url'),source_url=api,description=j.get('content'),original_posted='',date_confidence='unknown',active_status='listed',active_evidence=api,source_kind='greenhouse')
    elif a=='lever':
        api=f'https://api.lever.co/v0/postings/{b}'; skip=0; seen=set()
        while True:
            raw=http_json(api,{'mode':'json','limit':100,'skip':skip})
            if not isinstance(raw,list):raise ValueError('Invalid Lever response')
            for j in raw:
                if j['id'] in seen:raise ValueError('Repeated Lever posting; pagination incomplete')
                seen.add(j['id'])
                desc='\n'.join(str(x) for x in [j.get('descriptionPlain') or j.get('description'), *[str(k.get('text') or '')+' '+str(k.get('content') or '') for k in j.get('lists',[])],j.get('additionalPlain') or j.get('additional')] if x)
                yield dict(company=n,requisition_id=j['id'],title=j['text'],location=j.get('categories',{}).get('location',''),department=j.get('categories',{}).get('department',''),employment_type=j.get('categories',{}).get('commitment',''),official_url=j.get('hostedUrl'),source_url=api,description=desc,active_status='listed',active_evidence=api,source_kind='lever')
            if len(raw)<100:break
            skip+=len(raw)
            if skip>=10000:raise ValueError('Pagination cap reached; review manually')
    elif a=='ashby':
        api=f'https://api.ashbyhq.com/posting-api/job-board/{b}'; raw=http_json(api)
        if not isinstance(raw.get('jobs'),list):raise ValueError('Invalid Ashby response')
        seen=set()
        for j in raw['jobs']:
            if j.get('isListed') is False:continue
            key=j.get('id') or j.get('jobUrl')
            if not key or key in seen:raise ValueError('Missing or duplicate Ashby posting ID')
            seen.add(key)
            yield dict(company=n,requisition_id=key,title=j['title'],location=j.get('location',''),department=j.get('department',''),employment_type=j.get('employmentType',''),official_url=j.get('jobUrl'),source_url=api,description=j.get('descriptionPlain') or j.get('descriptionHtml'),original_posted='',date_confidence='unknown',active_status='listed',active_evidence=api,source_kind='ashby')
    elif a=='workday':
        # Public career-site frontend endpoint; requires per-employer permission and smoke test.
        from urllib.parse import urlsplit
        host=urlsplit(url).netloc
        tenant=host.split('.')[0]
        if not host.endswith('.myworkdayjobs.com') or not re.fullmatch(r'[A-Za-z0-9_-]+',b):raise ValueError('Invalid Workday board configuration')
        api=f'https://{host}/wday/cxs/{tenant}/{b}'
        offset=0; seen=set(); expected=None
        while True:
            raw=http_json(api+'/jobs',payload={'appliedFacets':{},'limit':20,'offset':offset,'searchText':''})
            postings=raw.get('jobPostings'); total=raw.get('total')
            if not isinstance(postings,list) or len(postings)>20:raise ValueError('Invalid Workday response')
            if expected is None:
                if type(total) is not int or total<0:raise ValueError('Missing first-page Workday total')
                expected=total
                if expected>10000:raise ValueError('Workday board exceeds pagination cap; partition required')
            elif total not in (0, expected):raise ValueError('Workday total changed or absent during pagination')
            if not postings:
                if offset<expected:raise ValueError('Workday pagination ended prematurely')
                break
            if offset+len(postings)>expected:raise ValueError('Workday count exceeds declared total')
            for j in postings:
                path=j.get('externalPath','')
                if not path.startswith('/job/') or path in seen or '..' in path or '?' in path or '#' in path:raise ValueError('Invalid or duplicate Workday job path')
                seen.add(path)
                detail=http_json(api+path).get('jobPostingInfo')
                if not isinstance(detail,dict) or not clean(detail.get('jobDescription')):raise ValueError('Missing Workday job detail/description')
                yield dict(company=n,requisition_id=detail.get('jobReqId') or path,title=detail.get('title') or j['title'],location=detail.get('location') or j.get('locationsText',''),employment_type=detail.get('timeType',''),official_url=detail.get('externalUrl') or url.split('?')[0].rstrip('/')+path,source_url=api+path,description=detail.get('jobDescription',''),original_posted='',date_confidence='unknown',active_status='listed',active_evidence=api+path,source_kind='workday')
            offset+=len(postings)
            if offset>=expected:break
            if offset>=10000:raise ValueError('Workday pagination cap reached')
    elif a in ('smartrecruiters','amazon'):
        import additional_adapters as adapters
        yield from getattr(adapters,a)(company,http_json)
    elif a in ('oracle','phenom','jibe','eightfold'):
        import extended_adapters as adapters
        yield from getattr(adapters,a)(company,http_json)
    elif a=='public_html':
        from portal_discovery import discover
        yield from discover(company)
    else:raise ValueError('No supported approved feed; manual/authorised external export required')

def scan(c,live=False,run_id=None):
    if run_id:
        record=c.execute('SELECT * FROM runs WHERE run_id=?',(run_id,)).fetchone()
        if not record or bool(record['live'])!=bool(live):raise ValueError('Unknown run or mismatched execution mode')
        if record['completed_at']:raise ValueError('Run already complete; start a new run for retry')
        run=run_id;start=record['started_at']
    else:
        run=uuid.uuid4().hex;start=now();c.execute('INSERT INTO runs VALUES (?,?,?,NULL)',(run,start,int(live)));c.commit()
    supported=('greenhouse','lever','ashby','workday','public_html','smartrecruiters','amazon','oracle','phenom','jibe','eightfold')
    for co in COMPANIES:
        n=co['company']; a=co['adapter']; count=0
        if c.execute('SELECT 1 FROM coverage WHERE run_id=? AND company=?',(run,n)).fetchone():continue
        if not live: status='Not Started';detail='Dry run; no network requests'
        elif not co.get('approved_for_fetch'):status='Not Started';detail='Confirm identity, career URL, feed and permission; approve config entry'
        elif a not in supported:status='Blocked';detail='No supported public feed adapter; manual import or permitted browser extraction required'
        else:
            try:
                for j in fetch(co):ingest(c,j);count+=1
                status='Partial';detail='Feed sampled; US eligibility, source completeness, date, sponsorship and active apply link require verification' if count else 'Empty response; zero vacancies not established'
            except Exception as e:status='Partial' if count else 'Blocked';detail=f'{type(e).__name__}: {str(e)[:300]}; check source and permitted fallback'
        upsert(c,'coverage',COVER_FIELDS,dict(run_id=run,company=n,attempted_at=now(),adapter=a,coverage=status,count=str(count) if count else '',detail=detail,source_url=co['career_url']),['run_id','company']);c.commit()
    c.execute('UPDATE runs SET completed_at=? WHERE run_id=?',(now(),run));c.commit()
    counts=dict(c.execute('SELECT coverage,COUNT(*) FROM coverage WHERE run_id=? GROUP BY coverage',(run,)).fetchall())
    return {'run_id':run,'started_at':start,'coverage':counts,'live':live}

def score(c,r, *, commit=True):
    j=c.execute('SELECT * FROM jobs WHERE job_id=?',(r.get('job_id'),)).fetchone()
    if not j:raise ValueError('Unknown job_id')
    def weighted(weights, mapping):
        vals=[]
        for name,w in weights.items():
            value=mapping.get(name)
            if value is None or str(value).strip()=='':return None
            v=float(value)
            if not math.isfinite(v) or not 0<=v<=100:raise ValueError('Scores must be finite and 0–100')
            vals.append(v*w/100)
        return round(sum(vals),1)
    fit=weighted(RULES['fit_weights'],{**r,'industry':r.get('industry_score')})
    priority=weighted(RULES['priority_weights'],{'fit':fit,'sponsorship':r.get('sponsorship_score'),'network':r.get('network'),'hiring':r.get('hiring'),'freshness':r.get('freshness_score')})
    gates=[str(r.get(k,'')).lower() for k in ('us_eligible','experience_eligible','mandatory_eligible')];sponsor=r.get('sponsorship_status','')
    recent=bool(j['original_posted'] and (today()-timedelta(days=RULES['freshness_days']-1)).isoformat()<=j['original_posted']<=today().isoformat())
    recent_repost=bool(j['reposted_on'] and (today()-timedelta(days=RULES['freshness_days']-1)).isoformat()<=j['reposted_on']<=today().isoformat())
    if 'no' in gates or sponsor=='incompatible' or (fit is not None and fit<RULES['minimum_fit']): queue='excluded'
    elif fit is None or any(g!='yes' for g in gates) or sponsor not in RULES['sponsorship_allowed'] or not r.get('sponsorship_evidence') or not r.get('reason'):queue='verification'
    elif sponsorship_signals(j['description'])['negative']:queue='verification'
    elif not j['description'] or j['active_status']!='verified_active' or not j['active_evidence'] or not j['official_url'] or not r.get('date_evidence'):queue='verification'
    elif j['date_confidence'] not in ('high','medium') or not j['original_posted'] or j['original_posted']>today().isoformat():queue='verification'
    elif c.execute('SELECT 1 FROM identity_conflicts WHERE job_id=?',(j['job_id'],)).fetchone():queue='verification'
    elif recent_repost and j['reposted_on']>=j['original_posted']:
        queue='previously_reported_repost' if c.execute('SELECT 1 FROM reported_reposts WHERE job_id=? AND reposted_on=?',(j['job_id'],j['reposted_on'])).fetchone() else 'reposted'
    elif not recent:queue='outside_window'
    elif c.execute('SELECT 1 FROM reported WHERE job_id=?',(j['job_id'],)).fetchone():queue='previously_reported'
    else:queue='new_qualifying'
    rec={**r,'fit_score':fit if fit is not None else '', 'priority_score':priority if priority is not None else '', 'queue':queue,'reviewed_on':now()};upsert(c,'reviews',REVIEW_FIELDS,rec,['job_id'])
    if commit:c.commit()
    return rec

def mark_reported(c,job_ids):
    ids=list(dict.fromkeys(job_ids));records=[]
    # Validate entire batch before writing. Call only after successful delivery.
    for jid in ids:
        row=c.execute('SELECT reviews.queue,jobs.reposted_on FROM reviews JOIN jobs USING(job_id) WHERE job_id=?',(jid,)).fetchone()
        if not row or row['queue'] not in ('new_qualifying','previously_reported','reposted','previously_reported_repost'):raise ValueError('Only qualifying reported jobs can be marked')
        records.append((jid,row))
    with c:
        for jid,row in records:
            if row['queue'] in ('reposted','previously_reported_repost'):
                c.execute('INSERT OR IGNORE INTO reported_reposts VALUES (?,?,?)',(jid,row['reposted_on'],now()))
                c.execute("UPDATE reviews SET queue='previously_reported_repost' WHERE job_id=?",(jid,))
            else:
                c.execute('INSERT OR IGNORE INTO reported VALUES (?,?)',(jid,now()))
                c.execute("UPDATE reviews SET queue='previously_reported' WHERE job_id=?",(jid,))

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
    for tab in ACTIVE_TABS:
        fields=TABS[tab]
        path=DATA/(tab.lower().replace(' ','_')+'.csv')
        with path.open('w',newline='',encoding='utf-8') as f:
            writer=csv.writer(f);writer.writerow(fields);writer.writerows(rows_for(c,tab))
    # Full descriptions remain local; supply relevant rows to Deep Research intentionally.
    with (DATA/'research_input.jsonl').open('w',encoding='utf-8') as f:
        for r in c.execute('SELECT * FROM jobs'):
            if r['company'] in COMP:f.write(json.dumps(dict(r),ensure_ascii=False)+'\n')
    with (DATA/'review_template.csv').open('w',newline='',encoding='utf-8') as f:csv.writer(f).writerow(REVIEW_FIELDS)
    with (DATA/'job_import_template.csv').open('w',newline='',encoding='utf-8') as f:csv.writer(f).writerow(JOB_FIELDS)
    return str(DATA)

def report(c):
    # Re-evaluate age at report time; generation is not delivery acknowledgement.
    export(c)
    cols='j.job_id,j.company,j.title,j.location,j.official_url,j.original_posted,j.reposted_on,r.fit_score,r.priority_score,r.sponsorship_status,r.sponsorship_evidence,r.reason,r.queue'
    rows=[dict(row) for row in c.execute(f"SELECT {cols} FROM jobs j JOIN reviews r USING(job_id) WHERE r.queue IN ('new_qualifying','reposted') ORDER BY CASE WHEN r.priority_score='' THEN 1 ELSE 0 END,CAST(r.priority_score AS REAL) DESC,CAST(r.fit_score AS REAL) DESC,j.original_posted DESC,j.job_id")]
    rows=[row for row in rows if row['company'] in COMP]
    latest=c.execute('SELECT run_id,live,completed_at FROM runs ORDER BY rowid DESC LIMIT 1').fetchone()
    coverage=[] if latest is None else [dict(row) for row in c.execute('SELECT company,coverage,count,detail FROM coverage WHERE run_id=? ORDER BY company',(latest['run_id'],))]
    coverage=[row for row in coverage if row['company'] in COMP]
    complete=bool(latest and latest['live'] and latest['completed_at'] and len(coverage)==len(COMPANIES) and all(x['coverage']=='Complete' for x in coverage))
    return {'new_jobs':[x for x in rows if x['queue']=='new_qualifying'],'reposts':[x for x in rows if x['queue']=='reposted'],'coverage_complete':complete,'coverage':coverage,'note':'Incomplete coverage is not evidence of zero vacancies. Mark reported only after delivery.'}

def plan_sheet_rows(tab,current,incoming):
    fields=TABS[tab]; key_count=2 if tab=='Research Logs' else 1
    append_only=tab in ('Applications and Outcomes','Recruiters and Referrals','Hiring Intelligence')
    if current and current[0][:len(fields)]!=fields:raise ValueError(f'Header mismatch: {tab}')
    index={}
    for i,row in enumerate(current[1:],2):
        if not row or not any(str(x).strip() for x in row):continue
        key=tuple(str(x) for x in row[:key_count])
        if len(key)!=key_count or not all(key):raise ValueError(f'Missing existing key: {tab} row {i}')
        if key in index:raise ValueError(f'Duplicate existing key: {tab} row {i}')
        index[key]=(i,row)
    updates=[];appends=[];seen=set()
    for row in incoming:
        if len(row)!=len(fields):raise ValueError(f'Incoming schema mismatch: {tab}')
        key=tuple(str(x) for x in row[:key_count])
        if not all(key) or key in seen:raise ValueError(f'Missing or duplicate incoming key: {tab}')
        seen.add(key)
        if key in index:
            i,old=index[key]
            if not append_only and tab!='Target Companies' and row!=list(old[:len(fields)])+['']*max(0,len(fields)-len(old)):
                updates.append({'range':f'A{i}','values':[row]})
            # Registry edits in Sheets belong to the user; never overwrite existing rows.
        else:appends.append(row)
    return {'header':not current,'updates':updates,'appends':appends}

def sheets_sync(c):
    if os.getenv('SHEET_WRITE_ENABLED')!='1':raise RuntimeError('Set SHEET_WRITE_ENABLED=1 only after verifying the dedicated sheet ID')
    import gspread
    gc=gspread.service_account(filename=os.environ['GOOGLE_APPLICATION_CREDENTIALS'],scopes=['https://www.googleapis.com/auth/spreadsheets'])
    book=gc.open_by_key(os.environ['SHEET_ID']); existing={s.title:s for s in book.worksheets()}; report={};plans={}
    # Read and validate every existing tab before writing any data.
    for tab in ACTIVE_TABS:
        fields=TABS[tab]
        ws=existing.get(tab); current=ws.get_all_values() if ws else []
        plans[tab]=plan_sheet_rows(tab,current,rows_for(c,tab))
    for tab,plan in plans.items():
        fields=TABS[tab];ws=existing.get(tab) or book.add_worksheet(title=tab,rows=1000,cols=len(fields))
        if plan['header']:ws.update(range_name='A1',values=[fields],raw=True)
        updates=plan['updates'];appends=plan['appends']
        for i in range(0,len(updates),100):ws.batch_update(updates[i:i+100],raw=True)
        for i in range(0,len(appends),100):ws.append_rows(appends[i:i+100],value_input_option='RAW')
        report[tab]={'updated':len(updates),'appended':len(appends)}
    return report


def match_connections(path):
    import io,zipfile
    path=Path(path)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names=[n for n in z.namelist() if Path(n).name.casefold()=='connections.csv']
            if len(names)!=1:raise ValueError('Expected one Connections.csv in export')
            if z.getinfo(names[0]).file_size>30_000_000:raise ValueError('Connections export too large')
            raw=z.read(names[0]).decode('utf-8-sig')
    else:raw=path.read_text(encoding='utf-8-sig')
    lines=raw.splitlines(keepends=True);idx=next((i for i,l in enumerate(lines) if 'First Name' in l and 'Company' in l),None)
    if idx is None:raise ValueError('LinkedIn Connections.csv header not found')
    def norm(s):return re.sub(r'[^a-z0-9]','',s.casefold())
    lookup={norm(n):n for n in COMP};out=[];seen=set()
    aliasfile=CONFIG/'aliases.json'
    aliases=json.loads(aliasfile.read_text()) if aliasfile.exists() else {}
    for name,values in aliases.items():
        if name not in COMP:continue
        for alias in values:
            key=norm(alias)
            if key in lookup and lookup[key]!=name:raise ValueError('Ambiguous employer alias')
            lookup[key]=name
    for r in csv.DictReader(io.StringIO(''.join(lines[idx:]))):
        n=lookup.get(norm(r.get('Company') or ''))
        if n:
            name=((r.get('First Name') or '')+' '+(r.get('Last Name') or '')).strip();url=(r.get('URL') or '').strip()
            key=(n,url or norm(name),r.get('Position') or '')
            if not name or key in seen:continue
            seen.add(key);out.append({'company':n,'name':name,'title':r.get('Position') or '', 'linkedin_url':url, 'classification':'existing_connection_unverified_role','evidence':'User-provided LinkedIn export; current affiliation not independently verified'})
    with (DATA/'connection_matches.json').open('w',encoding='utf-8') as f:json.dump(out,f,indent=2)
    return len(out)


def main():
    p=argparse.ArgumentParser();sp=p.add_subparsers(dest='cmd',required=True)
    for cmd in ('init','export','sync','report'):sp.add_parser(cmd)
    s=sp.add_parser('scan');s.add_argument('--live',action='store_true');s.add_argument('--resume')
    s=sp.add_parser('import');s.add_argument('kind',choices=['jobs','reviews','contacts','applications','intel']);s.add_argument('path')
    s=sp.add_parser('connections');s.add_argument('path')
    s=sp.add_parser('mark-reported');s.add_argument('job_ids',nargs='+')
    args=p.parse_args()
    c=db()
    try:
        if args.cmd=='init':result={'target_companies':len(COMPANIES),'database':str(DATA/'jobs.db'),'network_requests':0};export(c)
        elif args.cmd=='scan':
            if args.live and os.getenv('LIVE_FETCH_ENABLED')!='1':raise RuntimeError('LIVE_FETCH_ENABLED=1 is required for live scans')
            result=scan(c,args.live,args.resume);export(c)
        elif args.cmd=='import':result={'rows':import_csv(c,args.path,args.kind)};export(c)
        elif args.cmd=='export':result={'export_dir':export(c)}
        elif args.cmd=='sync':result=sheets_sync(c)
        elif args.cmd=='report':result=report(c)
        elif args.cmd=='connections':result={'matched':match_connections(args.path)}
        elif args.cmd=='mark-reported':mark_reported(c,args.job_ids);export(c);result={'marked':len(set(args.job_ids))}
        print(json.dumps(result,indent=2))
    finally:c.close()
if __name__=='__main__':main()
