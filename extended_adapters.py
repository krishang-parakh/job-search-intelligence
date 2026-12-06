"""Candidate adapters for public employer career frontends. Never authenticate or bypass blocks.
Protocol references: https://github.com/danielhagever/job-board-apis .
All rows are discovery candidates, not verified jobs. Caps, inconsistent counts and missing
fields fail closed. Employer permission and live scope must be checked separately.
"""
import re
from urllib.parse import urlsplit, urljoin
from portal_discovery import parse_detail
from transport import public_request


def origin(co):
    u=urlsplit(co.get('feed_url') or co['career_url'])
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.port not in (None,443):
        raise ValueError('Invalid HTTPS board')
    return f'https://{u.hostname}'


def safe_url(value, base):
    if not value:raise ValueError('Missing posting link')
    url=urljoin(base+'/',str(value));u=urlsplit(url)
    if u.scheme!='https' or u.netloc!=urlsplit(base).netloc or u.username or u.password:
        raise ValueError('Unverified cross-host detail link')
    return url


def records(co, kind, key, title, loc, description, url, api, **extra):
    if not key or not title or not description or not str(description).strip():raise ValueError('Incomplete posting detail')
    return dict(company=co['company'],source_kind=kind,requisition_id=str(key),title=title,location=str(loc or ''),description=description,official_url=url,source_url=api,active_evidence=api,active_status='listed',original_posted='',date_confidence='unknown',**extra)


def paginate(page, cap=10000):
    offset=0; expected=None; seen=set()
    while True:
        total, rows=page(offset)
        if type(total) is not int or total<0 or not isinstance(rows,list):raise ValueError('Invalid page schema')
        if expected is None:expected=total
        elif total!=expected:raise ValueError('Board count changed')
        if expected>=cap:raise ValueError('Source count reaches cap; partition and verify manually')
        if offset+len(rows)>expected or (not rows and offset<expected):raise ValueError('Truncated or inconsistent pagination')
        for key,row in rows:
            key=str(key or '')
            if not key or key in seen:raise ValueError('Missing or duplicate posting ID')
            seen.add(key);yield key,row
        offset+=len(rows)
        if offset>=expected:return
        if offset>=cap:raise ValueError('Source cap reached; partition and verify manually')


def oracle(co,get):
    base=origin(co);site=co['board'];root=base+'/hcmRestApi/resources/latest/'
    if not re.fullmatch(r'[A-Za-z0-9_]+',site):raise ValueError('Invalid Oracle site')
    sites=get(root+'recruitingCESites',{'onlyData':'true','limit':200}).get('items',[])
    if not any(s.get('SiteNumber')==site for s in sites):raise ValueError('Oracle site not found in site directory')
    api=root+'recruitingCEJobRequisitions'
    def page(offset):
        if offset>=10000:raise ValueError('Oracle search cap reached')
        r=get(api,{'onlyData':'true','expand':'requisitionList.secondaryLocations','finder':f'findReqs;siteNumber={site},limit=200,offset={offset},sortBy=POSTING_DATES_DESC'})
        item=r['items'][0];rows=item.get('requisitionList')
        if not isinstance(rows,list):raise ValueError('Oracle missing expanded list')
        return item['TotalJobsCount'],[(j.get('Id'),j) for j in rows]
    for key,j in paginate(page):
        if not re.fullmatch(r'[0-9]+',key):raise ValueError('Invalid Oracle job ID')
        detail=root+'recruitingCEJobRequisitionDetails';d=get(detail,{'expand':'all','onlyData':'true','finder':f'ById;Id="{key}",siteNumber={site}'})['items'][0]
        if str(d.get('Id') or key)!=key:raise ValueError('Oracle mismatched detail')
        desc='\n'.join(str(d.get(k) or '') for k in ('ExternalDescriptionStr','ExternalResponsibilitiesStr','ExternalQualificationsStr'))
        if not d.get('ExternalDescriptionStr'):raise ValueError('Missing Oracle description')
        url=f'{base}/hcmUI/CandidateExperience/en/sites/{site}/job/{key}'
        yield records(co,'oracle',key,d.get('Title') or j.get('Title'),d.get('PrimaryLocation') or j.get('PrimaryLocation'),desc,url,detail)


def jibe(co,get):
    base=origin(co);api=base+'/api/jobs'
    def page(offset):
        if offset%100:raise ValueError('Short nonfinal Jibe page')
        r=get(api,{'page':offset//100+1,'limit':100,'sortBy':'posted_date','descending':'true'})
        rows=[x['data'] for x in r['jobs']]
        return r['totalCount'],[(x.get('req_id') or x.get('id'),x) for x in rows]
    for key,j in paginate(page):
        url=safe_url(j.get('url') or j.get('job_url') or ('/jobs/'+str(j['id']) if j.get('id') else ''),base)
        loc=', '.join(str(j[k]) for k in ('city','state','country') if j.get(k))
        yield records(co,'jibe',key,j.get('title'),loc,j.get('description'),url,api)


def phenom(co,get,request=public_request):
    base=origin(co);api=base+'/widgets'
    def page(offset):
        r=get(api,payload={'ddoKey':'refineSearch','jobs':True,'from':offset,'size':100,'sort':{'order':'desc','field':'dateCreated'}})['refineSearch']
        return r['totalHits'],[(j.get('jobSeqNo') or j.get('reqId'),j) for j in r['data']['jobs']]
    for key,j in paginate(page,cap=9900):
        # Use an actual returned detail URL, not an Apply URL or guessed job ID.
        url=safe_url(j.get('jobUrl') or j.get('url'),base)
        desc=j.get('description') or j.get('jobDescription')
        if not desc:
            rows=list(parse_detail(request(url).text,url,co['company']))
            if len(rows)!=1:raise ValueError('Phenom detail missing structured description')
            desc=rows[0]['description']
        yield records(co,'phenom',j.get('reqId') or key,j.get('title') or j.get('jobTitle'),j.get('location'),desc,url,api)


def eightfold(co,get):
    base=origin(co);domain=co['board'];api=base+'/api/pcsx/search'
    if not re.fullmatch(r'[a-z0-9.-]+',domain):raise ValueError('Invalid Eightfold domain')
    def page(offset):
        r=get(api,{'domain':domain,'query':'','location':'','start':offset})['data']
        return r['count'],[(j.get('id') or j.get('positionId'),j) for j in r['positions']]
    for key,j in paginate(page):
        detail=base+'/api/pcsx/position_details';d=get(detail,{'domain':domain,'position_id':key})['data']
        url=safe_url(j.get('positionUrl') or d.get('positionUrl'),base)
        yield records(co,'eightfold',key,j.get('name'),j.get('locations'),d.get('jobDescription'),url,detail)
