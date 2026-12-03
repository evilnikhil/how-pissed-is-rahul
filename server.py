import json, time, re, threading, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from email.utils import parsedate_to_datetime
import os
os.chdir(Path(__file__).parent)
lock=threading.Lock(); cache={}; ttl=900
rules=[(r'\b(defeat|loses?|lost|rout|setback|defection|quits?|splits?)\b',12),(r'\b(slams?|attacks?|criticises?|criticizes?|rejects?|accuses?|alleges?)\b',5),(r'\b(wins?|victory|acquitted|relief|united|unity)\b',-10)]
def fetch(q):
 url='https://news.google.com/rss/search?'+urllib.parse.urlencode({'q':q,'hl':'en-IN','gl':'IN','ceid':'IN:en'})
 req=urllib.request.Request(url,headers={'User-Agent':'RageIndex/1.0'})
 with urllib.request.urlopen(req,timeout=15) as f: root=ET.fromstring(f.read())
 return root.findall('./channel/item')
def update():
 global cache
 with lock:
  if cache and time.time()-cache['checked']<ttl:return cache
  events=[]; seen=set(); errors=[]; successful=0
  for q in ['"Rahul Gandhi" when:1d','"Congress" "BJP" India when:1d']:
   try: items=fetch(q); successful+=1
   except Exception as e: errors.append(str(e)); continue
   for i in items:
    title=i.findtext('title',''); source=i.findtext('source',''); date=i.findtext('pubDate',''); link=i.findtext('link','')
    try: age=(time.time()-parsedate_to_datetime(date).timestamp())/3600
    except Exception: continue
    if not 0<=age<=24 or not re.search(r'rahul gandhi|congress',title,re.I):continue
    key=re.sub(r'[^a-z0-9 ]','',title.lower().rsplit(' - ',1)[0]); words=set(key.split())
    if any(len(words & old)/max(1,len(words|old))>.65 for old in seen):continue
    seen.add(frozenset(words))
    # Avoid assigning direction when headline does not explicitly identify the subject.
    subject=re.match(r'^(?:rahul gandhi|congress)\b',title,re.I)
    points=0
    if subject:
     for pattern,p in rules:
      if re.search(pattern,title,re.I): points=p;break
    points=round(points*(1-age/48))
    events.append(dict(title=title,source=source,date=date,url=link,points=points,age=age))
  events.sort(key=lambda e:(-abs(e['points']),e['age']))
  events=events[:8]; score=max(0,min(100,40+sum(e['points'] for e in events))) if events else None
  if not successful and cache:return dict(cache,stale=True,errors=errors)
  cache=dict(checked=time.time(),score=score,events=events,errors=errors,stale=False);return cache
class Handler(SimpleHTTPRequestHandler):
 def do_GET(self):
  if self.path.split('?')[0]=='/api/news':
   data=json.dumps(update()).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
  else:super().do_GET()
if __name__=='__main__':ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','8000'))),Handler).serve_forever()
