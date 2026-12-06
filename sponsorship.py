"""Conservative evidence triage: signals are not a final sponsorship decision."""
import csv, re
from datetime import date, datetime
from urllib.parse import urlsplit

DOL_SOURCE='https://www.dol.gov/agencies/eta/foreign-labor/performance'
NEGATIVE=(r'\b(?:no|without)\s+(?:employment\s+|work\s+|visa\s+|immigration\s+)?sponsorship\b',r'\b(?:will not|cannot|can not|does not|do not|unable to|not able to)\s+(?:provide\s+|offer\s+|support\s+)?(?:employment\s+|work\s+|visa\s+|immigration\s+)?sponsor(?:ship)?\b',r'\bsponsorship\s+(?:is\s+)?(?:not available|not provided|not offered|unavailable)\b',r'\b(?:u\.?s\.?|united states)\s+citizens?\s+only\b',r'\b(?:must|are required to)\s+be\s+(?:a\s+)?(?:u\.?s\.?|united states)\s+citizen\b')
NEGATIVE += (r'\bwithout\s+(?:the\s+)?(?:need\s+for\s+)?(?:current\s+or\s+future\s+|now\s+or\s+in\s+the\s+future\s+|employer\s+|visa\s+)*sponsorship\b', r'\b(?:not|no longer)\s+(?:eligible\s+for|able\s+to\s+receive)\s+(?:visa\s+)?sponsorship\b', r'\bsponsorship\s+(?:now\s+or\s+in\s+the\s+future\s+)?(?:will\s+not\s+be|is\s+not)\s+(?:available|provided|offered)\b')
POSITIVE=(r'\b(?:will|may|can)\s+(?:consider|provide|offer|support)\s+(?:employment\s+|work\s+|visa\s+|immigration\s+|h-?1b\s+)?sponsorship\b',r'\b(?:visa|immigration|employment|h-?1b)\s+sponsorship\s+(?:is\s+)?(?:available|offered|considered)\b')

def signals(description):
    text=' '.join(str(description or '').lower().split())
    neg=[m.group() for p in NEGATIVE for m in re.finditer(p,text)]
    pos=[m.group() for p in POSITIVE for m in re.finditer(p,text)]
    return {'status':'conflict_review' if neg and pos else 'restriction_review' if neg else 'positive_review' if pos else 'unknown','negative':list(dict.fromkeys(neg)),'positive':list(dict.fromkeys(pos))}

def normalize(s):
    return ' '.join(re.findall(r'[a-z0-9]+',str(s or '').casefold()))

def recent_lca(rows, *, legal_names, soc_codes, as_of, source_url):
    """Return certified comparable H-1B LCA evidence candidates; not petition approvals.
    Exact reviewed legal names and SOC codes are required; no fuzzy parent matching.
    Caller supplies observed official CSV rows and must verify their provenance.
    """
    u=urlsplit(source_url)
    if u.scheme!='https' or u.hostname not in ('dol.gov','www.dol.gov') or not u.path.startswith('/agencies/eta/foreign-labor/') or u.username or u.password:
        raise ValueError('Official DOL source required')
    names={normalize(n) for n in legal_names if normalize(n)};codes=set(soc_codes)
    if not names or not codes or not all(re.fullmatch(r'\d{2}-\d{4}',c) for c in codes):raise ValueError('Reviewed legal names and SOC codes required')
    out=[];seen=set()
    for r in rows:
        if normalize(r.get('EMPLOYER_NAME')) not in names or str(r.get('SOC_CODE','')).strip() not in codes:continue
        if str(r.get('VISA_CLASS','')).strip().upper()!='H-1B' or str(r.get('CASE_STATUS','')).strip().upper()!='CERTIFIED':continue
        try:d=date.fromisoformat(str(r.get('DECISION_DATE',''))[:10])
        except ValueError:
            try:d=datetime.strptime(str(r.get('DECISION_DATE','')),'%m/%d/%Y').date()
            except ValueError:continue
        if not 0<=(as_of-d).days<=730:continue
        case=str(r.get('CASE_NUMBER','')).strip()
        if not case or case in seen:continue
        seen.add(case);out.append({'case_number':case,'employer':r['EMPLOYER_NAME'],'soc_code':r['SOC_CODE'],'job_title':r.get('JOB_TITLE',''),'decision_date':d.isoformat(),'source_url':source_url,'status':'historical_lca_review','limitation':'Certified LCA is not proof of an approved H-1B petition or current role sponsorship.'})
    return sorted(out,key=lambda r:r['decision_date'],reverse=True)

def read_lca_csv(path, **kwargs):
    with open(path,newline='',encoding='utf-8-sig') as f:return recent_lca(csv.DictReader(f),**kwargs)
