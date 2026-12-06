"""Optional local-only LinkedIn export importer. Standard library only."""
import csv, io, json, hashlib, os, re, zipfile, tempfile, argparse
from pathlib import Path
from urllib.parse import urlsplit

FIELDS={
 'Profile.csv':('Headline','Summary','Industry'),
 'Positions.csv':('Company Name','Title','Description','Location','Started On','Finished On'),
 'Education.csv':('School Name','Degree Name','Start Date','End Date'),
 'Skills.csv':('Name',),
 'Certifications.csv':('Name','Authority','Started On','Finished On'),
 'Jobs/Saved Jobs.csv':('Saved Date','Job Url','Job Title','Company Name'),
 'Jobs/Job Seeker Preferences.csv':('Locations','Industries','Preferred Job Types','Job Titles'),
}
APP_FIELDS=('Application Date','Company Name','Job Title','Job Url')
def norm(s):return ' '.join(re.findall(r'\w+',str(s or '').casefold()))
def job_id(url):
    try:u=urlsplit(str(url or ''))
    except ValueError:return None
    if u.scheme not in ('http','https') or u.hostname not in ('linkedin.com','www.linkedin.com') or u.username or u.password:return None
    m=re.fullmatch(r'/jobs/view/(?:[^/]*-)?(\d+)/?',u.path)
    return m.group(1) if m else None
def safe_job(row):
    r=dict(row);key=job_id(r.pop('Job Url',''))
    r['linkedin_job_id']=key
    return r
def read_rows(z,name,fields):
    info=z.getinfo(name)
    if info.file_size>20_000_000:raise ValueError('Allowed CSV exceeds size limit')
    with z.open(info) as f:
        reader=csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig',newline=''))
        if not set(fields)<=set(reader.fieldnames or []):raise ValueError('Unexpected CSV schema: '+name)
        return [{k:(r.get(k) or '').strip() for k in fields} for r in reader]
def ingest(path):
    out={'schema_version':1,'source':'linkedin_export','professional':{},'applications':[],'saved_jobs':[],'preferences':[]}
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        if len(names)!=len(set(names)):raise ValueError('Duplicate archive members')
        for name,fields in FIELDS.items():
            if name not in names:continue
            rows=read_rows(z,name,fields)
            if name=='Jobs/Saved Jobs.csv':out['saved_jobs']=[safe_job(r) for r in rows]
            elif name=='Jobs/Job Seeker Preferences.csv':out['preferences']=rows
            else:out['professional'][name]=rows
        raw=[]
        for name in sorted(names):
            if re.fullmatch(r'Jobs/Job Applications(?:_\d+)?\.csv',name):
                raw.extend(safe_job(r) for r in read_rows(z,name,APP_FIELDS))
        out['application_rows']=len(raw)
        out['applications']=merge_applications([],raw)
    return out
def merge_applications(old,new):
    rows={}
    for r in old+new:
        # Same vacancy may have several application events; preserve distinct dates.
        key=(r.get('linkedin_job_id') or '',r.get('Application Date',''),norm(r.get('Company Name')),norm(r.get('Job Title')))
        rows[key]=r
    return list(rows.values())
def application_status(job,context):
    # Exact platform ID only is conclusive; same employer/title is merely a review cue.
    jid=str(job.get('linkedin_job_id') or job_id(job.get('source_url')) or job_id(job.get('official_url')) or '')
    company,title=norm(job.get('company')),norm(job.get('title'))
    possible=False
    for r in context.get('applications',[]):
        if jid and jid==r.get('linkedin_job_id'):return 'previously_applied'
        if company and title and company==norm(r.get('Company Name')) and title==norm(r.get('Job Title')):possible=True
    return 'possible_previous_application' if possible else 'no_known_application'
def context_for_job(job,context):
    text=norm(str(job.get('title',''))+' '+str(job.get('description','')))
    def present(s):return bool(s and re.search(r'(?<!\w)'+re.escape(norm(s))+r'(?!\w)',text))
    p=context.get('professional',{})
    return {'source':'linkedin_export_supplementary_unverified',
            'skills':[r['Name'] for r in p.get('Skills.csv',[]) if present(r['Name'])],
            'certifications':[{k:r[k] for k in ('Name','Authority')} for r in p.get('Certifications.csv',[]) if present(r['Name'])],
            'application_status':application_status(job,context)}
def load_or_ingest(path,cache):
    path,cache=Path(path),Path(cache)
    # Cache must be explicitly local and private; no implicit repository output.
    if cache.suffix!='.json':raise ValueError('Private JSON cache path required')
    digest=hashlib.file_digest(path.open('rb'),'sha256').hexdigest()
    if cache.exists():
        old=json.loads(cache.read_text())
        if old.get('archive_sha256')==digest and old.get('schema_version')==1:return old
    out=ingest(path);out['archive_sha256']=digest
    if cache.exists():
        out['applications']=merge_applications(old.get('applications',[]),out['applications'])
    cache.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=cache.parent,prefix='.linkedin-')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(out,f,ensure_ascii=False)
        os.replace(tmp,cache)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return out
def main():
    p=argparse.ArgumentParser();p.add_argument('archive');p.add_argument('--cache',required=True);a=p.parse_args()
    c=load_or_ingest(a.archive,a.cache)
    print(json.dumps({'application_rows':c['application_rows'],'unique_application_events':len(c['applications']),'saved_jobs':len(c['saved_jobs']),'professional_counts':{k:len(v) for k,v in c['professional'].items()}}))
if __name__=='__main__':main()
