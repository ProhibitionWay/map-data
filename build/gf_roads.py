# Geofabrik .osm.pbf -> dl/osm_roads/<province>.json: roads a truck may use, with what decides if they are worth adding:
# [dir, highway, name, ref, surface, tracktype, access, [[x, y], ...]] in 1e-5 degrees
import json,os,sys
sys.path.insert(0,os.path.abspath('dl/pylib'));import osmium
p,src=sys.argv[1:3];os.makedirs('dl/osm_roads',exist_ok=True);out=[]
KIND={'motorway','trunk','primary','secondary','tertiary','unclassified','residential','living_street','track','service','road'}|{k+'_link' for k in ('motorway','trunk','primary','secondary','tertiary')}
for w in osmium.FileProcessor(src).with_locations().with_filter(osmium.filter.KeyFilter('highway')):
    if not w.is_way(): continue
    t=w.tags;h=t.get('highway')
    if h not in KIND or t.get('area')=='yes': continue
    l=[[round(n.lon*1e5),round(n.lat*1e5)] for n in w.nodes if n.location.valid()]
    if len(l)<2: continue
    o=t.get('oneway','');d=1 if o in('yes','true','1') else -1 if o in('-1','reverse') else 0 if o in('no','false','0','reversible','alternating') else 1 if h in('motorway','motorway_link') or t.get('junction') in('roundabout','circular') else 0
    a=t.get('hgv') or t.get('motor_vehicle') or t.get('vehicle') or t.get('access') or ''
    out.append([d,h,t.get('name',''),t.get('ref',''),t.get('surface',''),t.get('tracktype','') or t.get('service','') or ('abandoned' if t.get('abandoned') else ''),a,l])
json.dump(out,open(f'dl/osm_roads/{p}.json','w',encoding='utf-8'),ensure_ascii=False,separators=(',',':'));print(p,len(out))
