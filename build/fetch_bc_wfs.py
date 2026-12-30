import json,sys,re,time,urllib.parse,urllib.request
from concurrent.futures import ThreadPoolExecutor
t,out,P=sys.argv[1:4]
def get(raw=False,**p):
    u=f"https://openmaps.gov.bc.ca/geo/pub/{t}/ows?"+urllib.parse.urlencode(dict(service='WFS',version='2.0.0',request='GetFeature',typeNames='pub:'+t,**p))
    for i in range(4):
        try:
            b=urllib.request.urlopen(u,timeout=90).read();return b.decode() if raw else json.loads(b)
        except Exception:
            if i==3: raise
            time.sleep(2)
n=int(re.search(r'numberMatched="(\d+)"',get(True,resultType='hits')).group(1));g=get(count=1,outputFormat='application/json')['features'][0]['geometry_name'];print(t,n,flush=True)
def one(s): return get(count=10000,startIndex=s,sortBy='OBJECTID',propertyName=P+','+g,outputFormat='application/json',srsName='EPSG:4326')['features']
o=[]
with ThreadPoolExecutor(5) as ex:
    for fs in ex.map(one,range(0,n,10000)):
        o+=[(f['properties'],[[[round(c[0],5),round(c[1],5)] for c in l] for l in ([f['geometry']['coordinates']] if f['geometry']['type']=='LineString' else f['geometry']['coordinates'])]) for f in fs if f['geometry'] and 'Line' in f['geometry']['type']]
json.dump(o,open(out,'w'));print(t,'saved',len(o))
