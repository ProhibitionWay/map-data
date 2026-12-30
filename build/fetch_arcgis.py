# Resumable download of a whole ArcGIS layer: fetch_arcgis.py <url> <outdir> <fields> [workers]
import json,sys,time,os,urllib.parse,urllib.request
from concurrent.futures import ThreadPoolExecutor
U,D,F=sys.argv[1:4];W=int(sys.argv[4]) if len(sys.argv)>4 else 4
os.makedirs(D,exist_ok=True)
def q(**p):
    d=urllib.parse.urlencode(dict(p,f='json')).encode()
    for t in range(6):
        try:
            r=json.load(urllib.request.urlopen(U+'/query',d,timeout=120))
            if 'error' in r: raise RuntimeError(str(r['error'])[:200])
            return r
        except Exception as e:
            if t==5: raise
            time.sleep(2*(t+1))
meta=json.load(urllib.request.urlopen(U+'?f=json',timeout=60));oid=meta.get('objectIdField') or next(f['name'] for f in meta['fields'] if f['type'].endswith('OID'))
idf=f'{D}/ids.json'
if os.path.exists(idf): ids=json.load(open(idf))
else:
    ids=sorted(q(where='1=1',returnIdsOnly='true')['objectIds']);json.dump(ids,open(idf,'w'))
N=1000;todo=[i for i in range(0,len(ids),N) if not os.path.exists(f'{D}/c{i//N}.json')]
print('ids',len(ids),'chunks to do',len(todo),flush=True);T=time.time();done=0
def one(i):
    b=ids[i:i+N]
    r=q(where=f'{oid}>={b[0]} AND {oid}<={b[-1]}',outFields=F,outSR=4326,geometryPrecision=5)
    if r.get('exceededTransferLimit') or len(r['features'])<len(b)*0.98: raise RuntimeError(f'chunk {i}: {len(r["features"])} of {len(b)}')
    p=f'{D}/c{i//N}.json'
    json.dump([(f['attributes'],(f.get('geometry') or {}).get('paths') or (f.get('geometry') or {}).get('rings') or []) for f in r['features']],open(p+'.tmp','w'));os.replace(p+'.tmp',p)
with ThreadPoolExecutor(W) as ex:
    for _ in ex.map(one,todo):
        done+=1
        if done%50==0: print(done,'of',len(todo),int(time.time()-T),'s',flush=True)
print('COMPLETE',int(time.time()-T),'s')
