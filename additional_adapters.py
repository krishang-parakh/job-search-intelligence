"""Candidate public endpoints. All retrieval remains subject to approved source/robots checks."""
import re
from datetime import datetime
from urllib.parse import urlsplit


def pages(get, api, *, page_key, total_key, id_key, size=100, params=None, cap=10000):
    offset=0; expected=None; seen=set()
    while True:
        raw=get(api,{**(params or {}),'offset':offset,'limit':size} if page_key=='content' else {**(params or {}),'offset':offset,'result_limit':size})
        if not isinstance(raw,dict):raise ValueError('Invalid board response')
        rows,total=raw.get(page_key),raw.get(total_key)
        if raw.get('error') or not isinstance(rows,list) or type(total) is not int or total<0:raise ValueError('Invalid board response')
        if expected is None:expected=total
        elif total!=expected:raise ValueError('Board total changed during scan')
        if len(rows)>size or offset+len(rows)>total:raise ValueError('Inconsistent board count')
        if not rows and offset<total:raise ValueError('Premature end of pagination')
        for row in rows:
            if not isinstance(row,dict):raise ValueError('Invalid job row')
            key=str(id_key(row) or '')
            if not key or key in seen:raise ValueError('Missing or repeated posting identifier')
            seen.add(key);yield row,key
        offset+=len(rows)
        # A result cap must not masquerade as a complete board.
        if total>=cap and offset>=cap:raise ValueError('Board result cap reached; incomplete')
        if offset>=total:return


def smartrecruiters(co,get):
    board=co['board']
    if not re.fullmatch(r'[A-Za-z0-9_-]+',board):raise ValueError('Invalid board identifier')
    api=f'https://api.smartrecruiters.com/v1/companies/{board}/postings'
    for listing,key in pages(get,api,page_key='content',total_key='totalFound',id_key=lambda r:r.get('id'),params={'country':'US'}):
        if not re.fullmatch(r'[A-Za-z0-9_-]+',key):raise ValueError('Invalid posting ID')
        detail_url=f'{api}/{key}';d=get(detail_url)
        if not isinstance(d,dict) or str(d.get('id'))!=key or d.get('company',{}).get('identifier','').casefold()!=board.casefold():raise ValueError('Mismatched posting detail')
        if d.get('active') is not True:raise ValueError('Posting not verified listed during retrieval')
        sections=d.get('jobAd',{}).get('sections',{});desc='\n'.join(str(sections.get(k,{}).get('text') or '') for k in ('jobDescription','qualifications','additionalInformation'))
        url=d.get('postingUrl') or '';u=urlsplit(url)
        if u.scheme!='https' or u.hostname!='jobs.smartrecruiters.com' or not u.path.casefold().startswith('/'+board.casefold()+'/') or u.username or u.password:raise ValueError('Unverified official posting URL')
        if not d.get('name') or not sections.get('jobDescription',{}).get('text'):raise ValueError('Missing job description')
        loc=d.get('location') or listing.get('location') or {}
        yield dict(company=co['company'],requisition_id=d.get('refNumber') or listing.get('refNumber') or d.get('jobId') or key,title=d['name'],location=', '.join(str(loc[k]) for k in ('city','region','country') if loc.get(k)),official_url=url,source_url=detail_url,description=desc,employment_type=(d.get('typeOfEmployment') or listing.get('typeOfEmployment') or {}).get('label',''),original_posted='',date_confidence='unknown',active_status='listed',active_evidence=detail_url,source_kind='smartrecruiters')
        # releasedDate is publication, not proven original date: intentionally not promoted.


def amazon(co,get):
    api='https://www.amazon.jobs/en/search.json'
    for j,key in pages(get,api,page_key='jobs',total_key='hits',id_key=lambda r:r.get('id_icims') or r.get('id'),params={'sort':'recent','country[]':'USA'}):
        path=j.get('job_path') or ''
        if not re.match(r'^/(?:en/)?jobs/\d+(?:/[^?#]*)?$',path) or '..' in path:raise ValueError('Invalid Amazon posting path')
        if not j.get('title') or not j.get('description') or not j.get('basic_qualifications'):raise ValueError('Incomplete Amazon posting')
        desc='\n'.join(str(j.get(k) or '') for k in ('description','basic_qualifications','preferred_qualifications'))
        try:posted=datetime.strptime(str(j.get('posted_date','')).strip(),'%B %d, %Y').date().isoformat()
        except ValueError:posted=''
        yield dict(company=co['company'],requisition_id=key,title=j['title'],location=j.get('normalized_location') or j.get('location') or '',official_url='https://www.amazon.jobs'+path,source_url=api,description=desc,department=j.get('business_category',''),original_posted=posted,date_confidence='low' if posted else 'unknown',active_status='listed',active_evidence=api,source_kind='amazon')
