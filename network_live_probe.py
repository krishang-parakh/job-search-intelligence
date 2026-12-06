"""Standalone zero-cost, read-only HTTPS check on a network-enabled host."""
import argparse,json,socket,urllib.request,urllib.error,urllib.robotparser
from pathlib import Path
from urllib.parse import urlsplit

ENDPOINT='https://boards-api.greenhouse.io/v1/boards/torq/jobs?content=true'
AGENT='JobSearchIntelligenceQA/2.0'
MAX_BYTES=15_000_000
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def get(url):
    opener=urllib.request.build_opener(NoRedirect())
    req=urllib.request.Request(url,headers={'User-Agent':AGENT,'Accept':'application/json,text/plain'})
    try:
        with opener.open(req,timeout=15) as r:
            b=r.read(MAX_BYTES+1)
            if len(b)>MAX_BYTES:raise ValueError('Response too large')
            return r.status,b
    except urllib.error.HTTPError as e:return e.code,b''

def probe(resolve=socket.getaddrinfo,request=get):
    host=urlsplit(ENDPOINT).hostname
    out={'endpoint':ENDPOINT,'dns':False,'https':False,'schema':False,'count':None,'ready':False,'coverage_certified':False}
    try:
        if not resolve(host,443,type=socket.SOCK_STREAM):raise OSError('No DNS answers')
        out['dns']=True
        status,body=request('https://'+host+'/robots.txt');out['https']=True
        if status==200:
            rules=urllib.robotparser.RobotFileParser();rules.parse(body.decode('utf-8',errors='replace').splitlines())
            if not rules.can_fetch(AGENT,ENDPOINT):raise PermissionError('robots guidance disallows endpoint')
        elif status not in (404,410):raise PermissionError('robots guidance unavailable: '+str(status))
        status,body=request(ENDPOINT);out['http_status']=status
        if status!=200:raise OSError('Endpoint HTTP '+str(status))
        raw=json.loads(body);jobs=raw.get('jobs') if isinstance(raw,dict) else None
        if not isinstance(jobs,list):raise ValueError('Unexpected jobs schema')
        out['schema']=True;out['count']=len(jobs)
        out['ready']=bool(jobs) and all(isinstance(j,dict) and j.get('id') and j.get('title') and j.get('absolute_url') and j.get('content') for j in jobs)
        if not out['ready']:out['error']='Empty or incomplete public listing; no live certification'
    except Exception as e:out['error']=f'{type(e).__name__}: {e}'
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path);a=p.parse_args();r=probe();s=json.dumps(r,indent=2)+'\n'
    if a.output:a.output.write_text(s)
    print(s,end='');return 0 if r['ready'] else 1
if __name__=='__main__':raise SystemExit(main())
