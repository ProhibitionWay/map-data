# National Road Network BC (geopackage) -> data/bc_nrn/c*.json
import json,os,sqlite3,struct
os.makedirs('data/bc_nrn',exist_ok=True)
c=sqlite3.connect('file:dl/nrn_bc/NRN_BC_14_0_GPKG_en.gpkg?mode=ro',uri=True);b=[];k=0;bad=0
def wkb(d,o):
    e='<' if d[o]==1 else '>';t=struct.unpack_from(e+'I',d,o+1)[0];o+=5;dim=2+(t//1000 in(1,2))+2*(t//1000==3)
    if t&0x80000000: dim+=1;t&=0x0fffffff
    t%=1000
    if t==2:
        n=struct.unpack_from(e+'I',d,o)[0];v=struct.unpack_from(e+'%dd'%(n*dim),d,o+4);return [[[round(v[q*dim],5),round(v[q*dim+1],5)] for q in range(n)]],o+4+8*n*dim
    if t==5:
        n=struct.unpack_from(e+'I',d,o)[0];o+=4;r=[]
        for _ in range(n): x,o=wkb(d,o);r+=x
        return r,o
    raise ValueError(t)
for n,h,al,cl,p,g in c.execute('select L_STNAME_C,RTNUMBER1,RTENAME1EN,ROADCLASS,PAVSTATUS,geom from NRN_BC_14_0_ROADSEG'):
    try: L,_=wkb(g,8+{0:0,1:32,2:48,3:48,4:64}[(g[3]>>1)&7])
    except Exception: bad+=1;continue
    b.append((dict(n=n,h=h,al=al,c=cl,p=p),L))
    if len(b)==8000: json.dump(b,open(f'data/bc_nrn/c{k}.json','w'));b=[];k+=1
json.dump(b,open(f'data/bc_nrn/c{k}.json','w'));print('nrn chunks',k+1,'bad',bad)
