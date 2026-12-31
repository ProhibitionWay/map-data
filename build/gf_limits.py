# Geofabrik extracts -> dl/osm_limits_gf/<province>.json, same rows as osm_limits.py: [maxspeed, highway, ref, [[lon, lat], ...]]
import json,os,sqlite3,struct,sys,zipfile,shutil
p,src=sys.argv[1:3];os.makedirs('dl/osm_limits_gf',exist_ok=True);out=[]
if src.endswith('.zip'):
    z=zipfile.ZipFile(src);n=next(x for x in z.namelist() if x.endswith('.gpkg'));f=src[:-4]+'.gpkg'
    if not os.path.exists(f):
        with z.open(n) as a,open(f+'.t','wb') as b: shutil.copyfileobj(a,b,1<<22)
        os.replace(f+'.t',f)
    c=sqlite3.connect(f'file:{f}?mode=ro',uri=True)
    t=next(r[0] for r in c.execute('select table_name from gpkg_contents') if 'roads' in r[0]);g=c.execute('select column_name from gpkg_geometry_columns where table_name=?',(t,)).fetchone()[0]
    for v,k,ref,b in c.execute(f'select maxspeed,fclass,ref,"{g}" from "{t}" where maxspeed>0'):
        o=8+[0,32,48,48,64][(b[3]>>1)&7]
        def read(o):
            e='<' if b[o] else '>';ty,n=struct.unpack_from(e+'II',b,o+1);o+=9
            if ty==5:
                r=[]
                for _ in range(n): x,o=read(o);r+=x
                return r,o
            v=struct.unpack_from(f'{e}{2*n}d',b,o);return [[[round(v[i],5),round(v[i+1],5)] for i in range(0,2*n,2)]],o+16*n
        for l in read(o)[0]: out.append([str(v),k,ref or '',l])
else:
    sys.path.insert(0,os.path.abspath('dl/pylib'));import osmium
    fp=osmium.FileProcessor(src,osmium.osm.NODE|osmium.osm.WAY).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter('maxspeed'))
    for w in fp:
        if w.is_way() and 'highway' in w.tags: out.append([w.tags['maxspeed'],w.tags['highway'],w.tags.get('ref',''),[[round(n.lon,5),round(n.lat,5)] for n in w.nodes if n.location.valid()]])
json.dump(out,open(f'dl/osm_limits_gf/{p}.json','w'),separators=(',',':'));print(p,len(out))
