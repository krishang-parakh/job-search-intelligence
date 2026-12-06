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
def collect_serial(index,out,live):
    jobs={};cov=[]
    for co in allocate(p.COMPANIES)[index]:
        name=co['company'];start=time.monotonic();status='dry_run';count=0;error=''
        if live:
            if not co.get('approved_for_fetch') and co['adapter'] not in ('greenhouse','lever','ashby','smartrecruiters','amazon','workday','oracle','phenom','jibe','eightfold','public_html'):status='needs_source_validation'
            else:
                for attempt in range(2):
                    local={}
                    try:
                        for j in p.fetch(co):local[key(j)]=j
                        jobs.update(local);count=len(local);status='listed' if count else 'empty_unverified';error='';break
                    except Exception as e:
                        jobs.update(local);count=len(local);status='partial' if count else 'failed';error=type(e).__name__
                        if isinstance(e,(PermissionError,ValueError)):break
                        if attempt==0:time.sleep(2)
        cov.append({'company':name,'adapter':co['adapter'],'status':status,'count':count,'error':error,'attempted_at':p.now(),'seconds':round(time.monotonic()-start,2)})
        atomic(out,{'batch':index,'jobs':list(jobs.values()),'coverage':cov})
    return {'batch':index,'jobs':list(jobs.values()),'coverage':cov}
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
            jobs.update(local);cov.append(row);atomic(out,{'batch':index,'jobs':list(jobs.values()),'coverage':cov})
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
    atomic(out,result);return result
if __name__=='__main__':
    ap=argparse.ArgumentParser();sub=ap.add_subparsers(dest='cmd',required=True);c=sub.add_parser('collect');c.add_argument('--batch',type=int,choices=range(N),required=True);c.add_argument('--output',required=True);c.add_argument('--live',action='store_true');m=sub.add_parser('merge');m.add_argument('--output',required=True);m.add_argument('paths',nargs='+');a=ap.parse_args()
    if a.cmd=='collect':
        if a.live and os.getenv('LIVE_FETCH_ENABLED')!='1':raise RuntimeError('Live fetch must be enabled')
        r=collect(a.batch,a.output,a.live)
    else:r=merge(a.paths,a.output)
    print(json.dumps({'jobs':len(r['jobs']),'coverage':len(r['coverage']),'missing_batches':r.get('missing_batches',[])}))
