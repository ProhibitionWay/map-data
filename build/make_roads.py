# Road files for the app, one per 0.5 x 0.5 degree cell -> out/roads/<x>_<y>.json
# {"v":1,"n":[names],"r":[[nameIdx,altIdx,kind,x0,y0,dx,dy,...],...]}  x,y = degrees * 1e5. kind: 1 highway 2 paved 3 gravel 4 lease/resource/minor
import json,glob,math,os,re,sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
def simp(p,tol=3.0):
    if len(p)<3: return p
    kx=math.cos(math.radians(p[0][1]))*1.1132;ky=1.112;keep=[0,len(p)-1];st=[(0,len(p)-1)]
    while st:
        a,b=st.pop();ax,ay=p[a];bx,by=p[b];dx,dy=(bx-ax)*kx,(by-ay)*ky;L=dx*dx+dy*dy;m=0;mi=-1
        for i in range(a+1,b):
            px,py=(p[i][0]-ax)*kx,(p[i][1]-ay)*ky;t=0 if L==0 else max(0,min(1,(px*dx+py*dy)/L));d=(px-t*dx)**2+(py-t*dy)**2
            if d>m: m=d;mi=i
        if m>tol*tol: keep.append(mi);st+=[(a,mi),(mi,b)]
    return [p[i] for i in sorted(keep)]
S=lambda v:'' if v in(None,'None') else str(v).strip()
def hw(v): v=S(v);return 'Hwy '+v if re.fullmatch(r'\d+[A-Z]*',v) else ''
def title(n): return re.sub(r"\b([A-Z])([A-Z']+)\b",lambda m:m[1]+m[2].lower(),n) if n.isupper() else n
def ab(a):
    n=S(a['NAME']);t=a['FEATURE_TYPE']
    if t in(1,2): return None
    return n,hw(a['HWY_NUMBER']),1 if S(a['HWY_NUMBER']) else 2 if t in(3,6,7,8,9) else 3 if t in(4,5) else 4
def bc(a):   # National Road Network (the provincial atlas is "Access Only": never republish it)
    n=S(a['n']);h=hw(a['h']);al=S(a['al']);al='' if al in(n,'Unknown') else al;c=a['c']
    if c=='Alleyway / Lane': return None
    return ('' if n=='Unknown' else n),h or al,1 if h else 2 if a['p']=='Paved' else 4 if c.startswith('Resource') else 3
def ften(a): return None if a['LIFE_CYCLE_STATUS_CODE']!='ACTIVE' else ('FSR '+S(a['MAP_LABEL']) if a['FILE_TYPE_CODE']=='B40' else '','',4)
def og(a): return None if re.search('cancel|refus|withdr|expire',S(a['STATUS']),re.I) else (S(a['ROAD_NUMBER']) and 'OG road '+S(a['ROAD_NUMBER']),'',4)
def sk(a):
    n=S(a.get('POSTEDNAME')) or S(a.get('ROADNAME')) or S(a.get('RTENAME1EN'));h=hw(a.get('RTNUMBER1'))
    return title(n),h,1 if h else 2 if a.get('PAVSTATUS')==1 else 3 if n else 4
SRC=[('data/ab_full/c*.json',ab),('data/bc_nrn/c*.json',bc),('data/bc_ften_full.json',ften),('data/bc_og_full.json',og),('data/sk_ROADSEG/c*.json',sk),('data/sk_OTHERROAD_OFFICIAL/c*.json',sk),('data/sk_RURALROAD_OFFICIAL/c*.json',sk)]
def work(j):
    f,i=j;o=[]
    for a,ls in json.load(open(f)):
        k=SRC[i][1](a)
        if not k: continue
        for l in ls:
            p=[(round(c[0]*1e5),round(c[1]*1e5)) for c in l];p=[c for q,c in enumerate(p) if q==0 or c!=p[q-1]]
            if len(p)>1: o.append((k,simp([tuple(c) for c in p])))
    return o
