"""Read-only network diagnostic. Never bypass environment networking or start paid compute."""
import argparse, json, socket
from urllib.parse import urlsplit
from pathlib import Path

HOSTS=('github.com','boards-api.greenhouse.io','api.lever.co','api.ashbyhq.com','www.dol.gov')

def check_hosts(hosts=HOSTS, resolver=socket.getaddrinfo):
    results=[]
    for host in sorted(set(hosts)):
        try:
            addresses=resolver(host,443,type=socket.SOCK_STREAM)
            if not addresses:raise OSError('Empty DNS response')
            results.append({'host':host,'dns':'resolved'})
        except OSError as e:
            results.append({'host':host,'dns':'blocked_or_failed','error':str(e)})
    return {'dns_ready':bool(results) and all(r['dns']=='resolved' for r in results),'hosts':results,'http_validated':False,'coverage_certified':False}

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path);a=p.parse_args()
    report=check_hosts();s=json.dumps(report,indent=2)+'\n'
    if a.output:a.output.write_text(s)
    print(s,end='');return 0 if report['dns_ready'] else 1

if __name__=='__main__':raise SystemExit(main())
