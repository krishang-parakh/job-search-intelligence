"""Import reviewed public-web evidence when the automated collector is unavailable.
Conservative manual fallback: never certifies exhaustive coverage or guesses missing facts.
This is not a web crawler. All inputs are already observed and reviewed evidence.
"""
import argparse, collections, json, uuid
from pathlib import Path
from urllib.parse import urlsplit
import pipeline as p


def url_ok(value):
    try:
        u=urlsplit(value)
        return u.scheme=='https' and bool(u.hostname) and not u.username and not u.password
    except (ValueError, TypeError):
        return False


def validate(batch):
    if not isinstance(batch,dict) or batch.get('as_of')!=p.today().isoformat():
        raise ValueError('Capture date must be today in configured timezone; reverify stale evidence')
    if not isinstance(batch.get('jobs'),list) or not isinstance(batch.get('coverage'),list):
        raise ValueError('jobs and coverage must be lists')
    captured={}
    for item in batch['coverage']:
        co=item.get('company')
        if co not in p.COMP or co in captured or item.get('coverage') not in ('Partial','Blocked') or not item.get('detail') or not url_ok(item.get('source_url','')):
            raise ValueError('Invalid or duplicate evidence coverage; manual sample cannot certify complete')
        captured[co]=item
    seen=set()
    for pair in batch['jobs']:
        j=pair['job'];r=pair['review'];co=j.get('company');req=j.get('requisition_id');url=j.get('official_url','')
        if co not in captured or captured[co]['coverage']!='Partial' or not req or not j.get('title') or not p.clean(j.get('description')) or not url_ok(url) or not url_ok(j.get('source_url','')):
            raise ValueError('Job needs unique employer/requisition, usable description and cited partial coverage')
        key=(co,str(req).casefold())
        if key in seen:raise ValueError('Duplicate job in evidence batch')
        seen.add(key)
        if j.get('active_status')=='verified_active' and not url_ok(j.get('active_evidence','')):
            raise ValueError('Active status requires a source URL')
        if j.get('date_confidence') in ('high','medium') and (not p.dateonly(j.get('original_posted')) or not url_ok(r.get('date_evidence',''))):
            raise ValueError('Confirmed date requires valid date and evidence URL')
        if r.get('sponsorship_status') in p.RULES['sponsorship_allowed'] and not url_ok(r.get('sponsorship_evidence','')):
            raise ValueError('Positive sponsorship requires evidence URL')
        if 'job_id' in r:raise ValueError('Review cannot override computed job ID')
    return captured


def run_batch(c,batch):
    covered=validate(batch);run=uuid.uuid4().hex;start=p.now();counts=collections.Counter();queues=collections.Counter()
    with c:
        c.execute('INSERT INTO runs VALUES (?,?,?,NULL)',(run,start,0))
        for pair in batch['jobs']:
            j={**pair['job'],'source_kind':'reviewed_web'}
            jid=p.ingest(c,j);review=p.score(c,{**pair['review'],'job_id':jid},commit=False)
            counts[j['company']]+=1;queues[review['queue']]+=1
        for co in p.COMPANIES:
            name=co['company'];entry=covered.get(name)
            status=entry['coverage'] if entry else 'Not Started'
            detail=entry['detail'] if entry else 'No reviewed web capture in this run; retain in recovery queue'
            p.upsert(c,'coverage',p.COVER_FIELDS,dict(run_id=run,company=name,attempted_at=p.now(),adapter='reviewed_web',coverage=status,count=str(counts[name]) if counts[name] else '',detail=detail,source_url=entry['source_url'] if entry else co['career_url']),['run_id','company'])
        c.execute('UPDATE runs SET completed_at=? WHERE run_id=?',(p.now(),run))
    return {'run_id':run,'mode':'reviewed_web_sample','coverage_complete':False,'queues':dict(queues),'observed_jobs':sum(counts.values()),'employers_sampled':len(covered),'employers_not_started':len(p.COMPANIES)-len(covered)}


def main():
    a=argparse.ArgumentParser();a.add_argument('batch',type=Path);a.add_argument('--db',type=Path,required=True);a.add_argument('--output',type=Path,required=True);args=a.parse_args()
    # Explicit paths keep test runs separate from the production database and exports.
    args.output.mkdir(parents=True,exist_ok=True);args.db.parent.mkdir(parents=True,exist_ok=True);p.DATA=args.output
    c=p.db(args.db)
    try:
        result=run_batch(c,json.loads(args.batch.read_text()));result['report']=p.report(c)
        (args.output/'batch_report.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='report'},indent=2))
    finally:c.close()

if __name__=='__main__':main()
