"""Permitted alternative discovery; never treats a mirror as verified official coverage.
Company-feed mapping is explicitly supplied by the operator, not guessed.
"""
import json,re,time,hashlib
from pathlib import Path
from urllib.parse import urlsplit
from transport import public_request

BASE='https://jobseveryhour.com'
def norm(s): return ' '.join(re.findall(r'[a-z0-9]+',str(s).lower()))
def feed(slug,cache,request=public_request):
    if not re.fullmatch(r'[a-z0-9-]+',slug): raise ValueError('Invalid company slug')
    url=f'{BASE}/api/v1/companies/{slug}.json'
    path=Path(cache)/f'{slug}.json';path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        saved=json.loads(path.read_text())
        if time.time()-saved['fetched']<3600:
            if 'error' in saved: raise RuntimeError(saved['error'])
            return saved['data']
    # Persist the attempt even on failure, honoring the hourly per-feed limit.
    path.write_text(json.dumps({'fetched':time.time(),'error':'Previous fetch incomplete'}))
    data=request(url).json()
    path.write_text(json.dumps({'fetched':time.time(),'data':data}))
    return data

def normalize_feed(data,company,aliases=()):
    if not isinstance(data,dict) or not isinstance(data.get('jobs'),list): raise ValueError('Invalid feed schema')
    names={norm(company),*(norm(x) for x in aliases)}
    out=[]
    for j in data['jobs']:
        if norm(j.get('company','')) not in names: continue
        link=j.get('url',''); u=urlsplit(link)
        if u.scheme!='https' or u.hostname!='jobseveryhour.com' or not u.path.startswith('/job/'): continue
        if not j.get('title'):continue
        out.append({'company':company,'title':j['title'],'location':j.get('location',''),
            'requisition_id':'','discovery_id':hashlib.sha256(link.encode()).hexdigest()[:24],
            'official_url':'','source_url':link,'description':'','original_posted':'',
            'mirror_posted':j.get('posted',''),'mirror_updated':data.get('updated',''),
            'date_confidence':'unknown','active_status':'unverified','source_kind':'jobs_every_hour',
            'verification_required':True})
    return out

def recover(artifact,mapping,cache,fetch=feed):
    # Preserve all primary records and leave primary coverage unchanged.
    result=dict(artifact); candidates=[]; attempts=[]
    for item in artifact.get('recovery_queue',[]):
        company=item['company']; spec=mapping.get(company)
        if not spec:
            attempts.append({'company':company,'status':'mapping_required'});continue
        try:
            data=fetch(spec['slug'],cache)
            rows=normalize_feed(data,company,spec.get('aliases',[]))
            candidates.extend(rows)
            attempts.append({'company':company,'status':'mirror_discovery' if rows else 'empty_unverified','count':len(rows),'provider_total':data.get('total'),'updated':data.get('updated')})
        except Exception as e:
            attempts.append({'company':company,'status':'failed','error':type(e).__name__})
    result['fallback_candidates']=list({j['discovery_id']:j for j in candidates}.values())
    result['fallback_attempts']=attempts
    return result

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('artifact');p.add_argument('mapping');p.add_argument('output');p.add_argument('--cache',required=True);a=p.parse_args()
    result=recover(json.loads(Path(a.artifact).read_text()),json.loads(Path(a.mapping).read_text()),a.cache)
    Path(a.output).write_text(json.dumps(result,ensure_ascii=False))
    print(json.dumps({'fallback_candidates':len(result['fallback_candidates']),'attempts':result['fallback_attempts']}))
