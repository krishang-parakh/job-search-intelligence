"""Offline resume-evidence shortlist. Private profile supplied at runtime.
Scores are heuristic triage, never final eligibility or confirmed matches.
"""
import argparse,json,re,html
from datetime import date,timedelta
from pathlib import Path
from sponsorship import signals
def clean(s):
    return ' '.join(html.unescape(re.sub(r'<[^>]*>',' ',str(s or ''))).lower().split())
def hits(text,terms):
    return [t for t in terms if re.search(r'(?<!\w)'+re.escape(t.lower())+r'(?!\w)',text)]
from location_policy import classify

def evaluate(job,profile):
    title=clean(job.get('title'));desc=clean(job.get('description'))
    if re.search(r'\b(senior|sr\.?|principal|staff|director|architect|lead|head|vice president)\b',title):
        return {'status':'seniority_review','fit_score':None}
    if not hits(title,profile['target_titles']):return {'status':'role_mismatch','fit_score':None}
    loc,loc_evidence=classify(job.get('location'),desc,job.get('verified_location_scope'))
    if loc=='non_us':return {'status':'non_us','fit_score':None}
    if re.search(r'\b(?:intern|internship)\b',title) and not profile.get('include_internships',False):
        return {'status':'internship_review','fit_score':None}
    if not desc:return {'status':'description_required','fit_score':None,'location_signal':loc,'location_evidence':loc_evidence}
    if signals(desc)['negative']:return {'status':'sponsorship_restriction','fit_score':None}
    posted=str(job.get('original_posted') or '')[:10]
    if posted:
        try:
            d=date.fromisoformat(posted)
            if d<date.today()-timedelta(days=profile.get('freshness_days',15)-1) or d>date.today():
                return {'status':'outside_window','fit_score':None}
        except ValueError:
            pass
    
    years=[int(x) for x in re.findall(r'\b(\d+)\s*(?:\+|-\s*\d+)?\s+years?\s+(?:of\s+)?(?:[\w-]+\s+){0,4}experience\b',desc)]
    if years and max(years)>profile.get('maximum_years',4):return {'status':'experience_review','fit_score':None,'years_detected':years}
    options=[]
    for variant in profile['variants']:
        evidence={};scores={}
        for category,weight in [('skills',30),('responsibilities',25),('achievements',20),('industry',5),('education',5)]:
            terms=variant.get(category,[]);matched=hits(desc,terms);evidence[category]=matched
            # Positive overlap only; absent evidence is not invented.
            target=max(1,int(variant.get('targets',{}).get(category,4)))
            scores[category]=weight*min(1,len(matched)/target)
        scores['experience']=15 if years and max(years)<=profile.get('experience_years',3) else 7.5
        options.append({'variant':variant['name'],'fit_score':round(sum(scores.values()),1),'evidence':evidence,'components':scores})
    best=max(options,key=lambda x:x['fit_score'])
    return {**best,'status':'verification' if best['fit_score']>=profile.get('minimum_fit',75) else 'below_threshold',
            'location_signal':loc,'location_evidence':loc_evidence,'years_detected':years,'sponsorship_signal':signals(desc)['status'],
            'gaps':['Verify required qualifications and US location','Verify original posting date and live application','Verify comparable employer sponsorship evidence'],
            'method':'heuristic keyword evidence; not a semantic or confirmed match'}
def shortlist(artifact,profile):
    rows=[];counts={}
    for j in artifact['jobs']+artifact.get('fallback_candidates',[]):
        result=evaluate(j,profile);status=result['status'];counts[status]=counts.get(status,0)+1
        if status in ('verification','description_required'):
            rows.append({**{k:j.get(k) for k in ('company','title','location','official_url','source_url','requisition_id','original_posted')},**result})
    rows.sort(key=lambda x:x['fit_score'] or 0,reverse=True)
    return {'counts':counts,'candidates':rows,'confirmed':[]}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('artifact');p.add_argument('profile');p.add_argument('output');a=p.parse_args()
    result=shortlist(json.loads(Path(a.artifact).read_text()),json.loads(Path(a.profile).read_text()))
    Path(a.output).write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result['counts']))
