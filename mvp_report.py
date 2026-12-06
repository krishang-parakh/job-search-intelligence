"""Generate a portable first-run report from the merged collection artifact."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from html import escape
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import requests
from bs4 import BeautifulSoup
from pipeline import today, sponsorship_signals

ROLE = re.compile(r'business analyst|data analyst|data engineer|analytics engineer|business intelligence engineer|machine learning engineer|product analyst', re.I)
SENIOR = re.compile(r'\b(senior|sr|lead|staff|principal|architect|manager|iii|iv)\b', re.I)
SKILLS = ['SQL', 'Python', 'ETL', 'Tableau', 'Power BI', 'AWS', 'Excel', 'data modeling', 'data pipelines', 'machine learning']
YEARS = re.compile(r'(\d+)\s*\+?\s*(?:years?|yrs?)', re.I)


def verify(job):
    url = job['official_url']
    if urlsplit(url).hostname not in {'www.amazon.jobs', 'amazon.jobs'}:
        return
    response = requests.get(url, timeout=8, allow_redirects=False)
    if response.status_code != 200:
        return
    soup = BeautifulSoup(response.content, 'html.parser')
    text = soup.get_text(' ', strip=True)
    heading = soup.select_one('h1')
    if not heading or job['title'].casefold() not in heading.get_text(' ', strip=True).casefold() or 'apply now' not in text.lower():
        return
    parts = re.split('basic qualifications', text, flags=re.I)
    if len(parts) < 2:
        return
    required = re.split('preferred qualifications', parts[-1], flags=re.I)[0]
    years = [int(value) for value in YEARS.findall(required)]
    skills = [skill for skill in SKILLS if re.search(r'\b'+re.escape(skill)+r'\b', text, re.I)]
    if not years or max(years)>3 or len(skills)<3 or sponsorship_signals(text)['negative']:
        return
    return (job, skills, max(years))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('collection', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    data = json.loads(args.collection.read_text())
    cutoff = (today()-timedelta(days=9)).isoformat()
    candidates = [j for j in data['jobs'] if j['company']=='Amazon' and j['location'].endswith('USA') and ROLE.search(j['title']) and not SENIOR.search(j['title']) and cutoff <= (j.get('original_posted') or '')[:10] <= today().isoformat()]
    def check(job):
        try:
            return verify(job)
        except requests.RequestException as error:
            print(job['official_url'], type(error).__name__, file=sys.stderr)
    with ThreadPoolExecutor(6) as pool:
        matches = [result for result in pool.map(check,candidates) if result]
    cards = []
    for job, skills, years in matches:
        cards.append('<article><h2>'+escape(job['title'])+'</h2><p>Amazon · '+escape(job['location'])+' · '+str(years)+' years required</p><p>Your experience with '+escape(', '.join(skills[:4]))+' aligns with this role.</p><a href="'+escape(job['official_url'],quote=True)+'">Open posting ↗</a></article>')
    summary = f"{len(data['jobs']):,} collected listings · {len(candidates)} Amazon postings selected for verification · {len(matches)} matches"
    body = ''.join(cards) or '<p>No matches verified in this sample.</p>'
    args.output.write_text('<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Job Search Intelligence</title><style>body{max-width:760px;margin:5vh auto;padding:20px;background:#faf9f6;color:#183631;font:17px/1.5 system-ui}article{padding:18px 0;border-top:1px solid #bdc9c4}h2{margin:0}a{color:#006c57}</style><h1>Job Search Intelligence</h1><p>'+summary+'</p><p>First-run sample · '+today().isoformat()+' · 10-day window. Fit estimated from role, required experience and at least three matching skills. Posting dates come from the collection feed. Sponsorship may be unstated.</p>'+body)
    print(summary)


if __name__ == '__main__':
    main()
