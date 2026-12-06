"""Parallel public listing collection. No profile or credentials."""
import argparse, collections, json, os, time, concurrent.futures, multiprocessing
from pathlib import Path
import pipeline as p
N=8
WEIGHTS={'workday':5,'public_html':5,'oracle':4,'phenom':4,'eightfold':4,'jibe':3,'greenhouse':1,'lever':1,'ashby':1,'smartrecruiters':2}
def allocate(companies):
    groups=[[] for _ in range(N)]; loads=[0]*N; kinds=[collections.Counter() for _ in range(N)]
    for co in sorted(companies,key=lambda c:(-WEIGHTS.get(c['adapter'],3),c['adapter'],c['company'])):
        a=co['adapter']; i=min(range(N),key=lambda i:(len(groups[i]),kinds[i][a],loads[i],i))
        groups[i].append(co);loads[i]+=WEIGHTS.get(a,3);kinds[i][a]+=1
    return groups
def atomic(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False));tmp.replace(path)
def key(j):
    return p.job_key(j['company'],j.get('requisition_id'),j['title'],j.get('location',''),j.get('department',''),p.clean(j.get('description')))
EXACT_COUNT_ADAPTERS={'greenhouse','workday','oracle','jibe','phenom','eightfold','smartrecruiters','amazon'}
def coverage_flags(row, live=True):
    row=dict(row)
    status=row['status']
    row['pagination_status']=('not_tested' if not live or status in ('dry_run','needs_source_validation') else
        'incomplete' if status in ('partial','failed') else
        'empty_unverified' if status=='empty_unverified' else
        'adapter_checks_passed' if row['adapter'] in EXACT_COUNT_ADAPTERS else 'scope_unverified')
    row['recovery_required']=bool(live and (status!='listed' or row['pagination_status']!='adapter_checks_passed'))
    return row
def recovery_plan(coverage,missing):
    result=[]
    for row in coverage:
        if row.get('recovery_required'):
            result.append({'company':row['company'],'reason':row.get('error') or row['pagination_status'],'route':'official_web_fallback','preserve_partial':True,'coverage':'unverified'})
    for company in missing:
        result.append({'company':company,'reason':'Missing scan outcome','route':'official_web_fallback','preserve_partial':True,'coverage':'unverified'})
    return sorted(result,key=lambda r:r['company'])
def worker(co,live,queue):
    name=co['company'];start=time.monotonic();status='dry_run';count=0;error=''
    if live:
        if not co.get('approved_for_fetch') and co['adapter'] not in ('greenhouse','lever','ashby','smartrecruiters','amazon','workday','oracle','phenom','jibe','eightfold','public_html'):status='needs_source_validation'
        else:
            seen=set()
            for attempt in range(2):
                try:
                    for j in p.fetch(co):
                        k=key(j)
                        if k not in seen:
                            queue.put(('job',k,j));seen.add(k)
                    status='listed' if seen else 'empty_unverified';error='';break
                except Exception as e:
                    status='partial' if seen else 'failed';error=type(e).__name__
                    if isinstance(e,(PermissionError,ValueError)):break
                    if attempt==0:time.sleep(2)
            count=len(seen)
    queue.put(('done',{'company':name,'adapter':co['adapter'],'status':status,'count':count,'error':error,'attempted_at':p.now(),'seconds':round(time.monotonic()-start,2)}))
def bounded(co,live):
    import queue as q
    ctx=multiprocessing.get_context('spawn');channel=ctx.Queue();proc=ctx.Process(target=worker,args=(co,live,channel));proc.start()
    jobs={};start=time.monotonic();result=None
    try:
        while time.monotonic()-start<150:
            try:item=channel.get(timeout=.5)
            except q.Empty:
                if not proc.is_alive():break
                continue
            if item[0]=='job':jobs[item[1]]=item[2]
            else:result=item[1];break
    finally:
        if proc.is_alive():proc.terminate()
        proc.join(timeout=3)
        if proc.is_alive():proc.kill();proc.join()
        channel.close()
    if result is None:result={'company':co['company'],'adapter':co['adapter'],'status':'partial' if jobs else 'failed','count':len(jobs),'error':'EmployerDeadlineOrWorkerExit','attempted_at':p.now(),'seconds':round(time.monotonic()-start,2)}
    return jobs,result
def collect(index,out,live):
    jobs={};cov=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures={pool.submit(bounded,co,live):co for co in allocate(p.COMPANIES)[index]}
        for f in concurrent.futures.as_completed(futures):
            co=futures[f]
            try:local,row=f.result()
            except Exception as e:local={};row={'company':co['company'],'adapter':co['adapter'],'status':'failed','count':0,'error':type(e).__name__,'attempted_at':p.now(),'seconds':0}
            jobs.update(local);cov.append(coverage_flags(row,live));atomic(out,{'batch':index,'jobs':list(jobs.values()),'coverage':cov})
    return {'batch':index,'jobs':list(jobs.values()),'coverage':cov}
def merge(paths,out):
    jobs={};coverage={};seen=set()
    for path in paths:
        b=json.loads(Path(path).read_text());i=b['batch']
        if i in seen:raise ValueError('Duplicate batch')
        seen.add(i)
        for c in b['coverage']:
            if c['company'] in coverage:raise ValueError('Duplicate employer')
            coverage[c['company']]=c
        for j in b['jobs']:jobs[key(j)]=j
    result={'jobs':list(jobs.values()),'coverage':list(coverage.values()),'missing_batches':sorted(set(range(N))-seen),'missing_employers':sorted({c['company'] for c in p.COMPANIES}-coverage.keys())}
    result['recovery_queue']=recovery_plan(result['coverage'],result['missing_employers'])
    atomic(out,result);return result
if __name__=='__main__':
    ap=argparse.ArgumentParser();sub=ap.add_subparsers(dest='cmd',required=True);c=sub.add_parser('collect');c.add_argument('--batch',type=int,choices=range(N),required=True);c.add_argument('--output',required=True);c.add_argument('--live',action='store_true');m=sub.add_parser('merge');m.add_argument('--output',required=True);m.add_argument('paths',nargs='+');a=ap.parse_args()
    if a.cmd=='collect':
        if a.live and os.getenv('LIVE_FETCH_ENABLED')!='1':raise RuntimeError('Live fetch must be enabled')
        r=collect(a.batch,a.output,a.live)
    else:r=merge(a.paths,a.output)
    print(json.dumps({'jobs':len(r['jobs']),'coverage':len(r['coverage']),'missing_batches':r.get('missing_batches',[])}))
