# Geofabrik .osm.pbf -> dl/osm_oneway/<province>.json: every road a truck could use [dir, highway, ref, name, [[x, y], ...]] in 1e-5 degrees; dir 1 = along the line, -1 = against, 0 = both
import json,os,sys
sys.path.insert(0,os.path.abspath('dl/pylib'));import osmium
p,src=sys.argv[1:3];os.makedirs('dl/osm_oneway',exist_ok=True);out=[]
KIND={'motorway','trunk','primary','secondary','tertiary','unclassified','residential','road','service','living_street','track'}
fp=osmium.FileProcessor(src,osmium.osm.NODE|osmium.osm.WAY).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter('highway'))
for w in fp:
    if not w.is_way(): continue
    t=w.tags;h=t['highway']
    if h.removesuffix('_link') not in KIND: continue
    o=t.get('oneway','')
    d=1 if o in('yes','true','1') else -1 if o in('-1','reverse') else 0 if o in('no','false','0','reversible','alternating') else 1 if h in('motorway','motorway_link') or t.get('junction') in('roundabout','circular') else 0
    l=[[round(n.lon*1e5),round(n.lat*1e5)] for n in w.nodes if n.location.valid()]
    if len(l)>1: out.append([d,h,t.get('ref',''),t.get('name',''),l])
json.dump(out,open(f'dl/osm_oneway/{p}.json','w',encoding='utf-8'),separators=(',',':'));print(p,len(out),sum(1 for x in out if x[0]))