def join(W,tol=25.0):
    """Loose ends within tol metres of another road get tied to it: the point is put into that road and the end moves there."""
    deg=defaultdict(int)
    for k,p in W: deg[p[0]]+=1;deg[p[-1]]+=1
    G=defaultdict(list);C=300                       # grid of 0.003 degrees over the segments near loose ends only
    loose=defaultdict(list)
    for i,(k,p) in enumerate(W):
        for e in(0,-1):
            if deg[p[e]]==1: loose[(p[e][0]//C,p[e][1]//C)].append((i,e))
    want={(x+a,y+b) for x,y in loose for a in(-1,0,1) for b in(-1,0,1)}
    for i,(k,p) in enumerate(W):
        for q in range(1,len(p)):
            (ax,ay),(bx,by)=p[q-1],p[q]
            for x in range(min(ax,bx)//C,max(ax,bx)//C+1):
                for y in range(min(ay,by)//C,max(ay,by)//C+1):
                    if (x,y) in want: G[(x,y)].append((i,q))
    ins=defaultdict(list);n=0
    for (cx,cy),es in loose.items():
        segs={z for a in(-1,0,1) for b in(-1,0,1) for z in G.get((cx+a,cy+b),())}
        for i,e in es:
            px,py=W[i][1][e];kx=math.cos(math.radians(py/1e5))*1.1132;ky=1.112;best=None
            for j,q in segs:
                if j==i: continue
                (ax,ay),(bx,by)=W[j][1][q-1],W[j][1][q];dx,dy=(bx-ax)*kx,(by-ay)*ky;L=dx*dx+dy*dy
                t=0 if L==0 else max(0,min(1,((px-ax)*kx*dx+(py-ay)*ky*dy)/L));d=math.hypot((px-ax)*kx-t*dx,(py-ay)*ky-t*dy)
                if d<=tol and(best is None or d<best[0]): best=(d,j,q,t)
            if best:
                d,j,q,t=best;(ax,ay),(bx,by)=W[j][1][q-1],W[j][1][q];ins[j].append((q,t,(round(ax+(bx-ax)*t),round(ay+(by-ay)*t)),i,e));n+=1
    move=defaultdict(dict);cut={}
    for j,l in ins.items():
        for q,t,c,i,e in l: move[i][e]=c
    out=[]
    for j,(k,p) in enumerate(W):
        l=sorted((q,t,c) for q,t,c,_,_ in ins.get(j,()));m=move.get(j,{});parts=[[p[0]]];z=0
        for q in range(1,len(p)):
            while z<len(l) and l[z][0]==q:
                c=l[z][2];z+=1
                if c!=parts[-1][-1]: parts[-1].append(c)
                if len(parts[-1])>1 and c!=p[-1]: parts.append([c])
            if p[q]!=parts[-1][-1]: parts[-1].append(p[q])
        parts=[x for x in parts if len(x)>1]
        if 0 in m and parts and m[0]!=parts[0][0]: parts[0].insert(0,m[0])
        if -1 in m and parts and m[-1]!=parts[-1][-1]: parts[-1].append(m[-1])
        out+=[(k,x) for x in parts]
    print('loose ends tied',n,'of',sum(map(len,loose.values())),'roads',len(W),'->',len(out),flush=True);return out
if __name__=='__main__':
    jobs=[(f,i) for i,(g,_) in enumerate(SRC) for f in sorted(glob.glob(g))];T=defaultdict(list);W=[];seen=set()
    with ProcessPoolExecutor(max(2,os.cpu_count()//2)) as ex:
        for (f,i),o in zip(jobs,ex.map(work,jobs,chunksize=4)):
            for k,p in o:
                key=(p[0],p[-1],len(p))
                if i>=4 and key in seen: continue      # the SK layers may overlap
                if i>=4: seen.add(key)
                W.append((k,p))
    W=join(W);n=len(W)
    for k,p in W: T[(p[0][0]//50000,p[0][1]//50000)].append((k,p))
    os.makedirs('out/roads',exist_ok=True);sz=[]
    for (x,y),rs in T.items():
        N={'':0};L=[''];R=[]
        def ix(s):
            if s not in N: N[s]=len(L);L.append(s)
            return N[s]
        for (nm,al,kd),p in rs:
            r=[ix(nm),ix(al),kd,*p[0]]
            for q in range(1,len(p)): r+=[p[q][0]-p[q-1][0],p[q][1]-p[q-1][1]]
            R.append(r)
        fn=f'out/roads/{x}_{y}.json';json.dump({'v':1,'n':L,'r':R},open(fn,'w',encoding='utf-8'),separators=(',',':'),ensure_ascii=False);sz.append((os.path.getsize(fn),fn,len(R)))
    sz.sort();json.dump(sorted(f'{x}_{y}' for x,y in T),open('out/index.json','w'),separators=(',',':'))
    print('roads',n,'cells',len(sz),'MB',round(sum(s for s,*_ in sz)/1e6,1),'median kB',sz[len(sz)//2][0]//1000,'biggest',sz[-3:])
