"""Conservative source-aware location evidence; never infer US from missing data."""
import json,re
STATES=set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
STATE_NAMES="Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|District of Columbia"
US=re.compile(r'\b(?:United States(?: of America)?|USA)\b|\bUS\b',re.I)
FOREIGN=re.compile(r'\b(?:India|Spain|Israel|Netherlands|Germany|Canada|United Kingdom|Ireland|France|Japan|Singapore|Australia|China|Brazil|Mexico|Poland|Switzerland|Sweden|Italy|Belgium|Philippines|Vietnam|Portugal|Romania|Czech Republic|South Korea)\b',re.I)
US_CODES={'us','usa','united states','united states of america'}
def classify(location,description='',source_scope=None):
    raw=str(location or ''); obj=location
    if isinstance(location,str):
        try:obj=json.loads(location)
        except ValueError:pass
    countries=[]
    def walk(x):
        if isinstance(x,dict):
            for k,v in x.items():
                if k.lower() in ('addresscountry','country','countrycode'):
                    if isinstance(v,dict):v=v.get('name') or v.get('@id') or ''
                    if isinstance(v,str) and v.strip():countries.append(v.lower().strip())
                else:walk(v)
        elif isinstance(x,list):
            for v in x:walk(v)
    walk(obj)
    if countries:
        if any(c in US_CODES for c in countries):return 'us','structured country field'
        if all(len(c)==2 or FOREIGN.fullmatch(c) for c in countries):return 'non_us','structured non-US country field'
    # Explicit country overrides state abbreviations, e.g. Ontario, CA.
    foreign=FOREIGN.search(raw)
    # Avoid lowercase pronoun "us" and ambiguous state abbreviations in isolation.
    explicit=bool(re.search(r'\b(?:United States(?: of America)?|USA)\b',raw,re.I) or re.search(r'\bUS\b',raw))
    if explicit:return 'us','explicit US location'
    if foreign:return 'unknown','foreign country mentioned; check alternate locations'
    if re.search(r'\b(?:remote|anywhere|worldwide|global)\b',raw,re.I):
        if re.search(r'\b(?:remote (?:within|in|from) the (?:United States|US)|(?:must|may) (?:reside|be based) in the (?:United States|US))\b',description,re.I):
            return 'us','explicit US remote eligibility in description'
        return 'unknown','remote geography requires verification'
    if re.search(r'(?:,|\s[-–]\s)\s*(?:'+STATE_NAMES+r')\s*$',raw,re.I) and not re.search(r'\b(?:Georgia|Washington|New York)\s*$',raw,re.I):
        return 'us','city plus full US state name'
    pairs={'sunnyvale, ca','san francisco, ca','san jose, ca','seattle, wa','bellevue, wa','austin, tx','dallas, tx','houston, tx','new york, ny','boston, ma','chicago, il','college park, md','rochester, ny','fremont, ca','atlanta, ga','washington, dc','arlington, va','jersey city, nj','redmond, wa','mountain view, ca','palo alto, ca','los angeles, ca','san diego, ca','denver, co','phoenix, az','portland, or'}
    if raw.strip().lower() in pairs:return 'us','known US city/state pair'
    # State abbreviations alone can overlap international province/country codes.
    # Only use an independently verified source scope as evidence, never merely a requested filter.
    if source_scope=='verified_us_only':return 'us','independently verified US-only source scope'
    return 'unknown','location resolution required'

def source_plan(company):
    mode=company.get('location_mode')
    if mode in ('country_prefilter','regional_prefilter') and company.get('location_filter_verified') is True:
        return mode
    if company.get('adapter') in ('amazon','smartrecruiters'):
        return 'country_prefilter_unverified'
    return 'postfilter'
