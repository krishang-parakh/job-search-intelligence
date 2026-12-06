"""Bounded, public-only HTTP retrieval. No authentication or access-control bypass."""
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from functools import lru_cache
import time
AGENT='JobSearchIntelligence/2.0'

@lru_cache(maxsize=128)
def robots(origin):
    import requests
    response=requests.get(origin+'/robots.txt',headers={'User-Agent':AGENT},timeout=10,allow_redirects=False)
    if response.status_code in (404,410):return None
    if response.status_code!=200:raise PermissionError(f'Robots guidance unavailable (HTTP {response.status_code})')
    rule=RobotFileParser();rule.parse(response.text.splitlines());return rule

def public_request(url,params=None,payload=None):
    import requests
    u=urlsplit(url)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.port not in (None,443):raise ValueError('Public HTTPS URL required')
    # URL is provided by the reviewed employer config; disallow automatic redirects and proxy credentials.
    rule=robots(f'{u.scheme}://{u.netloc}')
    if rule and not rule.can_fetch(AGENT,url):raise PermissionError('robots.txt disallows path')
    if rule:
        delay=rule.crawl_delay(AGENT) or 0
        if delay>30:raise PermissionError('Crawl delay exceeds safe session budget')
        if delay:time.sleep(delay)
    for attempt in range(3):
        response=requests.request('POST' if payload is not None else 'GET',url,params=params,json=payload,headers={'User-Agent':AGENT,'Accept':'application/json,text/html'},timeout=25,allow_redirects=False)
        if response.status_code in (429,503) and attempt<2:
            header=response.headers.get('Retry-After','')
            if header and (not header.isdigit() or int(header)>30):raise RuntimeError('Server requested longer retry delay; defer this source')
            time.sleep(max(2**attempt,int(header or 0)));continue
        if 300<=response.status_code<400:raise RuntimeError('Redirect needs source revalidation')
        response.raise_for_status()
        if len(response.content)>15_000_000:raise ValueError('Oversized response; manual review')
        return response
    raise RuntimeError('Retry budget exhausted')

def public_json(url,params=None,payload=None):
    return public_request(url,params,payload).json()
