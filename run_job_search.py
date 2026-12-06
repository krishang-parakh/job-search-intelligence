"""One-command local recovery and matching. No Sheets, no scheduling, no uploads."""
import argparse,json,os
from pathlib import Path
from fallback_collect import recover
from resume_match import shortlist

def run(artifact,profile,mapping,cache,live=False,fetch=None):
    if not isinstance(artifact.get('jobs'),list) or not isinstance(artifact.get('coverage'),list):
        raise ValueError('Expected merged public collection artifact')
    if live:
        kwargs={} if fetch is None else {'fetch':fetch}
        artifact=recover(artifact,mapping,cache,**kwargs)
    result=shortlist(artifact,profile)
    result['coverage']=artifact['coverage']
    result['recovery_queue']=artifact.get('recovery_queue',[])
    result['fallback_attempts']=artifact.get('fallback_attempts',[])
    result['primary_jobs']=len(artifact['jobs'])
    result['fallback_jobs']=len(artifact.get('fallback_candidates',[]))
    result['limitations']='Screening only. Mirror discovery, original dates, US eligibility, live links and sponsorship require independent evidence.'
    return result

def load_artifact(path):
    import zipfile
    path=Path(path)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names=[n for n in z.namelist() if Path(n).name=='public-listings.json']
            if len(names)!=1 or z.getinfo(names[0]).file_size>200_000_000:
                raise ValueError('Expected one bounded public-listings.json')
            return json.loads(z.read(names[0]))
    return json.loads(path.read_text())

def main():
    p=argparse.ArgumentParser()
    p.add_argument('artifact')
    p.add_argument('profile')
    p.add_argument('output')
    p.add_argument('--mapping',default=str(Path(__file__).resolve().parent/'config/fallback_sources.json'))
    p.add_argument('--cache',required=True)
    p.add_argument('--live-fallback',action='store_true')
    a=p.parse_args()
    if a.live_fallback and os.getenv('LIVE_FETCH_ENABLED')!='1':
        raise RuntimeError('Explicit live access enablement required')
    result=run(load_artifact(a.artifact),json.loads(Path(a.profile).read_text()),
               json.loads(Path(a.mapping).read_text()),a.cache,a.live_fallback)
    path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps({'primary_jobs':result['primary_jobs'],'fallback_jobs':result['fallback_jobs'],'counts':result['counts'],'confirmed':len(result['confirmed'])}))

if __name__=='__main__':main()
